import asyncio
from logging.config import fileConfig

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from server import config as server_config
from server.persistence.models import include_object  # also registers every model on Base.metadata
from server.persistence.base import Base

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Resolve the async accounts-plane URL from the app config (server.config), not
# from a pydantic-settings object as vocky did. Unset -> raise a clear error:
# migrations are the one place DATABASE_URL is mandatory.
_database_url = server_config.database_url()
if not _database_url:
    raise RuntimeError(
        "DATABASE_URL is not set; alembic migrations require the Postgres "
        "accounts plane. Set DATABASE_URL (e.g. "
        "postgresql+psycopg://kb:kb@postgres:5432/kb) before running alembic."
    )
config.set_main_option("sqlalchemy.url", _database_url.replace("%", "%%"))

# Interpret the config file for Python logging. Leave the loggers that already exist
# enabled: by default fileConfig disables every one the file does not name, which
# silences the server modules imported above and, when a test migrates in-process,
# every server logger for the rest of the run.
if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)

# add your model's MetaData object here
# for 'autogenerate' support
target_metadata = Base.metadata

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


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
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        # Skip UNMAPPED_COLUMNS (tenants.plan): the column stays in the table, unread, until a later contract step.
        include_object=include_object,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        # Skip UNMAPPED_COLUMNS (tenants.plan): the column stays in the table, unread, until a later contract step.
        include_object=include_object,
    )

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """In this scenario we need to create an Engine
    and associate a connection with the context.

    """

    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""

    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
