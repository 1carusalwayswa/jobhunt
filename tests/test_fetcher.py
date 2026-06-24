import json

import pytest

from jobhunt.core.fetcher import (
    FetcherService,
    _build_queries,
    _detect_platform,
    _normalize_hit,
)


def test_normalize_hit():
    hit = {
        "id": "abc123",
        "headline": "Python Developer",
        "employer": {"name": "TechCo AB"},
        "workplace_address": {"municipality": "Stockholm"},
        "description": {"text": "Build things with Python"},
        "webpage_url": "https://example.com/jobs/abc123",
        "occupation_group": {"label": "Systemutvecklare"},
        "must_have": {"languages": [{"label": "English"}]},
    }
    job = _normalize_hit(hit)
    assert job["source_url"] == "https://example.com/jobs/abc123"
    assert job["company"] == "TechCo AB"
    assert job["title"] == "Python Developer"
    assert job["location"] == "Stockholm"
    assert job["source"] == "jobtech"
    assert job["occupation_group"] == "Systemutvecklare"
    assert json.loads(job["must_have_languages"]) == ["English"]


def test_normalize_hit_fallback_url():
    hit = {"id": "xyz", "headline": "Dev"}
    job = _normalize_hit(hit)
    assert job["source_url"] == "https://arbetsformedlingen.se/ad/xyz"


def test_build_queries():
    config = {
        "occupation_field": "apaJ_2ja_LuF",
        "municipality_ids": "[]",
        "fetch_limit": 50,
    }
    lanes = [
        {"name": "Backend", "keywords": '["python", "java"]'},
    ]
    queries = _build_queries(config, lanes)
    assert len(queries) == 2
    assert queries[0]["q"] == "python"
    assert queries[1]["q"] == "java"
    assert queries[0]["limit"] == 50


def test_build_queries_with_municipalities():
    config = {
        "occupation_field": "apaJ_2ja_LuF",
        "municipality_ids": '["0180", "1480"]',
        "fetch_limit": 100,
    }
    lanes = [{"name": "Backend", "keywords": '["python"]'}]
    queries = _build_queries(config, lanes)
    assert queries[0]["municipality"] == ["0180", "1480"]


def test_detect_platform():
    assert _detect_platform("https://career.teamtailor.com/jobs") == "teamtailor"
    assert _detect_platform("https://company.jobylon.com/jobs") == "jobylon"
    assert _detect_platform("https://co.wd5.myworkdayjobs.com/en") == "workday"
    assert _detect_platform("https://example.com/jobs", "successfactors") == "successfactors"
    assert _detect_platform("https://example.com/careers") == "generic"


def test_fetch_jobtech_with_mock(db):
    mock_response = {
        "hits": [
            {
                "id": "job1",
                "headline": "Python Dev",
                "employer": {"name": "Co"},
                "workplace_address": {"municipality": "Stockholm"},
                "description": {"text": "Build things"},
                "webpage_url": "https://example.com/job1",
                "occupation_group": {"label": "Systemutvecklare"},
                "must_have": {},
            },
            {
                "id": "job2",
                "headline": "Java Dev",
                "employer": {"name": "Co2"},
                "workplace_address": {"municipality": "Göteborg"},
                "description": {"text": "More things"},
                "webpage_url": "https://example.com/job2",
                "occupation_group": {},
                "must_have": {},
            },
        ],
        "total": {"value": 2},
    }

    def mock_http_get(url):
        return mock_response

    svc = FetcherService(db, http_get=mock_http_get)
    # Set up search config and lanes
    db.execute(
        "INSERT INTO search_config (occupation_field, municipality_ids, fetch_limit) VALUES (?, ?, ?)",
        ("apaJ_2ja_LuF", "[]", 100),
    )
    db.execute(
        "INSERT INTO search_lanes (name, keywords, threshold) VALUES (?, ?, ?)",
        ("Backend", '["python"]', 65),
    )

    jobs = svc.fetch_jobtech()
    assert len(jobs) == 2
    assert jobs[0]["title"] == "Python Dev"
    assert jobs[1]["company"] == "Co2"


def test_fetch_jobtech_empty_when_no_lanes(db):
    svc = FetcherService(db)
    assert svc.fetch_jobtech() == []


def test_search_config_crud(db):
    svc = FetcherService(db)
    config = svc.get_search_config()
    assert config["occupation_field"] == "apaJ_2ja_LuF"

    updated = svc.save_search_config({"occupation_field": "test", "fetch_limit": 50})
    assert updated["occupation_field"] == "test"
    assert updated["fetch_limit"] == 50

    updated2 = svc.save_search_config({"fetch_limit": 200})
    assert updated2["fetch_limit"] == 200


def test_lane_crud(db):
    svc = FetcherService(db)
    lane = svc.create_lane({"name": "Backend", "keywords": ["python", "java"], "threshold": 70})
    assert lane["name"] == "Backend"
    assert json.loads(lane["keywords"]) == ["python", "java"]
    assert lane["threshold"] == 70

    updated = svc.update_lane(lane["id"], {"threshold": 80})
    assert updated["threshold"] == 80

    lanes = svc.get_all_lanes()
    assert len(lanes) == 1

    svc.delete_lane(lane["id"])
    assert svc.get_all_lanes() == []


def test_target_company_crud(db):
    svc = FetcherService(db)
    company = svc.create_target_company({
        "name": "TechCo",
        "careers_url": "https://career.teamtailor.com/jobs",
        "note": "Great company",
    })
    assert company["name"] == "TechCo"
    assert company["platform"] == "teamtailor"

    updated = svc.update_target_company(company["id"], {"note": "Updated"})
    assert updated["note"] == "Updated"

    companies = svc.get_all_target_companies()
    assert len(companies) == 1

    svc.delete_target_company(company["id"])
    assert svc.get_all_target_companies() == []
