import pytest
from jobhunt.core.scanner import JobService


@pytest.fixture
def job_svc(db):
    return JobService(db)


def test_create_and_get(job_svc):
    job = job_svc.create_job({
        "title": "Backend Developer",
        "company": "Acme AB",
        "location": "Stockholm",
        "source_url": "https://example.com/job/1",
        "jd_text": "We are looking for a backend developer with Python experience.",
        "source": "manual",
    })
    assert job["id"] is not None
    assert job["title"] == "Backend Developer"
    assert job["status"] == "new"

    fetched = job_svc.get_job(job["id"])
    assert fetched is not None
    assert fetched["company"] == "Acme AB"


def test_list_jobs_filter_by_status(job_svc):
    job_svc.create_job({"title": "Job A", "company": "A", "source_url": "https://a.com/1", "jd_text": "desc", "source": "manual"})
    j2 = job_svc.create_job({"title": "Job B", "company": "B", "source_url": "https://b.com/1", "jd_text": "desc", "source": "manual"})
    job_svc.update_status(j2["id"], "shortlisted")

    all_jobs = job_svc.list_jobs()
    assert len(all_jobs) == 2

    new_only = job_svc.list_jobs(status="new")
    assert len(new_only) == 1
    assert new_only[0]["title"] == "Job A"


def test_update_status(job_svc):
    job = job_svc.create_job({"title": "Job C", "company": "C", "source_url": "https://c.com/1", "jd_text": "desc", "source": "manual"})
    job_svc.update_status(job["id"], "ignored")
    updated = job_svc.get_job(job["id"])
    assert updated["status"] == "ignored"


def test_list_jobs_sort_by_score(job_svc, db):
    low = job_svc.create_job({"title": "Low", "company": "A", "source_url": "https://a.com/s1", "jd_text": "d", "source": "manual"})
    high = job_svc.create_job({"title": "High", "company": "B", "source_url": "https://b.com/s2", "jd_text": "d", "source": "manual"})
    job_svc.create_job({"title": "NoScore", "company": "C", "source_url": "https://c.com/s3", "jd_text": "d", "source": "manual"})
    db.execute("INSERT INTO scores (job_id, score) VALUES (?, ?)", (low["id"], 30))
    db.execute("INSERT INTO scores (job_id, score) VALUES (?, ?)", (high["id"], 90))

    jobs = job_svc.list_jobs(sort_by="score")
    assert [j["title"] for j in jobs] == ["High", "Low", "NoScore"]


def test_default_list_excludes_ignored(job_svc):
    job_svc.create_job({"title": "Keep", "company": "A", "source_url": "https://a.com/2", "jd_text": "desc", "source": "manual"})
    j2 = job_svc.create_job({"title": "Gone", "company": "B", "source_url": "https://b.com/2", "jd_text": "desc", "source": "manual"})
    job_svc.update_status(j2["id"], "ignored")

    default_jobs = job_svc.list_jobs()
    assert [j["title"] for j in default_jobs] == ["Keep"]
    assert job_svc.count_jobs() == 1

    ignored_only = job_svc.list_jobs(status="ignored")
    assert [j["title"] for j in ignored_only] == ["Gone"]
    assert job_svc.count_jobs(status="ignored") == 1


def test_count_jobs(job_svc):
    job_svc.create_job({"title": "Job D", "company": "D", "source_url": "https://d.com/1", "jd_text": "desc", "source": "manual"})
    job_svc.create_job({"title": "Job E", "company": "E", "source_url": "https://e.com/1", "jd_text": "desc", "source": "manual"})
    assert job_svc.count_jobs() == 2
    assert job_svc.count_jobs(status="new") == 2
    assert job_svc.count_jobs(status="shortlisted") == 0
