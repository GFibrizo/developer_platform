from alembic import context

from developer_platform.database import engine

with engine.connect() as db:
    context.configure(connection=db)
    with context.begin_transaction():
        context.run_migrations()
