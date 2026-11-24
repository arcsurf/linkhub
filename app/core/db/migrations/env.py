from alembic import context
from sqlalchemy import engine_from_config, pool

config = context.config


def run() -> None:
    conn = config.attributes.get("connection")
    if conn is not None:
        context.configure(connection=conn, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()
        return
    engine = engine_from_config(config.get_section(config.config_ini_section) or {}, prefix="sqlalchemy.",
                                poolclass=pool.NullPool)
    with engine.connect() as c:
        context.configure(connection=c, render_as_batch=True)
        with context.begin_transaction():
            context.run_migrations()


run()
