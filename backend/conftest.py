import pytest
from django.conf import settings


def pytest_sessionstart(session):
    """Abort pytest if the resolved test database name matches the development DB name."""
    db_config = settings.DATABASES.get("default", {})
    dev_db_name = db_config.get("NAME")
    test_db_name = db_config.get("TEST", {}).get("NAME") or (
        f"test_{dev_db_name}" if dev_db_name else None
    )

    if not dev_db_name or not test_db_name or dev_db_name == test_db_name:
        raise pytest.UsageError(
            "Unsafe test database configuration: resolved test database name "
            f"({test_db_name!r}) must be non-empty and distinct from the "
            f"development database name ({dev_db_name!r})."
        )
