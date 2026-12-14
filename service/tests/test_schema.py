"""The schema inside the wizard's database: what goes when something there does.

The wizard's tables are stand-ins with the keys the foreign keys point at.
"""

import fakes
import psycopg
import psycopg.conninfo
import pytest
from conftest import SCRIPTS, Browser
from fastapi.testclient import TestClient

from zenodo_plugin_service.app import create_app
from zenodo_plugin_service.config import get_config

DOCUMENT = '00000000-0000-0000-0000-000000000001'
ALICE = fakes.user_uuid('alice')


@pytest.fixture
def wizard_database(database):
    with psycopg.connect(database, autocommit=True) as connection:
        connection.execute('DROP SCHEMA public CASCADE')
        connection.execute('CREATE SCHEMA public')
        for table in ('tenant', 'user_entity', 'project', 'document'):
            connection.execute(
                f'CREATE TABLE {table} (uuid uuid PRIMARY KEY)'.encode(),
            )
        for script in sorted(SCRIPTS.glob('*.sql')):
            connection.execute(script.read_bytes())
        for table, key in (
            ('tenant', fakes.TENANT),
            ('user_entity', ALICE),
            ('project', fakes.PROJECT),
            ('document', DOCUMENT),
        ):
            connection.execute(
                f'INSERT INTO {table} VALUES (%s)'.encode(),
                (key,),
            )
        yield connection


@pytest.fixture
def uploaded(wizard_database, world):
    """One connected user with one finished submission."""
    alice = Browser(
        TestClient(create_app(transport=world.transport())),
        'alice',
    )
    alice.connect()
    review = alice.review(documentOnly=True)
    done = alice.run(alice.approve(review, documentOnly=True))
    assert done['state'] == 'done', done['error']
    return wizard_database


def test_grants_in_the_readme_are_enough(
    wizard_database,
    world,
    monkeypatch,
):
    readme = (SCRIPTS.parent / 'README.md').read_text()
    grants = readme.split('```sql\n')[1].split('```')[0]
    wizard_database.execute('DROP ROLE IF EXISTS zenodo_service')
    wizard_database.execute('CREATE ROLE zenodo_service LOGIN')
    wizard_database.execute('GRANT USAGE ON SCHEMA public TO zenodo_service')
    wizard_database.execute(
        grants.replace('<role>', 'zenodo_service').encode(),
    )
    url = psycopg.conninfo.make_conninfo(
        get_config().DATABASE_URL,
        user='zenodo_service',
    )
    monkeypatch.setenv('DATABASE_URL', url)
    get_config.cache_clear()
    alice = Browser(
        TestClient(create_app(transport=world.transport())),
        'alice',
    )

    # Sign-in, renewal, upload, update, discard, history and disconnect.
    world.token_lifetime = 1
    alice.connect()
    review = alice.review(documentOnly=True)
    done = alice.run(alice.approve(review, documentOnly=True))
    assert done['state'] == 'done', done['error']
    extra = {'targetId': done['id'], 'documentOnly': True}
    attempt = alice.approve(alice.review(**extra), **extra)
    alice.run(attempt)
    world.fail_upload = 'My-DMP.pdf'
    review = alice.review(separate=True, documentOnly=True)
    failed = alice.run(
        alice.approve(review, separate=True, documentOnly=True),
    )
    discarded = alice.post(f'/submissions/{failed["id"]}/discard')
    url = f'/projects/{fakes.PROJECT}/submissions'

    assert discarded.status_code == 200
    assert alice.get(url).status_code == 200
    disconnected = alice.client.delete(
        '/connections/sandbox',
        headers=alice.headers,
    )
    assert disconnected.json()['status'] == 'none'


def count(connection, table: str) -> int:
    query = f'SELECT count(*) FROM p_896a8be2_{table}'.encode()
    return connection.execute(query).fetchone()[0]


@pytest.mark.parametrize('table', ['project', 'document'])
def test_deleting_the_work_deletes_its_history(uploaded, table):
    uploaded.execute(f'DELETE FROM {table}'.encode())

    assert count(uploaded, 'submissions') == 0
    assert count(uploaded, 'connections') == 1


def test_deleting_the_organization_deletes_everything(uploaded):
    uploaded.execute('DELETE FROM tenant')

    assert count(uploaded, 'submissions') == 0
    assert count(uploaded, 'connections') == 0


def test_deleting_a_user_keeps_history_without_the_person(uploaded):
    uploaded.execute('DELETE FROM user_entity')

    row = uploaded.execute(
        'SELECT * FROM p_896a8be2_submissions',
    ).fetchone()

    assert count(uploaded, 'connections') == 0
    assert 'Deleted user' in row
    stored = str(row)
    for personal in (ALICE, 'alice', 'Doe,', 'a@example.org'):
        assert personal not in stored
