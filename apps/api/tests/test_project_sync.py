"""GitHub sync: one paged request, true repository dates, administrators only."""

import runpy
import sys
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from app.core import database
from app.core.config import settings
from app.main import app
from app.models.database import Project
from app.routers import projects
from app.services.github_service import GitHubService

ADMIN_TOKEN = "synthetic-admin-test-token-with-32-characters"


def _repo(index: int, **changes: object) -> dict[str, object]:
    return {
        "id": index,
        "name": f"repo-{index}",
        "description": None,
        "language": "Python",
        "html_url": f"https://github.com/example/repo-{index}",
        "stargazers_count": 0,
        "forks_count": 0,
        "topics": ["optimization"] if index == 1 else [],
        "private": False,
        "created_at": "2018-01-01T00:00:00Z",
        "updated_at": "2019-01-01T00:00:00Z",
    } | changes


@pytest.fixture
def github(monkeypatch):
    """Serve synthetic repositories in pages of 100 and record every request."""
    repos = [_repo(index) for index in range(1, 131)]
    requests: list[httpx.URL] = []

    def respond(request: httpx.Request) -> httpx.Response:
        requests.append(request.url)
        size = int(request.url.params.get("per_page", 30))
        page = int(request.url.params.get("page", 1))
        headers = {}
        if page * size < len(repos):
            following = request.url.copy_set_param("page", page + 1)
            headers["Link"] = f'<{following}>; rel="next"'
        return httpx.Response(
            200, json=repos[(page - 1) * size : page * size], headers=headers
        )

    client = httpx.AsyncClient
    monkeypatch.setattr(
        httpx,
        "AsyncClient",
        lambda **options: client(transport=httpx.MockTransport(respond), **options),
    )
    return repos, requests


async def test_sync_reads_every_page_and_takes_topics_from_the_list(github, db_session):
    _, requests = github
    result = await GitHubService().sync_projects_to_database(db_session)
    assert result == {"total_repos": 130, "created": 130, "updated": 0}
    assert db_session.query(Project).count() == 130
    assert len(requests) == 2
    first = db_session.query(Project).filter_by(github_id=1).one()
    assert first.topics == '["optimization"]'
    assert first.is_featured is True


async def test_second_sync_keeps_the_repository_date(github, db_session):
    repos, _ = github
    await GitHubService().sync_projects_to_database(db_session)
    repos[0]["stargazers_count"] = 7
    result = await GitHubService().sync_projects_to_database(db_session)
    assert result["updated"] == 130
    db_session.expire_all()
    project = db_session.query(Project).filter_by(github_id=1).one()
    assert project.stars == 7
    assert project.updated_at == datetime(2019, 1, 1, tzinfo=UTC)


@pytest.mark.parametrize(
    ("configured", "authorization", "status"),
    [
        (ADMIN_TOKEN, None, 401),
        (ADMIN_TOKEN, "Bearer wrong", 401),
        (ADMIN_TOKEN, f"Bearer {ADMIN_TOKEN}", 200),
        ("short", "Bearer short", 503),
        (None, f"Bearer {ADMIN_TOKEN}", 503),
    ],
)
def test_only_an_administrator_can_start_a_sync(
    monkeypatch, configured, authorization, status
):
    calls = []

    async def sync(_db):
        calls.append(True)
        return {}

    token = None if configured is None else SecretStr(configured)
    monkeypatch.setattr(settings, "CONTACT_ADMIN_TOKEN", token)
    monkeypatch.setattr(projects.github_service, "sync_projects_to_database", sync)
    headers = {} if authorization is None else {"Authorization": authorization}
    with TestClient(app) as client:
        response = client.post("/api/projects/sync", headers=headers)
    assert response.status_code == status
    assert len(calls) == (status == 200)


def _run_init_script() -> None:
    script = Path(__file__).resolve().parents[1] / "scripts/init_db.py"
    runpy.run_path(str(script), run_name="__main__")


@pytest.fixture
def setup_database(tmp_path, monkeypatch):
    engine = create_engine(f"sqlite:///{tmp_path / 'setup.db'}")
    session = sessionmaker(bind=engine)
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", session)
    monkeypatch.setattr(sys, "argv", ["init_db.py"])
    yield session
    engine.dispose()


def test_database_setup_stores_the_projects(github, setup_database, capsys):
    _run_init_script()
    with setup_database() as session:
        assert session.query(Project).count() == 130
    assert "130" in capsys.readouterr().out


def test_database_setup_reports_a_failed_sync(setup_database, monkeypatch, capsys):
    async def unavailable(self):
        raise httpx.ConnectError("synthetic outage")

    monkeypatch.setattr(GitHubService, "fetch_user_repos", unavailable)
    with pytest.raises(SystemExit) as stopped:
        _run_init_script()
    assert stopped.value.code not in (0, None)
    with setup_database() as session:
        assert session.query(Project).count() == 0
