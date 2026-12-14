import os
import pathlib
import urllib.parse

import cryptography.fernet
import fakes
import psycopg
import pytest
from fastapi.testclient import TestClient

from zenodo_plugin_service import safety
from zenodo_plugin_service.app import create_app
from zenodo_plugin_service.config import get_config

DATABASE_URL = os.environ.get('TEST_DATABASE_URL', '')
SCRIPTS = pathlib.Path(__file__).parents[2] / 'database'


@pytest.fixture
def database(monkeypatch: pytest.MonkeyPatch):
    if not DATABASE_URL:
        pytest.skip('TEST_DATABASE_URL is not set')
    with psycopg.connect(DATABASE_URL, autocommit=True) as connection:
        connection.execute('DROP SCHEMA public CASCADE')
        connection.execute('CREATE SCHEMA public')
        for script in sorted(SCRIPTS.glob('*.sql')):
            connection.execute(script.read_bytes())
    for name, value in {
        'DATABASE_URL': DATABASE_URL,
        'ENCRYPTION_KEY': cryptography.fernet.Fernet.generate_key().decode(),
        'ALLOWED_API_URLS': fakes.WIZARD,
        'ALLOWED_APP_ORIGINS': fakes.APP,
        'ZENODO_SANDBOX_CLIENT_ID': 'client',
        'ZENODO_SANDBOX_CLIENT_SECRET': 'secret',
    }.items():
        monkeypatch.setenv(name, value)
    get_config.cache_clear()
    yield DATABASE_URL
    get_config.cache_clear()


# No test may look names up.
@pytest.fixture(autouse=True)  # ruff: ignore[pytest-fixture-autouse]
def dns(monkeypatch: pytest.MonkeyPatch) -> dict[str, list[str]]:
    names = {'files.example.org': ['93.184.215.14']}
    monkeypatch.setattr(safety, 'resolve', lambda host, _port: names[host])
    return names


@pytest.fixture
def world() -> fakes.World:
    return fakes.World()


class Browser:
    """One signed-in Wizard user talking to the service."""

    def __init__(self, client: TestClient, name: str) -> None:
        self.client = client
        self.headers = {
            'Authorization': f'Bearer {fakes.token(name)}',
            'X-Dsw-Api-Url': fakes.WIZARD,
            'Origin': fakes.APP,
        }

    def get(self, path: str):
        return self.client.get(path, headers=self.headers)

    def post(self, path: str, body: dict | None = None):
        return self.client.post(path, json=body, headers=self.headers)

    def connect(self) -> None:
        started = self.post('/connections/sandbox/start').json()
        query = urllib.parse.urlsplit(started['authorizeUrl']).query
        assert urllib.parse.parse_qs(query)['state'] == [started['state']]
        done = self.post(
            '/connections/complete',
            {'state': started['state'], 'code': 'code'},
        )
        assert done.json()['status'] == 'connected'

    def request(self, document='1', **extra) -> dict:
        return {
            'projectUuid': fakes.PROJECT,
            'documentUuid': f'00000000-0000-0000-0000-{document:0>12}',
            **extra,
        }

    def review(self, **extra) -> dict:
        response = self.post('/review', self.request(**extra))
        assert response.status_code == 200, response.text
        return response.json()

    def approve(self, review: dict, **extra) -> dict:
        body = self.request(fingerprint=review['fingerprint'], **extra)
        return self.post('/submissions', body).json()['submission']

    def run(self, submission: dict) -> dict:
        for _ in range(10):
            submission = self.post(
                f'/submissions/{submission["id"]}/advance',
            ).json()
            if submission['state'] == 'done' or submission['error']:
                break
        return submission


@pytest.fixture
def client(database: str, world: fakes.World):
    return TestClient(create_app(transport=world.transport()))


@pytest.fixture
def alice(client: TestClient) -> Browser:
    browser = Browser(client, 'alice')
    browser.connect()
    return browser


@pytest.fixture
def bob(client: TestClient) -> Browser:
    return Browser(client, 'bob')
