"""Concurrency, limits and unusual input."""

import contextlib
import gzip
import threading

import fakes
import httpx
import psycopg
import pytest
from conftest import Browser

from zenodo_plugin_service import connections, database, safety, submissions
from zenodo_plugin_service.auth import User
from zenodo_plugin_service.config import get_config, url_allowed
from zenodo_plugin_service.errors import PluginError
from zenodo_plugin_service.wizard import Wizard

ONLY = {'documentOnly': True}
OTHER = '00000000-0000-0000-0000-000000000002'


def upload(browser: Browser, **extra) -> dict:
    return browser.run(browser.approve(browser.review(**extra), **extra))


def user(world, name='alice') -> User:
    http = httpx.Client(transport=world.transport())
    wizard = Wizard(http, fakes.WIZARD, fakes.token(name))
    return User(
        fakes.WIZARD,
        fakes.TENANT,
        fakes.user_uuid(name),
        name,
        'Doe',
        None,
        wizard,
    )


def test_abandoned_update_does_not_count_as_written(alice, world):
    done = upload(alice, **ONLY)
    world.settings['visibility'] = 'restricted'
    world.documents.append(fakes.document(OTHER))
    extra = {'document': '2', 'targetId': done['id'], **ONLY}
    alice.approve(alice.review(**extra), **extra)

    review = alice.review(targetId=done['id'], **ONLY)

    assert [c['field'] for c in review['changes']] == ['access_right']
    assert review['currentVisibility'] == 'open'


def test_skipped_metadata_does_not_count_as_written(alice, world):
    done = upload(alice, **ONLY)
    world.settings['visibility'] = 'restricted'
    extra = {'targetId': done['id'], **ONLY}
    attempt = alice.approve(alice.review(**extra), **extra)
    world.depositions['101']['metadata'] |= {'title': 'edited'}
    second = alice.run(attempt)
    assert second['metadataSkipped']

    review = alice.review(targetId=second['id'], **ONLY)

    assert review['currentVisibility'] == 'open'
    assert review['metadataNote']


def test_review_shows_the_description_and_keeps_internals(alice):
    review = alice.review(**ONLY)

    assert review['description'] == 'Waves & <tides>'
    assert '_baseline' not in review


def test_discard_does_not_delete_a_finished_upload(alice, world, monkeypatch):
    attempt = alice.approve(alice.review(**ONLY), **ONLY)
    alice.post(f'/submissions/{attempt["id"]}/advance')
    real = database.lock_submission
    reached, go = threading.Event(), threading.Event()

    def held(key, token, seconds):
        if threading.current_thread().name == 'discard':
            reached.set()
            go.wait(10)
        return real(key, token, seconds)

    monkeypatch.setattr(database, 'lock_submission', held)
    refused: list[PluginError] = []

    def discard():
        try:
            submissions.discard(world_http, user(world), attempt['id'])
        except PluginError as error:
            refused.append(error)

    world_http = httpx.Client(transport=world.transport())
    thread = threading.Thread(name='discard', target=discard)
    thread.start()
    reached.wait(10)
    assert alice.run(attempt)['state'] == 'done'
    go.set()
    thread.join()

    assert refused
    assert world.depositions


def test_discarded_new_draft_leaves_no_record(alice, world, database):
    world.fail_upload = 'My-DMP.pdf'
    failed = upload(alice, **ONLY)

    alice.post(f'/submissions/{failed["id"]}/discard')

    with psycopg.connect(database) as connection:
        count = connection.execute(
            'SELECT count(*) FROM p_896a8be2_submissions',
        ).fetchone()
    assert count == (0,)


def test_lock_can_only_be_released_by_its_owner(alice):
    attempt = alice.approve(alice.review(**ONLY), **ONLY)
    key = attempt['id']

    assert database.lock_submission(key, 'first', 60)
    database.unlock_submission(key, 'second')

    assert not database.lock_submission(key, 'second', 60)
    assert not database.renew_lock(key, 'second', 60)


def test_one_transfer_per_user_at_a_time(alice, world):
    attempt = alice.approve(alice.review(**ONLY), **ONLY)
    alice.post(f'/submissions/{attempt["id"]}/advance')

    with submissions._transfer(user(world)):  # ruff: ignore[private-member-access]
        answer = alice.post(f'/submissions/{attempt["id"]}/advance').json()

    assert answer['busy']
    assert alice.run(attempt)['state'] == 'done'


def test_refresh_does_not_undo_a_disconnect(alice, world, database):
    with psycopg.connect(database) as connection:
        connection.execute(
            'UPDATE p_896a8be2_connections SET expires_at = now()',
        )
    key = (fakes.WIZARD, fakes.TENANT, fakes.user_uuid('alice'))

    def handle(request):
        if request.url.path == '/oauth/token':
            connections.database.delete_connection(key, 'sandbox')
        return world.handle(request)

    http = httpx.Client(transport=fakes.transport(handle))
    with pytest.raises(PluginError):
        connections.client_for(http, user(world), 'sandbox')

    assert connections.database.find_connection(key, 'sandbox') is None


@pytest.mark.parametrize(
    ('apis', 'origins', 'origin', 'allowed'),
    [
        ('https://*.x.org/api', '', 'https://a.x.org', True),
        ('https://*.x.org/api', 'https://*.x.org', 'https://b.x.org', False),
        ('https://*.x.org/api', 'https://evil.org', 'https://evil.org', False),
        ('https://a.x.org/api', 'https://app.x.org', 'https://app.x.org', True),
        (
            'https://a.x.org/api,https://b.x.org/api',
            'https://app.b.org',
            'https://app.b.org',
            False,
        ),
        (
            'https://a.x.org/api,https://b.x.org/api',
            'https://a.x.org/api=https://app.a.org',
            'https://app.a.org',
            True,
        ),
    ],
)
def test_sign_in_origin_belongs_to_the_instance(  # ruff: ignore[too-many-parameters, too-many-positional-parameters]
    database,
    monkeypatch,
    apis,
    origins,
    origin,
    allowed,
):
    monkeypatch.setenv('ALLOWED_API_URLS', apis)
    monkeypatch.setenv('ALLOWED_APP_ORIGINS', origins)
    get_config.cache_clear()

    assert connections.origin_allowed('https://a.x.org/api', origin) is allowed


def test_sign_in_names_where_its_result_comes_from(alice, monkeypatch):
    monkeypatch.setenv('PUBLIC_URL', 'https://plugins.example.org/gateway/z')
    get_config.cache_clear()

    started = alice.post('/connections/sandbox/start').json()

    assert started['callbackOrigin'] == 'https://plugins.example.org'


def bomb(request):
    if request.url.path.endswith('/download'):
        return httpx.Response(200, json={'url': 'https://files.example.org/f'})
    return httpx.Response(
        200,
        headers={'content-encoding': 'gzip'},
        stream=fakes.Unread(gzip.compress(b'0' * 10_000_000)),
    )


def test_compressed_downloads_are_refused(database):
    wizard = Wizard(
        httpx.Client(transport=fakes.transport(bomb)),
        fakes.WIZARD,
        'token',
    )

    with pytest.raises(PluginError, match='encoding'):
        wizard.download('x')


@pytest.mark.parametrize(
    'address',
    ['64:ff9b::a9fe:a9fe', '::10.0.0.1', 'fec0::1', '2002:a00:1::'],
)
def test_translated_addresses_are_not_public(address):
    assert not safety.is_public(address)


@pytest.mark.parametrize(
    'url',
    [
        'https://evil.com\\.x.org/api',
        'https://evil.com%2f.x.org/api',
        'https://a.x.org/api?',
        'https://a.x.org/api#',
    ],
)
def test_unusual_addresses_are_not_allowed(url):
    assert not url_allowed(url, 'https://*.x.org/api')


def test_sign_in_asks_on_the_service_page(client, alice):
    state = alice.post('/connections/sandbox/start').json()['state']

    page = client.get(f'/oauth/callback?state={state}&code=c')

    assert 'alice Doe' in page.text
    assert fakes.APP in page.text
    assert "addEventListener('click', send)" in page.text
    assert page.headers['x-frame-options'] == 'DENY'


def test_visibility_is_reported_when_the_draft_differs(alice, world):
    done = upload(alice, **ONLY)
    world.depositions['101']['metadata'] |= {'access_right': 'embargoed'}

    review = alice.review(targetId=done['id'], **ONLY)

    assert review['configuredVisibility'] == 'open'
    assert review['currentVisibility'] == 'embargoed'


@pytest.mark.parametrize(
    ('api', 'origin', 'allowed'),
    [
        ('https://acme.api.x.org/api', 'https://acme.app.x.org', True),
        ('https://acme.api.x.org/api', 'https://evil.app.x.org', False),
    ],
)
def test_wildcard_pair_binds_the_same_name(
    database,
    monkeypatch,
    api,
    origin,
    allowed,
):
    monkeypatch.setenv('ALLOWED_API_URLS', 'https://*.api.x.org/api')
    monkeypatch.setenv(
        'ALLOWED_APP_ORIGINS',
        'https://*.api.x.org/api=https://*.app.x.org',
    )
    get_config.cache_clear()

    assert connections.origin_allowed(api, origin) is allowed


def test_callback_origin_is_written_as_browsers_do(alice, monkeypatch):
    monkeypatch.setenv('PUBLIC_URL', 'https://Plugins.Example.org:443/z')
    get_config.cache_clear()

    started = alice.post('/connections/sandbox/start').json()

    assert started['callbackOrigin'] == 'https://plugins.example.org'


def test_storage_behind_dns64_is_allowed():
    assert safety.is_public('64:ff9b::5db8:d70e')


def test_one_instance_cannot_take_every_transfer_slot(alice, world):
    attempt = alice.approve(alice.review(**ONLY), **ONLY)
    alice.post(f'/submissions/{attempt["id"]}/advance')
    with contextlib.ExitStack() as slots:
        for i in range(3):
            slot = submissions._transfer(user(world, f'u{i}'))  # ruff: ignore[private-member-access]
            slots.enter_context(slot)
        answer = alice.post(f'/submissions/{attempt["id"]}/advance').json()

    assert answer['busy']
    assert answer['error'] is None
