import fnmatch
import functools
import re
import urllib.parse

import pydantic_settings

PLUGIN_UUID = '896a8be2-67c3-4984-8e29-0925f45f5bf2'
DESTINATIONS = ('sandbox', 'production')


class Config(pydantic_settings.BaseSettings):
    DATABASE_URL: str = ''
    # Public address of this service, as the browser reaches it.
    PUBLIC_URL: str = 'http://localhost:8000'
    # Fernet key encrypting the stored Zenodo tokens.
    ENCRYPTION_KEY: str = ''
    # Comma-separated Wizard API URLs and application origins that may use this
    # service. `*` is allowed within a host name only.
    ALLOWED_API_URLS: str = ''
    ALLOWED_APP_ORIGINS: str = ''
    # Origins of document storage that is not public HTTPS, such as a local
    # one. Public HTTPS links need no entry.
    ALLOWED_DOWNLOAD_URLS: str = ''

    ZENODO_SANDBOX_URL: str = 'https://sandbox.zenodo.org'
    ZENODO_SANDBOX_CLIENT_ID: str = ''
    ZENODO_SANDBOX_CLIENT_SECRET: str = ''
    ZENODO_URL: str = 'https://zenodo.org'
    ZENODO_CLIENT_ID: str = ''
    ZENODO_CLIENT_SECRET: str = ''

    def zenodo(self, destination: str) -> tuple[str, str, str]:
        if destination == 'production':
            return (
                self.ZENODO_URL,
                self.ZENODO_CLIENT_ID,
                self.ZENODO_CLIENT_SECRET,
            )
        return (
            self.ZENODO_SANDBOX_URL,
            self.ZENODO_SANDBOX_CLIENT_ID,
            self.ZENODO_SANDBOX_CLIENT_SECRET,
        )


def url_allowed(url: str, allowed: str) -> bool:
    """Match scheme, port and path exactly, and the host against a pattern."""
    try:
        target = urllib.parse.urlsplit(url.rstrip('/'))
        _ = target.port
    except ValueError:
        return False
    if target.username or '?' in url or '#' in url:
        return False
    host = target.hostname or ''
    # Nothing that another URL parser could read differently.
    if not re.fullmatch(r'[a-z0-9._\-]+|[0-9a-f:]+', host):
        return False
    for entry in filter(None, (item.strip() for item in allowed.split(','))):
        pattern = urllib.parse.urlsplit(entry.rstrip('/'))
        if (
            target.scheme == pattern.scheme
            and target.port == pattern.port
            and target.path == pattern.path
            and fnmatch.fnmatchcase(host, pattern.hostname or '')
        ):
            return True
    return False


@functools.lru_cache
def get_config() -> Config:
    return Config()
