from sqlalchemy import Engine, event
from sqlmodel import SQLModel, create_engine


def create_db_engine(database_url: str) -> Engine:
    engine = create_engine(database_url, connect_args={"check_same_thread": False})
    if database_url.startswith("sqlite"):
        event.listen(engine, "connect", _enable_foreign_keys)
    return engine


def create_tables(engine: Engine) -> None:
    SQLModel.metadata.create_all(engine)


def _enable_foreign_keys(dbapi_connection, _connection_record) -> None:
    dbapi_connection.execute("PRAGMA foreign_keys=ON")
