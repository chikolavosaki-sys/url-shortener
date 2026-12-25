from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from app.routers import analytics, health, url
from app.services.click_service import click_buffer

INDEX_PAGE = Path(__file__).parent / "static" / "index.html"


@asynccontextmanager
async def lifespan(app: FastAPI):
    click_buffer.start()
    yield
    click_buffer.stop()


app = FastAPI(
    title="URL Shortener API",
    description="URL shortener with Redis caching, rate limiting and click stats",
    version="2.0.0",
    lifespan=lifespan,
)

# Public API without cookies or logins, so any site may call it.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


@app.get("/", include_in_schema=False)
def home():
    return FileResponse(INDEX_PAGE)


app.include_router(health.router, tags=["Health"])
app.include_router(analytics.router, prefix="/stats", tags=["Analytics"])
# Last, because GET /{short_code} matches any single-part path.
app.include_router(url.router, tags=["URLs"])
