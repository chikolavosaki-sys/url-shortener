import logging
from typing import Annotated

from fastapi import APIRouter, Depends, Response
from redis.exceptions import RedisError
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.core.redis import redis_client
from app.database import get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/health")


@router.get("")
def liveness():
    """Is the process running? The host restarts the app if this fails."""
    return {"status": "ok"}


@router.get("/ready")
def readiness(response: Response, db: Annotated[Session, Depends(get_db)]):
    """Can we reach our dependencies? Only PostgreSQL is essential."""
    checks = {"database": "ok", "cache": "ok"}
    try:
        db.execute(text("SELECT 1"))
    except SQLAlchemyError:
        logger.exception("Database check failed")
        checks["database"] = "down"
        response.status_code = 503
    try:
        redis_client.ping()
    except RedisError:
        checks["cache"] = "down"
    return checks
