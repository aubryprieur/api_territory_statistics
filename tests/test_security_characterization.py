"""
Caractérisation de l'authentification (app/security.py, /token dans app/main.py), défauts connus compris.
Les tests marqués « Comportement actuel (AUDIT §n) » échoueront volontairement quand le défaut sera corrigé :
mettre alors le test à jour avec le nouveau comportement attendu.
"""
from datetime import timedelta

import jwt

from app.database import SessionLocal
from app.models import User
from app.security import ALGORITHM, SECRET_KEY, create_access_token


def test_token_endpoint_has_no_rate_limit(client):
    # Comportement actuel (AUDIT §2) : @limiter.limit(AUTH_RATE) commenté, jamais de 429 sur /token.
    codes = [client.post("/token", data={"username": "nobody", "password": f"wrong-{i}"}).status_code
             for i in range(10)]
    assert codes == [401] * 10


def test_wrong_password_for_existing_user(client, user):
    r = client.post("/token", data={"username": user["username"], "password": "wrong"})
    assert r.status_code == 401
    assert r.json() == {"detail": "Incorrect username or password"}
    assert r.headers["www-authenticate"] == "Bearer"


def test_token_payload_and_lifetime(client, user):
    r = client.post("/token", data={"username": user["username"], "password": user["password"]})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"access_token", "token_type"}
    assert body["token_type"] == "bearer"
    payload = jwt.decode(body["access_token"], SECRET_KEY, algorithms=[ALGORITHM])
    assert set(payload) == {"sub", "exp"}
    assert payload["sub"] == user["username"]


def test_missing_credentials_is_422(client):
    assert client.post("/token", data={}).status_code == 422


def test_inactive_user_can_still_log_in_and_call_the_api(client, user):
    # Comportement actuel : is_active n'est vérifié ni par authenticate_user ni par get_current_user.
    db = SessionLocal()
    try:
        db.query(User).filter(User.username == user["username"]).update({"is_active": False})
        db.commit()
    finally:
        db.close()
    r = client.post("/token", data={"username": user["username"], "password": user["password"]})
    assert r.status_code == 200
    headers = {"Authorization": f"Bearer {r.json()['access_token']}"}
    assert client.get("/", headers=headers).status_code == 200


def test_token_of_deleted_user_is_rejected(client):
    token = create_access_token({"sub": "ghost-user-not-in-db"}, expires_delta=timedelta(minutes=5))
    r = client.get("/", headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 401
    assert r.json() == {"detail": "Could not validate credentials"}


def test_token_without_subject_is_rejected(client):
    token = create_access_token({"role": "x"}, expires_delta=timedelta(minutes=5))
    assert client.get("/", headers={"Authorization": f"Bearer {token}"}).status_code == 401


def test_root_message(client, auth_headers):
    assert client.get("/", headers=auth_headers).json() == {"message": "API Population 2021"}
