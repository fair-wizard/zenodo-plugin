"""The parts of the Wizard API the service needs, called as the user."""

import time
import typing

import httpx

from zenodo_plugin_service import safety
from zenodo_plugin_service.config import PLUGIN_UUID
from zenodo_plugin_service.errors import PluginError
from zenodo_plugin_service.plugin_settings import (
    PluginSettings,
    parse_settings,
)

_PAGE_SIZE = 100
_MAX_PAGES = 100
_MAX_DOCUMENT_BYTES = 100 * 1024 * 1024
_MAX_JSON_BYTES = 10 * 1024 * 1024
_MAX_SECONDS = 120
# A few kilobytes of compressed data can unpack to gigabytes.
_PLAIN = {'Accept-Encoding': 'identity'}
_OK = 200
_BAD_REQUEST = 400
_NOT_FOUND = 404
_DENIED = (401, 403)


def _read(response: httpx.Response, limit: int) -> bytes:
    if response.headers.get('content-encoding', 'identity') != 'identity':
        msg = 'The Wizard answered in an encoding the service does not accept.'
        raise PluginError(msg, 502)
    content = bytearray()
    deadline = time.monotonic() + _MAX_SECONDS
    for chunk in response.iter_raw():
        content += chunk
        if len(content) > limit or time.monotonic() > deadline:
            msg = 'The Wizard sent too much, or too slowly.'
            raise PluginError(msg, 502)
    return bytes(content)


class Wizard:
    def __init__(self, http: httpx.Client, api_url: str, token: str) -> None:
        self.http = http
        self.api_url = api_url
        self.headers = {'Authorization': f'Bearer {token}'}

    def _request(
        self,
        method: str,
        path: str,
        **kwargs: typing.Any,  # ruff: ignore[any-type]
    ) -> httpx.Response:
        try:
            with self.http.stream(
                method,
                self.api_url + path,
                headers=self.headers | _PLAIN,
                **kwargs,
            ) as response:
                body = _read(response, _MAX_JSON_BYTES)
                return httpx.Response(response.status_code, content=body)
        except httpx.HTTPError as error:
            msg = 'The Wizard could not be reached.'
            raise PluginError(msg, 502) from error

    @staticmethod
    def _json(response: httpx.Response) -> typing.Any:  # ruff: ignore[any-type]
        if response.status_code in _DENIED:
            msg = 'You do not have permission for this in the Wizard.'
            raise PluginError(msg, 403)
        if response.status_code == _NOT_FOUND:
            msg = 'This no longer exists in the Wizard.'
            raise PluginError(msg, 404)
        if not response.is_success:
            msg = f'The Wizard refused the request ({response.status_code}).'
            raise PluginError(msg, 502)
        return response.json()

    def current_user(self) -> dict:
        return self._json(self._request('GET', '/users/current'))

    def project(self, project_uuid: str) -> dict:
        return self._json(self._request('GET', f'/projects/{project_uuid}'))

    def project_description(self, project_uuid: str) -> str | None:
        # The settings may be closed to a viewer; the description is optional.
        response = self._request('GET', f'/projects/{project_uuid}/settings')
        if response.status_code != _OK:
            return None
        body = response.json()
        return body.get('description') or (body.get('data') or {}).get(
            'description',
        )

    def documents(self, project_uuid: str) -> list[dict]:
        """Every document of the project that the user can download."""
        documents: list[dict] = []
        page = 0
        while True:
            body = self._json(
                self._request(
                    'GET',
                    f'/projects/{project_uuid}/documents',
                    params={'page': page, 'size': _PAGE_SIZE},
                ),
            )
            documents += body['_embedded']['documents']
            page += 1
            if page >= body['page']['totalPages']:
                return documents
            if page >= _MAX_PAGES:
                msg = 'The project has too many documents.'
                raise PluginError(msg)

    def create_document(self, body: dict) -> dict:
        return self._json(self._request('POST', '/documents', json=body))

    def download_url(self, document_uuid: str) -> str:
        link = self._json(
            self._request('GET', f'/documents/{document_uuid}/download'),
        )
        return link['url']

    def download(self, document_uuid: str) -> bytes:
        url, headers, extensions = safety.download_target(
            self.download_url(document_uuid),
        )
        # The presigned link carries its own authorization.
        try:
            with self.http.stream(
                'GET',
                url,
                headers=headers | _PLAIN,
                extensions=extensions,
            ) as response:
                response.raise_for_status()
                return _read(response, _MAX_DOCUMENT_BYTES)
        except httpx.HTTPError as error:
            msg = 'The document could not be downloaded from the Wizard.'
            raise PluginError(msg, 502) from error

    def settings(self, workspace_uuid: str | None) -> PluginSettings:
        """The plugin settings in force in the project's workspace.

        A Wizard with several workspaces is told which one. One with a single
        workspace assigns it itself, as its own client never names it, and
        refuses a request that does.
        """
        response = None
        if workspace_uuid:
            response = self._request(
                'GET',
                '/bootstrap/workspace',
                params={'w': workspace_uuid},
            )
        if response is None or response.status_code == _BAD_REQUEST:
            response = self._request('GET', '/bootstrap/workspace')
        if response.status_code == _NOT_FOUND:
            response = self._request('GET', '/bootstrap')
        raw = self._json(response).get('pluginSettings') or {}
        return parse_settings(raw.get(PLUGIN_UUID))
