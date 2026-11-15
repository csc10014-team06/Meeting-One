"""Alembic environment. Migrations are raw SQL (SQLite CHECKs and triggers survive), so there is no autogenerate.
Foreign keys stay OFF while migrating: SQLite table rebuilds (create new, copy, drop, rename) need that."""
from alembic import context
from sqlalchemy import create_engine

url = context.config.get_main_option("sqlalchemy.url")
engine = create_engine(url)

with engine.connect() as connection:
    connection.exec_driver_sql("PRAGMA foreign_keys = OFF")
    context.configure(connection=connection, target_metadata=None, transaction_per_migration=True)
    with context.begin_transaction():
        context.run_migrations()
    connection.commit()
engine.dispose()
