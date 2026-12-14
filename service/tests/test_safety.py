import fakes
import httpx
import psycopg
import pytest
import sentry_sdk
import sentry_sdk.transport
from conftest import Browser
from fastapi.testclient import TestClient

from zenodo_plugin_service import safety
from zenodo_plugin_service.app import create_app
from zenodo_plugin_service.errors import PluginError


@pytest.fixture
def sentry():
    """Collects what would be sent to Sentry."""
    events: list[str] = []

    class Capture(sentry_sdk.transport.Transport):
        def capture_envelope(self, envelope):
            events.extend(
                item.payload.get_bytes().decode(errors='replace')
                for item in envelope.items
            )

    sentry_sdk.init(
        dsn='https://key@localhost/1',
        transport=Capture,
        traces_sample_rate=1.0,
    )
    yield events
    sentry_sdk.get_client().close()
    sentry_sdk.init()


@pytest.mark.parametrize(
    'broken',
    ['users/current', 'deposit/depositions/101', 'oauth/token'],
)
def test_unexpected_errors_report_no_secrets(
    database,
    world,
    sentry,
    caplog,
    broken,
):
    fault: dict = {}

    def handle(request):
        for part, answer in fault.items():
            if part in str(request.url):
                return answer
        response = world.handle(request)
        if str(request.url).endswith('/oauth/token'):
            body = response.json() | {
                'access_token': 'ZENODO-ACCESS',
                'refresh_token': 'ZENODO-REFRESH',
                # Already due, so that the next use refreshes it.
                'expires_in': 1,
            }
            return httpx.Response(200, json=body)
        return response

    client = TestClient(
        create_app(transport=fakes.transport(handle)),
        raise_server_exceptions=False,
    )
    alice = Browser(client, 'alice')
    alice.connect()
    done = alice.run(
        alice.approve(alice.review(documentOnly=True), documentOnly=True),
    )
    sentry_sdk.flush()
    fault[broken] = (
        httpx.Response(200, json={'scope': 'deposit:write'})
        if broken == 'oauth/token'
        else httpx.Response(200, content=b'<html>maintenance</html>')
    )

    response = alice.post(f'/submissions/{done["id"]}/check')

    assert response.status_code == 500
    sentry_sdk.flush()
    reported = ''.join(sentry) + caplog.text
    for secret in (
        'ZENODO-ACCESS',
        'ZENODO-REFRESH',
        'secret',
        fakes.token('alice'),
        'a@example.org',
    ):
        assert secret not in reported
    assert 'Unexpected' in caplog.text


@pytest.mark.parametrize(
    ('url', 'addresses'),
    [
        ('http://files.example.org/f', ['93.184.215.14']),
        ('https://files.example.org/f', ['127.0.0.1']),
        ('https://files.example.org/f', ['169.254.169.254']),
        ('https://files.example.org/f', ['10.0.0.5']),
        ('https://files.example.org/f', ['::1']),
        ('https://files.example.org/f', ['::ffff:10.0.0.5']),
        ('https://files.example.org/f', ['93.184.215.14', '10.0.0.5']),
        ('https://user@files.example.org/f', ['93.184.215.14']),
        ('file:///etc/passwd', []),
    ],
)
def test_download_from_private_places_is_refused(database, dns, url, addresses):
    dns['files.example.org'] = addresses

    with pytest.raises(PluginError):
        safety.download_target(url)


def test_download_goes_to_the_checked_address(database):
    url, headers, extensions = safety.download_target(
        'https://files.example.org/a%20b?sig=1',
    )

    assert url == 'https://93.184.215.14/a%20b?sig=1'
    assert headers == {'Host': 'files.example.org'}
    assert extensions == {'sni_hostname': 'files.example.org'}


def test_listed_storage_may_be_local(database, monkeypatch):
    monkeypatch.setenv('ALLOWED_DOWNLOAD_URLS', 'http://localhost:9000')
    safety.get_config.cache_clear()

    assert safety.download_target('http://localhost:9000/f')[0].endswith('/f')
    with pytest.raises(PluginError):
        safety.download_target('http://localhost:9001/f')


def test_colleagues_do_not_see_the_zenodo_account(alice, bob, database):
    review = alice.review(documentOnly=True)
    attempt = alice.approve(review, documentOnly=True)
    with psycopg.connect(database) as connection:
        connection.execute(
            "UPDATE p_896a8be2_connections SET zenodo_user_id = '999'",
        )
    url = f'/projects/{fakes.PROJECT}/submissions'

    failed = alice.post(f'/submissions/{attempt["id"]}/advance').json()

    assert 'another Zenodo account' in failed['error']
    assert failed['account'] == 'a@example.org'
    assert 'a@example.org' not in bob.get(url).text
