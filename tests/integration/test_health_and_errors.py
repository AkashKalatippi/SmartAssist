import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from fastapi import APIRouter
from app.main import app
from app.core.config import Settings

@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app, raise_app_exceptions=False)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c

@pytest.mark.asyncio
async def test_health_liveness(client):
    response = await client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}

@pytest.mark.asyncio
async def test_health_readiness(client):
    response = await client.get("/health/ready")
    assert response.status_code in (200, 503)
    data = response.json()
    assert "status" in data
    assert "database" in data
    # Ensure no credentials or URLs leaked
    assert "postgresql" not in response.text
    assert "password" not in response.text

@pytest.mark.asyncio
async def test_global_exception_handler(client):
    test_router = APIRouter()
    @test_router.get("/test-internal-error")
    def fail_endpoint():
        raise RuntimeError("Simulated unexpected failure")
    
    app.include_router(test_router)
    
    response = await client.get(
        "/test-internal-error",
        headers={"Origin": "http://localhost:5173"}
    )
    assert response.status_code == 500
    data = response.json()
    assert data["detail"] == "Internal server error"
    assert "request_id" in data
    assert response.headers.get("access-control-allow-origin") == "http://localhost:5173"
    # Ensure stack trace not leaked in response
    assert "Simulated unexpected failure" not in response.text

def test_startup_validation_missing_env(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("JWT_SECRET_KEY", raising=False)
    s = Settings()
    with pytest.raises(RuntimeError) as exc_info:
        s.validate_startup()
    assert "DATABASE_URL" in str(exc_info.value)
    assert "JWT_SECRET_KEY" in str(exc_info.value)
