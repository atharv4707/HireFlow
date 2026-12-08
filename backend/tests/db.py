import os

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.pool import StaticPool


def create_test_engine():
    database_url = os.getenv("ATS_TEST_DATABASE_URL")
    if database_url is None:
        return create_engine(
            "sqlite+pysqlite:///:memory:",
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )

    url = make_url(database_url)
    if url.get_backend_name() != "postgresql":
        raise RuntimeError("ATS_TEST_DATABASE_URL must point to a PostgreSQL test database")
    if not url.database or not url.database.casefold().endswith(("_test", "_validation")):
        raise RuntimeError("PostgreSQL test database name must end with _test or _validation")
    if os.getenv("ATS_ALLOW_DESTRUCTIVE_TEST_DB") != "1":
        raise RuntimeError(
            "Set ATS_ALLOW_DESTRUCTIVE_TEST_DB=1 to confirm tests may drop and recreate test tables"
        )
    return create_engine(database_url, pool_pre_ping=True)
