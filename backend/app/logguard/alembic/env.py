from logging.config import fileConfig
import os
import sys

from sqlalchemy import engine_from_config
from sqlalchemy import pool

from alembic import context

# Make `app` importable when alembic runs from backend/ (prepend_sys_path = .).
# env.py lives at app/logguard/alembic/env.py, so walk up to backend/ (the
# directory containing the top-level `app` package).
import os as _os
import sys as _sys

_here = _os.path.dirname(_os.path.abspath(__file__))          # .../app/logguard/alembic
_backend = _os.path.dirname(_os.path.dirname(_os.path.dirname(_here)))  # .../backend
if _backend not in _sys.path:
    _sys.path.insert(0, _backend)

from app.logguard.storage.models import Base  # noqa: E402

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
target_metadata = Base.metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def _resolved_url(default: str | None) -> str | None:
    """Environment URL override, with the psycopg 3 driver made explicit."""
    url = (
        os.environ.get("LOGGUARD_DATABASE_URL")
        or os.environ.get("DATABASE_URL")
        or os.environ.get("GITSHIELD_DATABASE_URL")
        or default
    )
    if not url:
        return url
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    # Allow env override (LOGGUARD_DATABASE_URL / DATABASE_URL /
    # GITSHIELD_DATABASE_URL).
    url = _resolved_url(url)
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    configuration = config.get_section(config.config_ini_section, {})
    # Allow env override (LOGGUARD_DATABASE_URL / DATABASE_URL /
    # GITSHIELD_DATABASE_URL).
    env_url = _resolved_url(None)
    if env_url:
        configuration["sqlalchemy.url"] = env_url
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
