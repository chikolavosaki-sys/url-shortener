from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.rate_limit import limit_link_creation
from app.database import get_db
from app.schemas.url import URLCreate, URLResponse, URLStats
from app.services import url_service
from app.services.click_service import click_buffer

router = APIRouter()

# These are plain `def` routes on purpose. The database and Redis clients block
# while waiting, and FastAPI runs `def` routes in worker threads, so one slow
# query does not freeze every other request.


@router.post(
    "/shorten",
    response_model=URLResponse,
    status_code=201,
    dependencies=[Depends(limit_link_creation)],
)
def shorten_url(payload: URLCreate, db: Annotated[Session, Depends(get_db)]):
    try:
        url_obj = url_service.create_short_url(db, payload)
    except url_service.CodeTakenError as exc:
        raise HTTPException(409, f"Code '{exc}' is already in use.") from None
    except url_service.CodeGenerationError:
        raise HTTPException(503, "Could not create a link. Try again.") from None

    stats = URLStats.model_validate(url_obj)
    return URLResponse(
        **stats.model_dump(),
        short_url=f"{settings.base_url}/{url_obj.short_code}",
    )


@router.get("/{short_code}", status_code=307, response_class=RedirectResponse)
def redirect_url(
    short_code: str,
    db: Annotated[Session, Depends(get_db)],
):
    try:
        original_url = url_service.resolve_url(db, short_code)
    except url_service.LinkExpiredError:
        raise HTTPException(410, "This link has expired") from None
    if original_url is None:
        raise HTTPException(404, "Short URL not found")

    click_buffer.add(short_code)
    return original_url
