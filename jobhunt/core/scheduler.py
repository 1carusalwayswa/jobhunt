from __future__ import annotations

import asyncio
import json
import logging

from apscheduler.schedulers.background import BackgroundScheduler

from jobhunt.config import Config
from jobhunt.db.engine import Database

log = logging.getLogger(__name__)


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
        try:
            self._run_scan_pipeline()
        except Exception:
            log.exception("auto-scan pipeline failed")

    def _run_scan_pipeline(self) -> None:
        from jobhunt.core.dedup import DedupService
        from jobhunt.core.fetcher import FetcherService
        from jobhunt.core.gates import run_deterministic_gates
        from jobhunt.core.scanner import JobService
        from jobhunt.core.scoring_rules import ScoringRulesService

        fetcher = FetcherService(self._db)
        raw_jobs = fetcher.fetch_all()
        if not raw_jobs:
            return

        dedup = DedupService(self._db)
        dedup.flag_maybe_applied(raw_jobs)
        new_jobs = dedup.dedup_jobs(raw_jobs)
        if not new_jobs:
            return

        job_svc = JobService(self._db)
        gate_rules = ScoringRulesService(self._db).list_rules(rule_type="gate")
        for job_data in new_jobs:
            job = job_svc.create_job(job_data)
            gate_result = run_deterministic_gates(job, gate_rules)
            if gate_result:
                self._db.execute(
                    "INSERT INTO scores (job_id, score, rationale, gated_by) VALUES (?, ?, ?, ?)",
                    (job["id"], gate_result["score"], gate_result["reason"], gate_result["gated_by"]),
                )

        auto_score = self._config.get("scanner.auto_score")
        if auto_score:
            self._run_llm_scoring(job_svc)

    def _run_llm_scoring(self, job_svc) -> None:
        from jobhunt.core.profile import Profile, ProfileService
        from jobhunt.core.scorer import score_job
        from jobhunt.core.scoring_rules import ScoringRulesService
        from jobhunt.llm import get_provider

        try:
            llm = get_provider(self._config)
        except Exception:
            log.warning("LLM not configured, skipping auto-scoring")
            return

        profile_svc = ProfileService(self._db)
        profile = profile_svc.get() or Profile()
        rules_svc = ScoringRulesService(self._db)
        cap_tier_rules = rules_svc.list_rules(rule_type="cap") + rules_svc.list_rules(rule_type="tier")

        unscored = self._db.fetch_all(
            "SELECT j.* FROM jobs j LEFT JOIN scores s ON s.job_id = j.id "
            "WHERE s.id IS NULL AND j.status = 'new' ORDER BY j.id"
        )

        loop = asyncio.new_event_loop()
        try:
            for job in unscored:
                try:
                    result = loop.run_until_complete(
                        score_job(job, profile, cap_tier_rules, llm)
                    )
                    self._db.execute(
                        "INSERT INTO scores (job_id, score, rationale, matched_skills) VALUES (?, ?, ?, ?)",
                        (job["id"], result["score"], result["rationale"],
                         json.dumps(result["matched_skills"])),
                    )
                except Exception:
                    log.exception("LLM scoring failed for job %s", job["id"])
        finally:
            loop.close()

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
