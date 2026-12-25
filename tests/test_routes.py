from concurrent.futures import ThreadPoolExecutor

import pytest
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import text

from alembic import command
from app.core.config import Settings, settings


def shorten(client, url="https://github.com", **extra):
    return client.post("/shorten", json={"original_url": url, **extra})


def saved_clicks(client, code):
    from app.services.click_service import click_buffer

    click_buffer.flush()
    return client.get(f"/stats/{code}").json()["clicks"]


def expire(code):
    """Move a link's expiry into the past."""
    from app.database import engine

    with engine.begin() as conn:
        conn.execute(
            text(
                "UPDATE urls SET expires_at = now() - interval '1 second' "
                "WHERE short_code = :code"
            ),
            {"code": code},
        )


# --- Creating links ---


def test_shorten_returns_link_details(client):
    res = shorten(client)
    body = res.json()
    assert res.status_code == 201
    assert len(body["short_code"]) == settings.short_code_length
    assert body["short_url"] == f"http://short.test/{body['short_code']}"
    assert body["clicks"] == 0
    assert body["expires_at"] is None


@pytest.mark.parametrize("url", ["not-a-url", "javascript:alert(1)", "ftp://a.com/x"])
def test_only_http_urls_are_accepted(client, url):
    assert shorten(client, url).status_code == 422


def test_links_to_this_site_are_rejected(client):
    assert shorten(client, "http://short.test/abc").status_code == 422


@pytest.mark.parametrize("code", ["yt", "my_link-1", "a" * 30])
def test_custom_code_works(client, code):
    assert shorten(client, custom_code=code).json()["short_code"] == code
    assert client.get(f"/{code}").status_code == 307


@pytest.mark.parametrize("code", ["", "a", "a" * 31, "a/b", "a b", "docs", "Stats"])
def test_bad_custom_codes_are_rejected(client, code):
    assert shorten(client, custom_code=code).status_code == 422


def test_reserved_codes_cover_every_app_route(client):
    """Fails if someone adds a page but forgets to reserve its name."""
    from app.schemas.url import RESERVED_CODES

    paths = {*client.app.openapi()["paths"], client.app.docs_url, client.app.redoc_url}
    names = {path.split("/")[1] for path in paths} - {"", "{short_code}"}
    assert names <= RESERVED_CODES


def test_duplicate_custom_code_returns_409(client):
    shorten(client, "https://a.com", custom_code="dup")
    assert shorten(client, "https://b.com", custom_code="dup").status_code == 409
    assert client.get("/dup").headers["location"] == "https://a.com/"


def test_simultaneous_requests_for_one_code_have_one_winner(client):
    with ThreadPoolExecutor(8) as pool:
        results = pool.map(lambda _: shorten(client, custom_code="race"), range(8))
    assert sorted(r.status_code for r in results) == [201] + [409] * 7


def test_random_code_collision_is_retried(client, monkeypatch):
    codes = iter(["same11", "same11", "other1"])
    monkeypatch.setattr("app.services.url_service._generate_code", lambda: next(codes))
    assert shorten(client).json()["short_code"] == "same11"
    assert shorten(client).json()["short_code"] == "other1"


# --- Redirects, caching and clicks ---


def test_redirect_goes_to_original_url(client):
    code = shorten(client, "https://github.com/a?b=c").json()["short_code"]
    res = client.get(f"/{code}")
    assert res.status_code == 307
    assert res.headers["location"] == "https://github.com/a?b=c"


def test_unknown_code_returns_404(client):
    assert client.get("/doesnotexist").status_code == 404
    assert client.get("/stats/doesnotexist").status_code == 404


def test_second_redirect_is_served_from_cache(client, monkeypatch):
    shorten(client, custom_code="hot")
    client.get("/hot")

    def fail(*args):
        raise AssertionError("database was queried on a cache hit")

    monkeypatch.setattr("app.services.url_service.get_url", fail)
    assert client.get("/hot").status_code == 307


def test_no_clicks_are_lost_under_concurrency(client):
    shorten(client, custom_code="busy")
    with ThreadPoolExecutor(10) as pool:
        list(pool.map(lambda _: client.get("/busy"), range(50)))
    assert saved_clicks(client, "busy") == 50


def test_clicks_survive_a_failed_save(client, monkeypatch):
    from sqlalchemy.exc import OperationalError

    from app.services import click_service

    class BrokenSession:
        @staticmethod
        def begin():
            raise OperationalError("UPDATE", {}, Exception("database down"))

    shorten(client, custom_code="keep")
    with monkeypatch.context() as patch:
        patch.setattr(click_service, "SessionLocal", BrokenSession)
        client.get("/keep")
        click_service.click_buffer.flush()
    assert saved_clicks(client, "keep") == 1


def test_clicks_are_saved_on_shutdown(client, monkeypatch):
    from app.main import app
    from app.services import click_service

    monkeypatch.setattr(click_service, "FLUSH_INTERVAL_SECONDS", 60)
    shorten(client, custom_code="bye")
    with TestClient(app, follow_redirects=False) as second_run:
        second_run.get("/bye")
    assert client.get("/stats/bye").json()["clicks"] == 1


def test_expired_link_returns_410(client):
    shorten(client, custom_code="old", expires_in_days=1)
    expire("old")
    assert client.get("/old").status_code == 410
    assert client.get("/stats/old").status_code == 200


def test_cache_never_outlives_the_link(client):
    from app.core.redis import redis_client
    from app.database import engine

    shorten(client, custom_code="soon", expires_in_days=1)
    with engine.begin() as conn:
        conn.execute(text("UPDATE urls SET expires_at = now() + interval '30 seconds'"))
    client.get("/soon")
    assert 0 < redis_client.ttl("url:soon") <= 30


# --- Failures and limits ---


def test_app_works_when_redis_is_down(client, broken_redis, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_minute", 1)
    assert shorten(client, custom_code="safe").status_code == 201
    assert client.get("/safe").status_code == 307
    assert saved_clicks(client, "safe") == 1
    ready = client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json() == {"database": "ok", "cache": "down"}


def test_redis_is_skipped_after_a_failure(monkeypatch):
    """One failure must not make every following request wait as well."""
    from redis.exceptions import ConnectionError

    from app.core import redis as redis_module

    calls = []

    def fail(client):
        calls.append(1)
        raise ConnectionError

    for _ in range(3):
        assert redis_module.try_redis(fail) is None
    assert len(calls) == 1

    # Once the cooldown has passed, Redis is tried again.
    monkeypatch.setattr(redis_module, "_skip_until", 0.0)
    assert redis_module.try_redis(lambda r: r.ping()) is True


def test_rate_limit_is_per_client(client, monkeypatch):
    monkeypatch.setattr(settings, "rate_limit_per_minute", 2)
    monkeypatch.setattr(settings, "client_ip_header", "x-test-ip")
    monkeypatch.setattr("app.core.rate_limit.time.time", lambda: 1_000_000.0)

    def create(ip):
        return client.post(
            "/shorten",
            json={"original_url": "https://a.com"},
            headers={"x-test-ip": ip},
        )

    assert [create("1.1.1.1").status_code for _ in range(3)] == [201, 201, 429]
    assert int(create("1.1.1.1").headers["retry-after"]) > 0
    assert create("2.2.2.2").status_code == 201


# --- Everything else ---


def test_home_page_and_health(client):
    assert "text/html" in client.get("/").headers["content-type"]
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/health/ready").json() == {"database": "ok", "cache": "ok"}


def test_models_match_migrations():
    """Fails if a model changes without a new migration."""
    command.check(Config("alembic.ini"))


@pytest.mark.parametrize("scheme", ["postgres", "postgresql"])
def test_hosted_database_urls_use_our_driver(scheme):
    s = Settings(database_url=f"{scheme}://u:p@h/db", redis_url="redis://h")
    assert s.database_url == "postgresql+psycopg://u:p@h/db"
