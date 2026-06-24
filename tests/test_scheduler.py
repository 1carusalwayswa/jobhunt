import pytest
from jobhunt.core.scheduler import SchedulerService
from jobhunt.config import Config


@pytest.fixture
def config(tmp_data_dir):
    return Config(data_dir=tmp_data_dir)


@pytest.fixture
def scheduler(config, db):
    svc = SchedulerService(config, db)
    yield svc
    if svc.is_running:
        svc.stop()


def test_start_stop(scheduler):
    scheduler.start()
    assert scheduler.is_running is True
    scheduler.stop()
    assert scheduler.is_running is False


def test_get_status(scheduler):
    status = scheduler.get_status()
    assert "enabled" in status
    assert "interval_hours" in status
    assert "running" in status


def test_set_interval(scheduler):
    scheduler.set_interval(6)
    status = scheduler.get_status()
    assert status["interval_hours"] == 6


def test_set_enabled(scheduler):
    scheduler.set_enabled(True)
    assert scheduler.get_status()["enabled"] is True
    scheduler.set_enabled(False)
    assert scheduler.get_status()["enabled"] is False
