import os
import re
from logging.config import fileConfig
import logging
from sqlalchemy import create_engine, pool
from alembic import context
from app.database import Base
import app.models  # noqa: F401 — enregistre tous les modèles dans Base.metadata (requis par autogenerate et alembic check)
from dotenv import load_dotenv

# Charger les variables d'environnement depuis .env
load_dotenv()

# Configuration du logger
fileConfig(context.config.config_file_name)
logger = logging.getLogger("alembic.runtime.migration")

# Récupérer l'URL depuis les variables d'environnement ou l'utiliser depuis alembic.ini
DATABASE_URL = os.environ.get("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError("La variable d'environnement DATABASE_URL n'est pas définie")

# Heroku fournit postgres:// ; on force explicitement le driver psycopg2, comme app/database.py
# (SQLAlchemy >= 2.1 utilise psycopg v3, non installé, par défaut pour postgresql://)
if DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql+psycopg2://", 1)
elif DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+psycopg2://", 1)

# Remplacer dynamiquement la chaîne de connexion si DATABASE_URL est défini
if DATABASE_URL:
    context.config.set_main_option("sqlalchemy.url", DATABASE_URL)

# Vérifie si les modèles sont bien chargés
if not Base.metadata.tables:
    raise RuntimeError("❌ Aucune table détectée ! Vérifie tes imports dans env.py")

target_metadata = Base.metadata

# Partitions de la table schooling (PARTITION BY LIST (year)), créées en SQL brut :
# elles n'ont pas de modèle, on les ignore dans `alembic check` / autogenerate.
PARTITION_TABLE = re.compile(r"^schooling_\d{4}$")


def include_object(obj, name, type_, reflected, compare_to):
    if type_ == "table" and reflected and compare_to is None and PARTITION_TABLE.match(name or ""):
        return False
    return True


def log_migration_step(step: str) -> None:
    """Log des étapes des migrations"""
    logger.info(f"🔄 Exécution de la migration : {step}")


def run_migrations_offline() -> None:
    """Exécution des migrations en mode 'offline'."""
    log_migration_step("Mode offline détecté")

    url = context.config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        include_object=include_object,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()

    log_migration_step("Migrations exécutées avec succès ✅")


def run_migrations_online() -> None:
    """Exécution des migrations en mode 'online'."""
    log_migration_step("Mode online détecté")

    DATABASE_URL = context.config.get_main_option("sqlalchemy.url")
    connectable = create_engine(DATABASE_URL, poolclass=pool.NullPool)

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            include_object=include_object,
        )

        with context.begin_transaction():
            context.run_migrations()

    log_migration_step("Migrations exécutées avec succès ✅")


# Détermine si l'exécution est en mode online ou offline
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
