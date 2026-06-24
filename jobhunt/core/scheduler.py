from __future__ import annotations

from apscheduler.schedulers.background import BackgroundScheduler

from jobhunt.config import Config
from jobhunt.db.engine import Database


class SchedulerService:
    def __init__(self, config: Config, db: Database):
        self._config = config
        self._db = db
        self._scheduler = BackgroundScheduler()
        self._job_id = "auto_scan"

    @property
    def is_running(self) -> bool:
        return self._scheduler.running

    def start(self) -> None:
        if not self._scheduler.running:
            self._scheduler.start(paused=True)
            if self.get_status()["enabled"]:
                self._add_scan_job()
            self._scheduler.resume()

    def stop(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=False)

    def _add_scan_job(self) -> None:
        hours = self.get_status()["interval_hours"]
        existing = self._scheduler.get_job(self._job_id)
        if existing:
            self._scheduler.reschedule_job(
                self._job_id, trigger="interval", hours=hours,
            )
        else:
            self._scheduler.add_job(
                self._scan_tick, trigger="interval", hours=hours,
                id=self._job_id, replace_existing=True,
            )

    def _scan_tick(self) -> None:
        pass

    def set_enabled(self, enabled: bool) -> None:
        self._config.set("scanner.auto_scan", enabled)
        self._config.save()
        if self._scheduler.running:
            if enabled:
                self._add_scan_job()
            else:
                existing = self._scheduler.get_job(self._job_id)
                if existing:
                    self._scheduler.remove_job(self._job_id)

    def set_interval(self, hours: int) -> None:
        self._config.set("scanner.interval_hours", hours)
        self._config.save()
        if self._scheduler.running and self.get_status()["enabled"]:
            self._add_scan_job()

    def get_status(self) -> dict:
        return {
            "enabled": bool(self._config.get("scanner.auto_scan")),
            "interval_hours": int(self._config.get("scanner.interval_hours") or 24),
            "running": self._scheduler.running,
            "next_run": None,
        }
