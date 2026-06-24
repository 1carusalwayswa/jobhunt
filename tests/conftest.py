import tempfile
from pathlib import Path

import pytest

from jobhunt.db.engine import Database


@pytest.fixture
def tmp_data_dir(tmp_path):
    return tmp_path


@pytest.fixture
def db(tmp_data_dir):
    database = Database(tmp_data_dir / "test.db")
    database.init_schema()
    yield database
    database.close()
