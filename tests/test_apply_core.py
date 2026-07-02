import pytest
from jobhunt.core.apply import ApplicationService


@pytest.fixture
def app_svc(db):
    # db fixture from conftest creates a Database with schema initialized
    # Need a job to create applications for
    db.execute(
        "INSERT INTO jobs (title, company, jd_text, source) VALUES (?, ?, ?, ?)",
        ("Engineer", "ACME", "Build things", "manual"),
    )
    return ApplicationService(db)


def test_create_application(app_svc):
    app = app_svc.create_application(job_id=1)
    assert app["id"] is not None
    assert app["job_id"] == 1
    assert app["status"] == "draft"


def test_get_application(app_svc):
    created = app_svc.create_application(job_id=1)
    fetched = app_svc.get_application(created["id"])
    assert fetched is not None
    assert fetched["job_id"] == 1


def test_list_applications(app_svc):
    app_svc.create_application(job_id=1)
    apps = app_svc.list_applications()
    assert len(apps) == 1
    apps_by_job = app_svc.list_applications(job_id=1)
    assert len(apps_by_job) == 1


def test_save_and_get_document(app_svc):
    app = app_svc.create_application(job_id=1)
    doc = app_svc.save_document(app["id"], "resume", r"\documentclass{article}\begin{document}Hello\end{document}")
    assert doc["id"] is not None
    assert doc["doc_type"] == "resume"
    assert doc["version"] == 1
    fetched = app_svc.get_document(doc["id"])
    assert fetched["latex_source"] == doc["latex_source"]


def test_list_documents(app_svc):
    app = app_svc.create_application(job_id=1)
    app_svc.save_document(app["id"], "resume", "latex1")
    app_svc.save_document(app["id"], "cover_letter", "latex2")
    docs = app_svc.list_documents(app["id"])
    assert len(docs) == 2


def test_delete_application(app_svc):
    app = app_svc.create_application(job_id=1)
    other = app_svc.create_application(job_id=1)
    app_svc.save_document(app["id"], "resume", "latex1")
    app_svc.save_document(app["id"], "cover_letter", "latex2")

    app_svc.delete_application(app["id"])

    assert app_svc.get_application(app["id"]) is None
    assert app_svc.list_documents(app["id"]) == []
    assert app_svc.get_application(other["id"]) is not None


def test_update_application_status(app_svc):
    app = app_svc.create_application(job_id=1)
    app_svc.update_status(app["id"], "submitted")
    updated = app_svc.get_application(app["id"])
    assert updated["status"] == "submitted"
