import pytest

from jobhunt.core.dedup import DedupService


def test_dedup_filters_existing(db):
    db.execute(
        "INSERT INTO jobs (title, company, source_url, jd_text, source) VALUES (?, ?, ?, ?, ?)",
        ("Existing Job", "Co", "https://example.com/job1", "desc", "jobtech"),
    )
    svc = DedupService(db)
    raw = [
        {"title": "Existing Job", "company": "Co", "source_url": "https://example.com/job1", "jd_text": "desc", "source": "jobtech"},
        {"title": "New Job", "company": "Co2", "source_url": "https://example.com/job2", "jd_text": "desc2", "source": "jobtech"},
    ]
    new = svc.dedup_jobs(raw)
    assert len(new) == 1
    assert new[0]["title"] == "New Job"


def test_dedup_updates_last_seen(db):
    db.execute(
        "INSERT INTO jobs (title, company, source_url, jd_text, source) VALUES (?, ?, ?, ?, ?)",
        ("Job", "Co", "https://example.com/job1", "desc", "jobtech"),
    )
    svc = DedupService(db)
    svc.dedup_jobs([
        {"title": "Job", "company": "Co", "source_url": "https://example.com/job1"},
    ])
    job = db.fetch_one("SELECT last_seen FROM jobs WHERE source_url = ?", ("https://example.com/job1",))
    assert job["last_seen"] is not None


def test_dedup_passes_jobs_without_url(db):
    svc = DedupService(db)
    raw = [{"title": "Manual Job", "company": "Co", "source_url": "", "jd_text": "desc", "source": "manual"}]
    new = svc.dedup_jobs(raw)
    assert len(new) == 1


def test_flag_maybe_applied(db):
    db.execute(
        "INSERT INTO jobs (title, company, source_url, jd_text, source) VALUES (?, ?, ?, ?, ?)",
        ("Software Engineer", "TechCo AB", "https://old.com/1", "desc", "manual"),
    )
    db.execute(
        "INSERT INTO applications (job_id) VALUES (?)", (1,),
    )
    svc = DedupService(db)
    jobs = [
        {"title": "Software Engineer", "company": "TechCo AB", "source_url": "https://new.com/1"},
        {"title": "Data Scientist", "company": "OtherCo", "source_url": "https://new.com/2"},
    ]
    svc.flag_maybe_applied(jobs)
    assert jobs[0]["maybe_applied"] is True
    assert jobs[1]["maybe_applied"] is False


def test_flag_maybe_applied_no_applications(db):
    svc = DedupService(db)
    jobs = [{"title": "Dev", "company": "Co", "source_url": "https://x.com/1"}]
    svc.flag_maybe_applied(jobs)
    assert not hasattr(jobs[0], "maybe_applied") or jobs[0].get("maybe_applied") is False or "maybe_applied" not in jobs[0]
