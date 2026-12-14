"""The user's Zenodo accounts (OAuth authorization code flow)."""

import datetime as dt
import hashlib
import re
import secrets
import urllib.parse

import cryptography.fernet
import httpx

from zenodo_plugin_service import database, zenodo
from zenodo_plugin_service.auth import User
from zenodo_plugin_service.config import DESTINATIONS, get_config
from zenodo_plugin_service.errors import PluginError

_STATE_LIFETIME = dt.timedelta(minutes=10)
_REFRESH_MARGIN = dt.timedelta(minutes=5)


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def _fernet() -> cryptography.fernet.Fernet:
    return cryptography.fernet.Fernet(get_config().ENCRYPTION_KEY)


def _encrypt(value: str | None) -> str | None:
    return _fernet().encrypt(value.encode()).decode() if value else None


def _decrypt(value: str) -> str:
    return _fernet().decrypt(value.encode()).decode()


def _hash(state: str) -> str:
    return hashlib.sha256(state.encode()).hexdigest()


def redirect_uri() -> str:
    return get_config().PUBLIC_URL.rstrip('/') + '/oauth/callback'


def _client(destination: str) -> tuple[str, str, str]:
    if destination not in DESTINATIONS:
        msg = 'Unknown Zenodo destination.'
        raise PluginError(msg)
    base, client_id, client_secret = get_config().zenodo(destination)
    if not client_id:
        msg = f'Connecting to this Zenodo ({destination}) is not configured.'
        raise PluginError(msg)
    return base, client_id, client_secret


def describe(user: User, destination: str) -> dict:
    row = database.find_connection(user.key, destination)
    expired = bool(
        row
        and row['expires_at']
        and row['expires_at'] <= _now()
        and not row['refresh_token'],
    )
    return {
        'destination': destination,
        'status': 'expired' if expired else 'connected' if row else 'none',
        'account': (row['zenodo_email'] or f'User {row["zenodo_user_id"]}')
        if row
        else None,
        'accountId': row['zenodo_user_id'] if row else None,
        'expiresAt': row['expires_at'].isoformat()
        if row and row['expires_at']
        else None,
    }


def start(user: User, destination: str, app_origin: str) -> dict:
    base, client_id, _ = _client(destination)
    if not origin_allowed(user.api_url, app_origin):
        msg = 'This Wizard instance is not allowed to use the service.'
        raise PluginError(msg, 403)
    state = secrets.token_urlsafe(32)
    database.save_state(
        _hash(state),
        user.key,
        destination,
        app_origin,
        _now() + _STATE_LIFETIME,
        user.name,
    )
    url = zenodo.authorize_url(base, client_id, redirect_uri(), state)
    return {
        'authorizeUrl': url,
        'state': state,
        # Where the result of the sign-in comes from.
        'callbackOrigin': _origin(redirect_uri()),
    }


def pending_sign_in(state: str) -> dict | None:
    return database.find_state(_hash(state))


def _tokens(token: dict) -> dict:
    expires_in = token.get('expires_in')
    return {
        'access_token': _encrypt(token['access_token']),
        'refresh_token': _encrypt(token.get('refresh_token')),
        'expires_at': _now() + dt.timedelta(seconds=int(expires_in))
        if expires_in
        else None,
    }


def _origin(url: str) -> str:
    """The origin as a browser writes it."""
    parts = urllib.parse.urlsplit(url)
    default = {'http': 80, 'https': 443}.get(parts.scheme)
    port = '' if parts.port in {None, default} else f':{parts.port}'
    return f'{parts.scheme}://{parts.hostname}{port}'


def _paired(entry: str, api_url: str, app_origin: str) -> bool:
    """Match `api-url=origin`; a `*` on both sides stands for the same name."""
    api, _, origin = entry.partition('=')
    if api.count('*') == 1 and origin.count('*') == 1:
        pattern = re.escape(api).replace(r'\*', '([a-z0-9-]+)')
        found = re.fullmatch(pattern, api_url)
        return bool(found) and origin.replace('*', found[1]) == app_origin
    return api.rstrip('/') == api_url and origin == app_origin


def _entries(value: str) -> list[str]:
    items = (item.strip().rstrip('/') for item in value.split(','))
    return [item for item in items if item]


def origin_allowed(api_url: str, app_origin: str) -> bool:
    """Whether the application at `app_origin` belongs to `api_url`.

    The sign-in code is handed to that origin, so one instance must not be able
    to have it sent to another's. It is the API's own origin, or one paired with
    it (`api-url=origin`), or the only configured origin of the only instance.
    """
    if app_origin == _origin(api_url):
        return True
    apis = _entries(get_config().ALLOWED_API_URLS)
    origins = _entries(get_config().ALLOWED_APP_ORIGINS)
    if any(_paired(item, api_url, app_origin) for item in origins):
        return True
    return (
        len(apis) == 1
        and '*' not in apis[0]
        and origins == [app_origin]
        and '*' not in app_origin
    )


def complete(
    http: httpx.Client,
    user: User,
    state: str,
    code: str,
) -> dict:
    # Only the user who started the sign-in can finish it, so nobody can have
    # their Zenodo account linked to somebody else's Wizard user.
    row = database.find_state(_hash(state))
    if not row or (row['api_url'], row['tenant_uuid'], row['user_uuid']) != (
        user.key
    ):
        msg = 'The sign-in expired. Connect your account again.'
        raise PluginError(msg)
    database.delete_state(_hash(state))
    base, client_id, client_secret = _client(row['destination'])
    token = zenodo.request_token(
        http,
        base,
        {
            'grant_type': 'authorization_code',
            'code': code,
            'client_id': client_id,
            'client_secret': client_secret,
            'redirect_uri': redirect_uri(),
        },
    )
    if 'deposit:write' not in str(token.get('scope', '')):
        msg = 'Zenodo did not grant permission to upload. Connect again.'
        raise PluginError(msg)
    account = token.get('user') or {}
    database.save_connection(
        user.key,
        row['destination'],
        {
            'zenodo_user_id': str(account['id']),
            'zenodo_email': account.get('email'),
        }
        | _tokens(token),
    )
    return describe(user, row['destination'])


def client_for(
    http: httpx.Client,
    user: User,
    destination: str,
) -> tuple[zenodo.Zenodo, dict]:
    """A Zenodo client acting as the user, refreshing the token if needed."""
    row = database.find_connection(user.key, destination)
    if not row:
        msg = 'Connect your Zenodo account first.'
        raise PluginError(msg, 409)
    base, client_id, client_secret = _client(destination)
    access = _decrypt(row['access_token'])
    if row['expires_at'] and row['expires_at'] - _REFRESH_MARGIN <= _now():
        if not row['refresh_token']:
            msg = 'Your Zenodo authorization expired. Connect again.'
            raise PluginError(msg, 409)
        token = zenodo.request_token(
            http,
            base,
            {
                'grant_type': 'refresh_token',
                'refresh_token': _decrypt(row['refresh_token']),
                'client_id': client_id,
                'client_secret': client_secret,
            },
        )
        renewed = database.refresh_connection(
            user.key,
            destination,
            _tokens(token) | {'previous_access_token': row['access_token']},
        )
        if not renewed:
            msg = 'Your Zenodo connection changed. Try again.'
            raise PluginError(msg, 409)
        access = token['access_token']
    return zenodo.Zenodo(http, base, access), describe(user, destination)


def public_client(http: httpx.Client, destination: str) -> zenodo.Zenodo:
    """For what Zenodo shows to anybody."""
    if destination not in DESTINATIONS:
        msg = 'Unknown Zenodo destination.'
        raise PluginError(msg)
    return zenodo.Zenodo(http, get_config().zenodo(destination)[0])
