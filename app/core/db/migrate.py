"""Migraciones de la base con Alembic, sin alembic.ini.

Uso en la nube (antes de levantar réplicas):  python -m app.core.db.migrate
Localmente se corren solas al arrancar (LINKHUB_AUTO_MIGRATE=true, por defecto).

Las bases de LinkHub v1 (SQLite sin tabla alembic_version) se marcan como revisión 0001 y se actualizan.
"""

from __future__ import annotations

import logging
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import Engine, inspect

log = logging.getLogger("linkhub")
MIGRATIONS = Path(__file__).parent / "migrations"


def _config(engine: Engine) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", str(MIGRATIONS))
    cfg.set_main_option("sqlalchemy.url", engine.url.render_as_string(hide_password=False).replace("%", "%%"))
    return cfg


def upgrade(engine: Engine) -> None:
    cfg = _config(engine)
    with engine.begin() as conn:
        cfg.attributes["connection"] = conn
        tables = set(inspect(conn).get_table_names())
        if "connections" in tables and "alembic_version" not in tables:
            log.info("Base de LinkHub v1 detectada: marcándola como revisión 0001")
            command.stamp(cfg, "0001")
        command.upgrade(cfg, "head")


def main() -> None:
    from .engine import make_engine
    from ..config import load_settings

    logging.basicConfig(level=logging.INFO)
    upgrade(make_engine(load_settings().db_url))
    log.info("Migraciones aplicadas")


if __name__ == "__main__":
    main()
