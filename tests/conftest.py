import pytest

from locai_gateway.config import Settings


@pytest.fixture
def settings(tmp_path):
    return Settings(db_path=str(tmp_path / "test.db"))
