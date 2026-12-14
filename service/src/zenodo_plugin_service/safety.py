"""Error handling and checks on download addresses."""

import collections.abc
import fnmatch
import ipaddress
import logging
import socket
import traceback
import urllib.parse

import fastapi
import fastapi.exceptions
import fastapi.responses
import fastapi.routing

from zenodo_plugin_service.config import get_config
from zenodo_plugin_service.errors import PluginError

LOG = logging.getLogger(__name__)

# IPv6 ranges that lead to IPv4 or local addresses, though not all of them
# count as private.
_TRANSLATED = tuple(
    ipaddress.ip_network(item)
    for item in (
        '::/96',
        '64:ff9b:1::/48',
        '2002::/16',
        'fec0::/10',
    )
)


_NAT64 = ipaddress.ip_network('64:ff9b::/96')


def is_public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if ip in _NAT64:
        # What counts is the IPv4 address it stands for.
        ip = ipaddress.ip_address(int(ip) & 0xFFFFFFFF)
    return (
        ip.is_global
        and not ip.is_multicast
        and not any(ip in network for network in _TRANSLATED)
    )


_EXPECTED = (
    PluginError,
    fastapi.exceptions.HTTPException,
    fastapi.exceptions.RequestValidationError,
)


class SafeRoute(fastapi.routing.APIRoute):
    """Answers an unexpected exception in the service itself.

    Only the type and the place are logged, not the message, which can quote
    the data it failed on.
    """

    def get_route_handler(self) -> collections.abc.Callable:
        handle = super().get_route_handler()

        async def safely(request: fastapi.Request) -> fastapi.Response:
            try:
                return await handle(request)
            except _EXPECTED:
                raise
            except Exception as error:  # ruff: ignore[catch-exception-or-base-exception]
                frame = traceback.extract_tb(error.__traceback__)[-1]
                LOG.error(  # ruff: ignore[logging-error-instead-of-exception]
                    'Unexpected %s at %s:%s in %s',
                    type(error).__name__,
                    frame.filename,
                    frame.lineno,
                    self.path,
                )
                return fastapi.responses.JSONResponse(
                    {'message': 'Something went wrong in the service.'},
                    status_code=500,
                )

        return safely


def resolve(host: str, port: int) -> list[str]:
    found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    return [str(item[4][0]) for item in found]


def _listed(url: urllib.parse.SplitResult, allowed: str) -> bool:
    for entry in filter(None, (item.strip() for item in allowed.split(','))):
        pattern = urllib.parse.urlsplit(entry)
        if (
            url.scheme == pattern.scheme
            and url.port == pattern.port
            and fnmatch.fnmatchcase(url.hostname or '', pattern.hostname or '')
        ):
            return True
    return False


def download_target(url: str) -> tuple[str, dict[str, str], dict[str, str]]:
    """Where to fetch a link the Wizard gave: URL, headers and extensions.

    A link must be HTTPS to a public address, unless its origin is listed in
    ALLOWED_DOWNLOAD_URLS. The connection goes to the address that was checked,
    so that a name cannot resolve differently the second time.
    """
    refused = PluginError(
        'The Wizard gave a download address the service does not accept.',
        502,
    )
    try:  # ruff: ignore[too-many-statements-in-try-clause]
        parts = urllib.parse.urlsplit(url)
        port = parts.port
        if _listed(parts, get_config().ALLOWED_DOWNLOAD_URLS):
            return url, {}, {}
        if parts.scheme != 'https' or not parts.hostname or parts.username:
            raise refused
        addresses = resolve(parts.hostname, port or 443)
        if not addresses or not all(map(is_public, addresses)):
            raise refused
    except (ValueError, OSError) as error:
        raise refused from error
    address = addresses[0]
    netloc = f'[{address}]' if ':' in address else address
    if port:
        netloc += f':{port}'
    return (
        urllib.parse.urlunsplit(parts._replace(netloc=netloc)),
        {'Host': parts.netloc},
        {'sni_hostname': parts.hostname},
    )
