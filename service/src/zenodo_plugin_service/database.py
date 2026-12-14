import contextlib
import datetime as dt
import typing

import psycopg
import psycopg.rows
import psycopg.types.json
import psycopg.types.string

from zenodo_plugin_service.config import get_config

_CONNECTIONS = 'p_896a8be2_connections'
_STATES = 'p_896a8be2_oauth_states'
_SUBMISSIONS = 'p_896a8be2_submissions'

_JSON_COLUMNS = {
    'files',
    'sent_metadata',
    'seen_metadata',
    'written_metadata',
    'community',
}
UserKey = tuple[str, str, str]


@contextlib.contextmanager
def _cursor() -> typing.Generator[psycopg.Cursor[psycopg.rows.DictRow]]:
    with (
        psycopg.connect(get_config().DATABASE_URL) as connection,
        connection.cursor(row_factory=psycopg.rows.dict_row) as cursor,
    ):
        # The service compares ids as the strings the wizard sends.
        cursor.adapters.register_loader('uuid', psycopg.types.string.TextLoader)
        yield cursor


def _adapt(values: dict) -> dict:
    return {
        key: psycopg.types.json.Jsonb(value)
        if key in _JSON_COLUMNS and value is not None
        else value
        for key, value in values.items()
    }


def save_connection(key: UserKey, destination: str, values: dict) -> None:
    with _cursor() as cursor:
        cursor.execute(
            f'INSERT INTO {_CONNECTIONS} (api_url, tenant_uuid, user_uuid, '
            'destination, zenodo_user_id, zenodo_email, access_token, '
            'refresh_token, expires_at) '
            'VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)'
            ' ON CONFLICT (api_url, tenant_uuid, user_uuid, destination) '
            'DO UPDATE SET zenodo_user_id = EXCLUDED.zenodo_user_id, '
            'zenodo_email = EXCLUDED.zenodo_email, '
            'access_token = EXCLUDED.access_token, '
            'refresh_token = EXCLUDED.refresh_token, '
            'expires_at = EXCLUDED.expires_at',
            (
                *key,
                destination,
                values['zenodo_user_id'],
                values['zenodo_email'],
                values['access_token'],
                values['refresh_token'],
                values['expires_at'],
            ),
        )


def find_connection(key: UserKey, destination: str) -> dict | None:
    with _cursor() as cursor:
        cursor.execute(
            f'SELECT * FROM {_CONNECTIONS} WHERE api_url = %s AND '
            'tenant_uuid = %s AND user_uuid = %s AND destination = %s',
            (*key, destination),
        )
        return cursor.fetchone()


def delete_connection(key: UserKey, destination: str) -> None:
    with _cursor() as cursor:
        cursor.execute(
            f'DELETE FROM {_CONNECTIONS} WHERE api_url = %s AND '
            'tenant_uuid = %s AND user_uuid = %s AND destination = %s',
            (*key, destination),
        )


def save_state(  # ruff: ignore[too-many-parameters, too-many-positional-parameters]
    state_hash: str,
    key: UserKey,
    destination: str,
    app_origin: str,
    expires_at: dt.datetime,
    user_name: str,
) -> None:
    with _cursor() as cursor:
        cursor.execute(f'DELETE FROM {_STATES} WHERE expires_at < now()')
        cursor.execute(
            f'INSERT INTO {_STATES} (state_hash, api_url, tenant_uuid, '
            'user_uuid, destination, app_origin, expires_at, user_name) '
            'VALUES (%s, %s, %s, %s, %s, %s, %s, %s)',
            (state_hash, *key, destination, app_origin, expires_at, user_name),
        )


def find_state(state_hash: str) -> dict | None:
    with _cursor() as cursor:
        cursor.execute(
            f'SELECT * FROM {_STATES} WHERE state_hash = %s '
            'AND expires_at >= now()',
            (state_hash,),
        )
        return cursor.fetchone()


def delete_state(state_hash: str) -> None:
    with _cursor() as cursor:
        cursor.execute(
            f'DELETE FROM {_STATES} WHERE state_hash = %s',
            (state_hash,),
        )


def insert_submission(values: dict) -> dict:
    """Insert an attempt, or return the unfinished one for the same upload."""
    adapted = _adapt(values)
    columns = ', '.join(adapted)
    marks = ', '.join(f'%({name})s' for name in adapted)
    with _cursor() as cursor:
        cursor.execute(
            f'INSERT INTO {_SUBMISSIONS} ({columns}) VALUES ({marks}) '
            'ON CONFLICT DO NOTHING RETURNING *'.encode(),
            adapted,
        )
        row = cursor.fetchone()
        if row:
            return row
        cursor.execute(
            f'SELECT * FROM {_SUBMISSIONS} WHERE api_url = %(api_url)s AND '
            'tenant_uuid = %(tenant_uuid)s AND user_uuid = %(user_uuid)s AND '
            'destination = %(destination)s AND '
            "document_uuid = %(document_uuid)s AND state = 'pending'",
            adapted,
        )
        return typing.cast('dict', cursor.fetchone())


def find_submission(api_url: str, tenant_uuid: str, key: str) -> dict | None:
    with _cursor() as cursor:
        cursor.execute(
            f'SELECT * FROM {_SUBMISSIONS} WHERE api_url = %s AND '
            'tenant_uuid = %s AND id::text = %s',
            (api_url, tenant_uuid, key),
        )
        return cursor.fetchone()


def project_submissions(
    api_url: str,
    tenant_uuid: str,
    project_uuid: str,
) -> list[dict]:
    with _cursor() as cursor:
        cursor.execute(
            f'SELECT * FROM {_SUBMISSIONS} WHERE api_url = %s AND '
            'tenant_uuid = %s AND project_uuid = %s AND '
            "state <> 'discarded' ORDER BY created_at DESC",
            (api_url, tenant_uuid, project_uuid),
        )
        return cursor.fetchall()


def update_submission(key: str, **values: object) -> None:
    adapted = _adapt(values)
    assignments = ', '.join(f'{name} = %({name})s' for name in adapted)
    with _cursor() as cursor:
        cursor.execute(
            f'UPDATE {_SUBMISSIONS} SET {assignments}, updated_at = now() '
            'WHERE id = %(key)s'.encode(),
            {**adapted, 'key': key},
        )


def lock_submission(key: str, token: str, seconds: int) -> bool:
    """Let only one request at a time work on an attempt."""
    with _cursor() as cursor:
        cursor.execute(
            f'UPDATE {_SUBMISSIONS} SET lock_token = %s, locked_until = now() '
            '+ make_interval(secs => %s) WHERE id = %s AND '
            '(locked_until IS NULL OR locked_until < now())',
            (token, seconds, key),
        )
        return cursor.rowcount == 1


def renew_lock(key: str, token: str, seconds: int) -> bool:
    """Extend the lock, unless somebody else has taken it over."""
    with _cursor() as cursor:
        cursor.execute(
            f'UPDATE {_SUBMISSIONS} SET locked_until = now() + '
            'make_interval(secs => %s) WHERE id = %s AND lock_token = %s',
            (seconds, key, token),
        )
        return cursor.rowcount == 1


def unlock_submission(key: str, token: str) -> None:
    with _cursor() as cursor:
        cursor.execute(
            f'UPDATE {_SUBMISSIONS} SET locked_until = NULL, '
            'lock_token = NULL WHERE id = %s AND lock_token = %s',
            (key, token),
        )


def delete_submission(key: str) -> None:
    with _cursor() as cursor:
        cursor.execute(f'DELETE FROM {_SUBMISSIONS} WHERE id = %s', (key,))


def deposition_rows(
    api_url: str,
    tenant_uuid: str,
    deposition_id: str,
    destination: str,
) -> list[dict]:
    """Every attempt on one draft, the discarded ones too: they may have
    written to it.
    """
    with _cursor() as cursor:
        cursor.execute(
            f'SELECT * FROM {_SUBMISSIONS} WHERE api_url = %s AND '
            'tenant_uuid = %s AND deposition_id = %s AND destination = %s '
            'ORDER BY created_at',
            (api_url, tenant_uuid, deposition_id, destination),
        )
        return cursor.fetchall()


def refresh_connection(key: UserKey, destination: str, values: dict) -> bool:
    """Store renewed tokens, unless the user has disconnected meanwhile."""
    with _cursor() as cursor:
        cursor.execute(
            f'UPDATE {_CONNECTIONS} SET access_token = %s, refresh_token = %s, '
            'expires_at = %s WHERE api_url = %s AND tenant_uuid = %s AND '
            'user_uuid = %s AND destination = %s AND access_token = %s',
            (
                values['access_token'],
                values['refresh_token'],
                values['expires_at'],
                *key,
                destination,
                values['previous_access_token'],
            ),
        )
        return cursor.rowcount == 1
