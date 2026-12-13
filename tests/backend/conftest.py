import os
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://wfstudio:wfstudio_local_dev@localhost:5433/wfstudio_test")
os.environ["APP_MODE"] = "demo"
os.environ["RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["LOGIN_RATE_LIMIT_PER_MINUTE"] = "100000"
os.environ["PASSWORD_HASH_ITERATIONS"] = "1000"
os.environ["RETRY_BACKOFF_SCALE"] = "0"
os.environ["DELAY_SCALE"] = "0"
os.environ["SCHEDULER_ENABLED"] = "false"
for k in ("JWT_SECRET", "AI_PROVIDER", "AI_API_KEY", "AI_BASE_URL", "HTTP_ALLOWLIST"):
    os.environ.pop(k, None)

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app import db  # noqa: E402
from app.cli import migrate  # noqa: E402
from app.config import get_settings  # noqa: E402


@pytest.fixture(scope="session", autouse=True)
def _database():
    get_settings.cache_clear()
    db.reset_engine()
    with db.get_engine().begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    migrate()  # the schema under test is the one produced by the Alembic migrations
    yield
    db.reset_engine()


def wipe() -> None:
    from app import models  # noqa: F401
    names = ", ".join(t.name for t in db.Base.metadata.sorted_tables)
    with db.get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))


@pytest.fixture
def client():
    wipe()
    get_settings.cache_clear()
    from app.main import create_app
    with TestClient(create_app()) as c:  # demo mode: lifespan seeds the three fictional companies + starts the worker
        yield c
    get_settings.cache_clear()


@pytest.fixture
def session(client):
    s = db.session_factory()()
    yield s
    s.close()


def login(client, user_id: str) -> dict:
    r = client.post("/api/auth/demo-login", json={"user_id": user_id})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def wait_run(client, headers, run_id: int, until=("succeeded", "failed", "waiting_approval"), timeout=15.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        r = client.get(f"/api/runs/{run_id}", headers=headers).json()
        if r["status"] in until:
            return r
        time.sleep(0.05)
    raise AssertionError(f"run {run_id} did not finish: {r['status']}")


def wf_id(client, headers, name: str) -> int:
    return next(w["id"] for w in client.get("/api/workflows", headers=headers).json() if w["name"] == name)
