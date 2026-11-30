"""
Configuration commune des tests.

Les tests écrivent dans la base (création d'un utilisateur de test). Ils exigent donc une
DATABASE_URL explicite pointant sur une base locale et migrée (`alembic upgrade head`).
Garde-fou : sans cela, `load_dotenv()` dans l'app chargerait le `.env`, qui peut viser la production.
"""
import os
import uuid
from urllib.parse import urlparse

import pytest

LOCAL_HOSTS = {"localhost", "127.0.0.1", "::1"}

_url = os.environ.get("DATABASE_URL")
if not _url:
    pytest.exit(
        "DATABASE_URL doit être défini explicitement pour lancer les tests "
        "(ex. postgresql://ci:ci@localhost:5432/ci), sur une base migrée.",
        returncode=2,
    )
if urlparse(_url).hostname not in LOCAL_HOSTS:
    pytest.exit(
        f"Refus de lancer les tests sur une base non locale ({urlparse(_url).hostname}).",
        returncode=2,
    )

os.environ.setdefault("SECRET_KEY", "test-secret-key-at-least-32-bytes-long")

from fastapi.testclient import TestClient  # noqa: E402

from app.database import SessionLocal  # noqa: E402
from app.main import app  # noqa: E402
from app.models import User  # noqa: E402
from app.security import get_password_hash  # noqa: E402


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


@pytest.fixture
def user():
    """Crée un utilisateur de test, le supprime à la fin du test."""
    username = f"ci-{uuid.uuid4().hex[:12]}"
    password = "ci-password"
    db = SessionLocal()
    u = User(
        username=username,
        email=f"{username}@example.test",
        hashed_password=get_password_hash(password),
        is_active=True,
    )
    db.add(u)
    db.commit()
    try:
        yield {"username": username, "password": password}
    finally:
        db.query(User).filter(User.username == username).delete()
        db.commit()
        db.close()


@pytest.fixture
def auth_headers(client, user):
    r = client.post("/token", data={"username": user["username"], "password": user["password"]})
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}
