"""
Reproduction d'AUDIT §7 : un service ancien (BirthService, app/services/birth_service.py) garde une session
SQLAlchemy unique pour toutes les requêtes, sans rollback ni fermeture. Si la connexion Postgres qu'elle détient
est coupée côté serveur (redémarrage ou maintenance de la base, fréquent sur Heroku), la session reste en échec :
toutes les requêtes suivantes renvoient 500 jusqu'au redémarrage de l'app.

Le test coupe les connexions depuis la base (pg_terminate_backend), sans modifier le code de l'application.
À lancer sur la base de test locale dédiée : il interrompt les autres connexions du même rôle sur cette base.
"""
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.database import engine
from app.main import app


def _terminate_other_connections():
    """Coupe côté serveur toutes les connexions de ce rôle sur la base, sauf celle qui exécute la requête."""
    with engine.connect() as conn:
        conn.execute(text(
            "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
            "WHERE datname = current_database() AND usename = current_user AND pid <> pg_backend_pid()"
        ))
        conn.commit()
    # Vide le pool : l'authentification et le nettoyage des fixtures repartent sur des connexions neuves.
    # Une connexion encore détenue par une session ouverte n'est pas concernée.
    engine.dispose()


def test_births_endpoint_recovers_after_connection_loss(client, auth_headers):
    # 1. Un premier appel : la session de birth_service ouvre une transaction et garde sa connexion.
    r = client.get("/births/99001", headers=auth_headers)
    assert r.status_code == 200, r.text
    assert r.json() == []

    # 2. La base coupe la connexion (redémarrage, maintenance…).
    _terminate_other_connections()

    # 3. Un appel juste après la coupure peut échouer ; le suivant doit de nouveau répondre normalement.
    tolerant = TestClient(app, raise_server_exceptions=False)
    tolerant.get("/births/99001", headers=auth_headers)
    r = tolerant.get("/births/99001", headers=auth_headers)
    assert r.status_code == 200, r.text
    assert r.json() == []
