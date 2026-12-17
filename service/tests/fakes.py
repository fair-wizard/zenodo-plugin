"""In-memory Wizard and Zenodo, behaving as their source code does."""

import base64
import hashlib
import json
import re
import urllib.parse
import uuid

import httpx

WIZARD = 'https://wizard.example.org/api'
APP = 'https://wizard.example.org'
ZENODO = 'https://sandbox.zenodo.org'
PROJECT = '11111111-1111-1111-1111-111111111111'
EVENT = '22222222-2222-2222-2222-222222222222'
PACKAGE = '33333333-3333-3333-3333-333333333333'
PDF = ('tpl-report', 'fmt-pdf')
MADMP = ('tpl-madmp', 'fmt-json')
PLUGIN = '896a8be2-67c3-4984-8e29-0925f45f5bf2'
WORKSPACE = '55555555-5555-5555-5555-555555555555'


TENANT = '44444444-4444-4444-4444-444444444444'


def user_uuid(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_DNS, name))


def token(name: str) -> str:
    claims = base64.urlsafe_b64encode(
        json.dumps({'tenantUuid': TENANT, 'sub': name}).encode(),
    ).decode()
    return f'header.{claims}.{name}'


def document(
    uuid: str,
    pair: tuple[str, str] = PDF,
    state: str = 'DoneDocumentState',
    event: str | None = EVENT,
    name: str = 'My DMP',
) -> dict:
    return {
        'uuid': uuid,
        'name': name,
        'state': state,
        'createdAt': '2026-12-01T10:00:00Z',
        'projectEventUuid': event,
        'documentTemplate': {'uuid': pair[0]},
        'format': {'uuid': pair[1], 'name': pair[1].split('-')[1].upper()},
    }


class Unread(httpx.SyncByteStream):
    def __init__(self, content: bytes) -> None:
        self.content = content

    def __iter__(self):
        yield self.content


def transport(handle) -> httpx.MockTransport:
    def answer(request: httpx.Request) -> httpx.Response:
        response = handle(request)
        if not response.is_stream_consumed:
            return response
        return httpx.Response(
            response.status_code,
            headers=response.headers,
            stream=Unread(response.content),
        )

    return httpx.MockTransport(answer)


class World:
    def __init__(self) -> None:
        self.documents = [document('00000000-0000-0000-0000-000000000001')]
        self.settings: dict = {
            'eligibleDocuments': [
                {'templateUuid': PDF[0], 'formatUuid': PDF[1]},
            ],
            'madmpTemplates': [
                {
                    'knowledgeModelPackageUuid': PACKAGE,
                    'templateUuid': MADMP[0],
                    'formatUuid': MADMP[1],
                },
            ],
        }
        self.no_access: set[str] = set()
        self.may_generate = True
        self.created_documents = 0
        self.depositions: dict[str, dict] = {}
        self.creations = 0
        self.lose_create_response = False
        self.fail_upload: str | None = None
        self.community_fails = False
        self.token_lifetime = 3600
        # A Wizard with one workspace, which refuses to be told which.
        self.single_workspace = False
        # File contents by document, instead of the made-up ones.
        self.contents: dict[str, bytes] = {}

    def transport(self) -> httpx.MockTransport:
        return transport(self.handle)

    def handle(self, request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith(WIZARD):
            return self.wizard(request, request.url.path.removeprefix('/api'))
        # Downloads go to the checked address, naming the host in a header.
        if request.headers.get('host') == 'files.example.org':
            key = request.url.path.split('/')[1]
            if key in self.contents:
                return httpx.Response(200, content=self.contents[key])
            if url.endswith('.json'):
                return httpx.Response(200, json={'dmp': {'title': url}})
            return httpx.Response(200, content=f'content of {url}'.encode())
        if url.startswith(ZENODO):
            return self.zenodo(request, request.url.path)
        return httpx.Response(599)

    def wizard(self, request: httpx.Request, path: str) -> httpx.Response:
        name = request.headers['authorization'].rsplit('.', 1)[-1]
        if path == '/users/current':
            return httpx.Response(
                200,
                json={
                    'uuid': user_uuid(name),
                    'firstName': name,
                    'lastName': 'Doe',
                },
            )
        if name in self.no_access:
            return httpx.Response(403)
        if path == f'/projects/{PROJECT}':
            return httpx.Response(
                200,
                json={
                    'uuid': PROJECT,
                    'name': 'Ocean Study',
                    'knowledgeModelPackage': {'uuid': PACKAGE},
                    'workspaceUuid': WORKSPACE,
                },
            )
        if path == f'/projects/{PROJECT}/settings':
            return httpx.Response(200, json={'description': 'Waves & <tides>'})
        if path == f'/projects/{PROJECT}/documents':
            return httpx.Response(
                200,
                json={
                    '_embedded': {'documents': self.documents},
                    'page': {'totalPages': 1},
                },
            )
        if path == '/bootstrap/workspace':
            named = request.url.params.get('w')
            if (self.single_workspace and named) or (
                not self.single_workspace and named != WORKSPACE
            ):
                return httpx.Response(400)
            return httpx.Response(
                200,
                json={'pluginSettings': {PLUGIN: json.dumps(self.settings)}},
            )
        if path == '/bootstrap':
            return httpx.Response(
                200,
                json={'pluginSettings': {PLUGIN: self.settings}},
            )
        if path == '/documents':
            if not self.may_generate:
                return httpx.Response(403)
            body = json.loads(request.content)
            self.created_documents += 1
            created = document(
                f'00000000-0000-0000-0000-0000000000a{self.created_documents}',
                (body['documentTemplateUuid'], body['formatUuid']),
                'QueuedDocumentState',
                body['projectEventUuid'],
                body['name'],
            )
            self.documents.append(created)
            return httpx.Response(201, json=created)
        found = re.fullmatch(r'/documents/([^/]+)/download', path)
        if found:
            item = next(d for d in self.documents if d['uuid'] == found[1])
            extension = item['format']['name'].lower()
            return httpx.Response(
                200,
                json={
                    'url': f'https://files.example.org/{found[1]}/f.{extension}',
                },
            )
        return httpx.Response(404)

    def dump(self, key: str) -> dict:
        item = self.depositions[key]
        return {
            'id': int(key),
            'submitted': item['submitted'],
            'metadata': item['metadata'],
            'files': [
                {'filename': name, 'checksum': hashlib.md5(body).hexdigest()}
                for name, body in item['files'].items()
            ],
            'links': {
                'html': f'{ZENODO}/uploads/{key}',
                'bucket': f'{ZENODO}/api/files/bucket-{key}',
            },
        }

    def zenodo(self, request: httpx.Request, path: str) -> httpx.Response:
        if path == '/oauth/token':
            return httpx.Response(
                200,
                json={
                    'access_token': 'zen',
                    'refresh_token': 'ref',
                    'expires_in': self.token_lifetime,
                    'scope': 'deposit:write user:email',
                    'user': {'id': '7', 'email': 'a@example.org'},
                },
            )
        if path == '/api/deposit/depositions':
            if request.method == 'GET':
                return httpx.Response(
                    200,
                    json=[self.dump(key) for key in self.depositions],
                )
            self.creations += 1
            key = str(100 + self.creations)
            self.depositions[key] = {
                'metadata': json.loads(request.content)['metadata'],
                'files': {},
                'submitted': False,
            }
            if self.lose_create_response:
                self.lose_create_response = False
                msg = 'lost'
                raise httpx.ReadTimeout(msg)
            return httpx.Response(201, json=self.dump(key))
        found = re.fullmatch(r'/api/deposit/depositions/(\d+)(/.*)?', path)
        if found:
            key = found[1]
            if key not in self.depositions:
                return httpx.Response(410)
            if found[2] == '/actions/newversion':
                new = str(int(key) + 500)
                old = self.depositions[key]
                self.depositions.setdefault(
                    new,
                    {
                        'metadata': dict(old['metadata']),
                        'files': dict(old['files']),
                        'submitted': False,
                    },
                )
                return httpx.Response(201, json=self.dump(new))
            if request.method == 'PUT':
                body = json.loads(request.content)
                self.depositions[key]['metadata'] = body['metadata']
            if request.method == 'DELETE':
                del self.depositions[key]
                return httpx.Response(204)
            return httpx.Response(200, json=self.dump(key))
        found = re.fullmatch(r'/api/files/bucket-(\d+)/(.+)', path)
        if found:
            name = urllib.parse.unquote(found[2])
            if name == self.fail_upload:
                return httpx.Response(500)
            self.depositions[found[1]]['files'][name] = request.content
            return httpx.Response(201, json={})
        if path.endswith('/draft/review'):
            return httpx.Response(400 if self.community_fails else 200, json={})
        return httpx.Response(404)
