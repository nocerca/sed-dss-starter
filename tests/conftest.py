"""Тесты изолированы от реальной БД и внешних провайдеров."""
import os
import tempfile
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

DB_PATH = Path(tempfile.gettempdir()) / f"sed_dss_test_{uuid4().hex}.sqlite3"
os.environ["DATABASE_URL"] = f"sqlite:///{DB_PATH}"
os.environ["APP_API_KEY"] = "test-key"
os.environ["LLM_PROVIDER"] = "none"
os.environ["ALLOW_LOCAL_LLM"] = "false"
os.environ["MODEL_BACKEND"] = "local"
os.environ["LANGUAGE_TOOL_ENABLED"] = "true"
os.environ["IDEMPOTENCY_SECRET"] = "synthetic-idempotency-secret"

from app.main import app  # noqa: E402


@pytest.fixture(autouse=True)
def local_language_server(monkeypatch):
    """API tests use a deterministic local service; failure tests override it."""
    from app.language import LanguageCheckError, LanguageResult
    async def check(settings, document):
        if not settings.language_tool_enabled:
            raise LanguageCheckError('Локальные языковые проверки выключены')
        return LanguageResult([], len(document.text), False, '6.6')
    monkeypatch.setattr('app.main.check_language', check)
    from app.layout import LayoutResult
    async def layout(settings, data):
        return LayoutResult(engine='synthetic-test', pages=[])
    monkeypatch.setattr('app.main.inspect_layout', layout)


@pytest.fixture

def client():
    with TestClient(app) as browser:
        yield browser


@pytest.fixture

def headers():
    return {"X-API-Key": "test-key"}
