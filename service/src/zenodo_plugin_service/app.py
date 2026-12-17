import html
import json
import typing
import uuid

import fastapi
import fastapi.middleware.cors
import fastapi.responses
import httpx
import pydantic

from zenodo_plugin_service import connections, database, submissions
from zenodo_plugin_service.auth import CurrentUser, get_http
from zenodo_plugin_service.config import DESTINATIONS
from zenodo_plugin_service.errors import PluginError
from zenodo_plugin_service.safety import SafeRoute

if typing.TYPE_CHECKING:
    import collections.abc

Http = typing.Annotated[httpx.Client, fastapi.Depends(get_http)]
_TIMEOUT_SECONDS = 25.0


class CompleteRequest(pydantic.BaseModel):
    state: str
    code: str


def _script_json(value: object) -> str:
    return json.dumps(value).replace('<', '\\u003c')


def _callback_page(message: dict, pending: dict | None) -> str:
    """Asks before the code goes to the window that started the sign-in.

    Somebody else can start a sign-in and send a person to it. This page is the
    service's own, so no script of theirs can press its button, and it says
    which Wizard and user would get access.
    """
    origin = pending['app_origin'] if pending else None
    name = html.escape(pending['user_name'] or 'a user') if pending else ''
    question = (
        f'<p>Allow <strong>{name}</strong> of the Wizard at '
        f'<strong>{html.escape(str(origin))}</strong> '
        'to upload to your Zenodo account through this plugin?</p>'
        '<p>If you did not start this yourself, close this window.</p>'
        '<button id="allow">Allow</button>'
        if pending and message['code']
        else '<p>The sign-in was not completed. You can close this window.</p>'
    )
    return f"""<!doctype html>
<html lang="en"><meta charset="utf-8"><title>Zenodo sign-in</title>
<body><div id="text">{question}</div><script>
const message = {_script_json(message)}
const origin = {_script_json(origin)}
const send = () => {{
  window.opener.postMessage(message, origin)
  window.close()
}}
const button = document.getElementById('allow')
if (!window.opener || !origin) {{
  document.getElementById('text').textContent =
    'The sign-in could not be finished. Close this window and try again.'
}} else if (button) {{
  button.addEventListener('click', send)
}} else {{
  send()
}}
</script></body></html>"""


router = fastapi.APIRouter(route_class=SafeRoute)


@router.get('/health')
def health() -> dict:
    return {'status': 'healthy'}


@router.get('/connections')
def list_connections(user: CurrentUser) -> list[dict]:
    return [connections.describe(user, item) for item in DESTINATIONS]


@router.post('/connections/{destination}/start')
def start_connection(
    destination: str,
    user: CurrentUser,
    origin: typing.Annotated[str, fastapi.Header()] = '',
) -> dict:
    return connections.start(user, destination, origin)


@router.post('/connections/complete')
def complete_connection(
    body: CompleteRequest,
    user: CurrentUser,
    http: Http,
) -> dict:
    return connections.complete(http, user, body.state, body.code)


@router.delete('/connections/{destination}')
def disconnect(destination: str, user: CurrentUser) -> dict:
    database.delete_connection(user.key, destination)
    return connections.describe(user, destination)


@router.get('/oauth/callback')
def oauth_callback(
    state: str = '',
    code: str = '',
    error: str = '',
) -> fastapi.responses.HTMLResponse:
    message = {
        'type': 'zenodo-oauth',
        'state': state,
        'code': code,
        'error': error,
    }
    return fastapi.responses.HTMLResponse(
        _callback_page(message, connections.pending_sign_in(state)),
        headers={
            'Cache-Control': 'no-store',
            'Referrer-Policy': 'no-referrer',
            'X-Frame-Options': 'DENY',
            'Content-Security-Policy': "frame-ancestors 'none'",
        },
    )


@router.get('/licences')
def licences(
    destination: str,
    user: CurrentUser,
    http: Http,
    q: str = '',
) -> list[dict]:
    return connections.public_client(http, destination).licences(q)


@router.get('/communities')
def communities(
    destination: str,
    user: CurrentUser,
    http: Http,
    q: str = '',
) -> list[dict]:
    return connections.public_client(http, destination).communities(q)


@router.get('/projects/{project_uuid}/submissions')
def project_history(project_uuid: uuid.UUID, user: CurrentUser) -> list[dict]:
    return submissions.history(user, str(project_uuid))


@router.get('/projects/{project_uuid}/documents/{document_uuid}/submissions')
def document_history(
    project_uuid: uuid.UUID,
    document_uuid: uuid.UUID,
    user: CurrentUser,
) -> list[dict]:
    return submissions.history(user, str(project_uuid), str(document_uuid))


@router.post('/review')
def review(
    body: submissions.ReviewRequest,
    user: CurrentUser,
    http: Http,
) -> dict:
    return submissions.public_review(submissions.review(http, user, body))


@router.post('/submissions')
def submit(
    body: submissions.ReviewRequest,
    user: CurrentUser,
    http: Http,
) -> dict:
    return submissions.submit(http, user, body)


@router.post('/submissions/{submission_id}/advance')
def advance(submission_id: str, user: CurrentUser, http: Http) -> dict:
    return submissions.advance(http, user, submission_id)


@router.post('/submissions/{submission_id}/check')
def check(submission_id: str, user: CurrentUser, http: Http) -> dict:
    return submissions.check(http, user, submission_id)


@router.get('/submissions/{submission_id}/discard')
def discard_preview(submission_id: str, user: CurrentUser, http: Http) -> dict:
    return submissions.discard_preview(http, user, submission_id)


@router.post('/submissions/{submission_id}/discard')
def discard(submission_id: str, user: CurrentUser, http: Http) -> dict:
    return submissions.discard(http, user, submission_id)


def _plugin_error(
    _request: fastapi.Request,
    error: Exception,
) -> fastapi.responses.JSONResponse:
    assert isinstance(error, PluginError)  # ruff: ignore[assert]
    return fastapi.responses.JSONResponse(
        {'message': error.message},
        status_code=error.status,
    )


def create_app(
    transport: httpx.BaseTransport | None = None,
) -> fastapi.FastAPI:
    app = fastapi.FastAPI(title='Zenodo Plugin Service', version='0.1.0')
    # Redirects are not followed, so a user's token stays where it was sent.
    app.state.http = httpx.Client(
        timeout=_TIMEOUT_SECONDS,
        transport=transport,
    )

    app.add_middleware(
        middleware_class=fastapi.middleware.cors.CORSMiddleware,
        allow_origins=['*'],
        allow_methods=['*'],
        allow_headers=['*'],
    )
    app.add_exception_handler(
        PluginError,
        typing.cast(
            'collections.abc.Callable',
            _plugin_error,
        ),
    )
    app.include_router(router)

    return app
