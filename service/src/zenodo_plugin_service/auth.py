import base64
import dataclasses
import json
import typing
import uuid

import fastapi
import httpx

from zenodo_plugin_service.config import get_config, url_allowed
from zenodo_plugin_service.errors import PluginError
from zenodo_plugin_service.wizard import Wizard


@dataclasses.dataclass(frozen=True)
class User:
    api_url: str
    tenant_uuid: str
    uuid: str
    first_name: str
    last_name: str
    affiliation: str | None
    wizard: Wizard

    @property
    def name(self) -> str:
        return f'{self.first_name} {self.last_name}'.strip()

    @property
    def key(self) -> tuple[str, str, str]:
        return self.api_url, self.tenant_uuid, self.uuid


def tenant_from_token(token: str) -> str:
    # Read only after the wizard has accepted the token.
    try:
        payload = token.split('.')[1]
        payload += '=' * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
        return str(uuid.UUID(claims['tenantUuid']))
    except (IndexError, KeyError, ValueError, AttributeError, TypeError):
        msg = 'The sign-in does not say which organization it is for.'
        raise PluginError(msg, 401) from None


def get_http(request: fastapi.Request) -> httpx.Client:
    return request.app.state.http


def current_user(
    http: typing.Annotated[httpx.Client, fastapi.Depends(get_http)],
    authorization: typing.Annotated[str, fastapi.Header()] = '',
    x_dsw_api_url: typing.Annotated[str, fastapi.Header()] = '',
) -> User:
    token = authorization.removeprefix('Bearer ').strip()
    api_url = x_dsw_api_url.strip().rstrip('/')
    if not token or not url_allowed(api_url, get_config().ALLOWED_API_URLS):
        msg = 'This Wizard instance is not allowed to use the service.'
        raise PluginError(msg, 401)
    wizard = Wizard(http, api_url, token)
    data = wizard.current_user()
    return User(
        api_url=api_url,
        tenant_uuid=tenant_from_token(token),
        uuid=data['uuid'],
        first_name=data.get('firstName') or '',
        last_name=data.get('lastName') or '',
        affiliation=data.get('affiliation'),
        wizard=wizard,
    )


CurrentUser = typing.Annotated[User, fastapi.Depends(current_user)]
