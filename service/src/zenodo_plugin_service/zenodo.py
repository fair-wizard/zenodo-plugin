"""Zenodo's OAuth, deposit, community and licence APIs."""

import typing
import urllib.parse

import httpx

from zenodo_plugin_service.errors import PluginError

SCOPES = 'deposit:write user:email'

_GONE = (404, 410)
_DENIED = (401, 403)


class ZenodoError(PluginError):
    def __init__(self, message: str, remote_status: int | None) -> None:
        super().__init__(message, 502)
        self.remote_status = remote_status

    @property
    def gone(self) -> bool:
        return self.remote_status in _GONE


def authorize_url(
    base: str,
    client_id: str,
    redirect_uri: str,
    state: str,
) -> str:
    query = urllib.parse.urlencode(
        {
            'response_type': 'code',
            'client_id': client_id,
            'redirect_uri': redirect_uri,
            'scope': SCOPES,
            'state': state,
        },
    )
    return f'{base}/oauth/authorize?{query}'


def request_token(
    http: httpx.Client,
    base: str,
    data: dict[str, str],
) -> dict:
    try:
        response = http.post(f'{base}/oauth/token', data=data)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as error:
        msg = 'Zenodo did not accept the sign-in. Connect your account again.'
        raise PluginError(msg, 401) from error


class Zenodo:
    def __init__(self, http: httpx.Client, base: str, token: str = '') -> None:
        self.http = http
        self.base = base
        self.headers = {'Authorization': f'Bearer {token}'} if token else {}

    def _request(
        self,
        method: str,
        url: str,
        **kwargs: typing.Any,  # ruff: ignore[any-type]
    ) -> typing.Any:  # ruff: ignore[any-type]
        if not url.startswith('http'):
            url = f'{self.base}/api{url}'
        # Never send the token anywhere but to this Zenodo.
        if not url.startswith(self.base + '/'):
            msg = 'Zenodo returned an unexpected address.'
            raise ZenodoError(msg, None)
        try:
            response = self.http.request(
                method,
                url,
                headers=self.headers,
                **kwargs,
            )
        except httpx.HTTPError as error:
            msg = 'Zenodo could not be reached. Try again.'
            raise ZenodoError(msg, None) from error
        if response.status_code in _DENIED:
            msg = 'Your Zenodo account does not have access to this.'
            raise ZenodoError(msg, response.status_code)
        if response.status_code in _GONE:
            msg = 'This no longer exists in Zenodo.'
            raise ZenodoError(msg, response.status_code)
        if not response.is_success:
            msg = f'Zenodo refused the request ({response.status_code}).'
            raise ZenodoError(msg, response.status_code)
        return response.json() if response.content else None

    def create_deposition(self, metadata: dict) -> dict:
        return self._request(
            'POST',
            '/deposit/depositions',
            json={'metadata': metadata},
        )

    def deposition(self, deposition_id: str) -> dict:
        return self._request('GET', f'/deposit/depositions/{deposition_id}')

    def find_by_keyword(self, keyword: str) -> dict | None:
        recent = self._request(
            'GET',
            '/deposit/depositions',
            params={'size': 25, 'sort': 'mostrecent'},
        )
        return next(
            (
                item
                for item in recent
                if keyword in (item.get('metadata') or {}).get('keywords', [])
            ),
            None,
        )

    def update_deposition(self, deposition_id: str, metadata: dict) -> dict:
        return self._request(
            'PUT',
            f'/deposit/depositions/{deposition_id}',
            json={'metadata': metadata},
        )

    def delete_deposition(self, deposition_id: str) -> None:
        self._request('DELETE', f'/deposit/depositions/{deposition_id}')

    def new_version(self, deposition_id: str) -> dict:
        """Create the next version's draft, or get the one there already is."""
        result = self._request(
            'POST',
            f'/deposit/depositions/{deposition_id}/actions/newversion',
        )
        latest = (result.get('links') or {}).get('latest_draft')
        if str(result['id']) == deposition_id and latest:
            return self._request('GET', latest)
        return result

    def upload(self, bucket_url: str, filename: str, content: bytes) -> None:
        name = urllib.parse.quote(filename, safe='')
        self._request('PUT', f'{bucket_url}/{name}', content=content)

    def select_community(self, deposition_id: str, community_id: str) -> None:
        self._request(
            'PUT',
            f'/records/{deposition_id}/draft/review',
            json={
                'type': 'community-submission',
                'receiver': {'community': community_id},
            },
        )

    def communities(self, query: str) -> list[dict]:
        body = self._request(
            'GET',
            '/communities',
            params={'q': query, 'size': 10},
        )
        return [
            {
                'id': hit['id'],
                'slug': hit['slug'],
                'title': hit['metadata']['title'],
            }
            for hit in body['hits']['hits']
        ]

    def licences(self, query: str) -> list[dict]:
        body = self._request(
            'GET',
            '/vocabularies/licenses',
            params={'q': query, 'size': 20},
        )
        return [
            {
                'id': hit['id'],
                'title': (hit.get('title') or {}).get('en') or hit['id'],
            }
            for hit in body['hits']['hits']
        ]
