"""Pruebas para GET /health con base de datos disponible y caída."""

import pytest
from app.main import create_app
from httpx import ASGITransport, AsyncClient

from tests.conftest import FakeTelegramSession, build_bots, build_test_settings


async def test_health_returns_200_when_db_is_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """GET /health responde 200 cuando la conexión a PostgreSQL es exitosa."""

    async def fake_check_ok(_engine: object) -> bool:
        return True

    monkeypatch.setattr("app.main.check_db_connection", fake_check_ok)

    settings = build_test_settings()
    fake_session = FakeTelegramSession()
    app = create_app(settings=settings, bots=build_bots(fake_session))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health")

    await app.state.engine.dispose()
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "database": "up"}


async def test_health_returns_503_when_db_is_down(monkeypatch: pytest.MonkeyPatch) -> None:
    """GET /health responde 503 cuando la base de datos no responde."""

    async def fake_check_down(_engine: object) -> bool:
        return False

    monkeypatch.setattr("app.main.check_db_connection", fake_check_down)

    settings = build_test_settings()
    fake_session = FakeTelegramSession()
    app = create_app(settings=settings, bots=build_bots(fake_session))

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/health")

    await app.state.engine.dispose()
    assert response.status_code == 503
    assert response.json() == {"status": "error", "database": "down"}
