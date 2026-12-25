from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.database import get_db
from app.schemas.url import URLStats
from app.services import url_service

router = APIRouter()


@router.get("/{short_code}", response_model=URLStats)
def get_stats(short_code: str, db: Annotated[Session, Depends(get_db)]):
    url_obj = url_service.get_url(db, short_code)
    if url_obj is None:
        raise HTTPException(404, "Short URL not found")
    return url_obj
