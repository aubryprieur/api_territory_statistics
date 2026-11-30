"""Tests unitaires purs (sans base de données)."""
from datetime import timedelta

from jose import jwt

from app.security import ALGORITHM, SECRET_KEY, create_access_token, get_password_hash, verify_password
from app.utils.laea import laea_to_wgs84


def test_password_hash_roundtrip():
    # Vérifie le couple passlib + bcrypt==4.0.1 épinglé dans requirements.txt.
    h = get_password_hash("s3cret")
    assert h != "s3cret"
    assert verify_password("s3cret", h)
    assert not verify_password("wrong", h)


def test_access_token_contains_subject():
    token = create_access_token({"sub": "alice"}, expires_delta=timedelta(minutes=5))
    payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
    assert payload["sub"] == "alice"
    assert "exp" in payload


def test_laea_origin_is_projection_center():
    lon, lat = laea_to_wgs84(4321000.0, 3210000.0)
    assert (lon, lat) == (10.0, 52.0)


def test_laea_paris_cell():
    # Carreau Insee contenant Paris centre (≈ 2,35° E ; 48,85° N).
    lon, lat = laea_to_wgs84(3760000.0, 2889000.0)
    assert 2.2 < lon < 2.5
    assert 48.7 < lat < 49.0
