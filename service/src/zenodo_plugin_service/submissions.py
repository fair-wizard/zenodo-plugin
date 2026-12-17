"""Preparing, uploading and looking up submissions.

An upload is a series of short steps, one per request, recorded in the
database, so that it survives gateway timeouts and lost responses and can be
resumed without creating a second draft.
"""

import collections.abc
import contextlib
import datetime as dt
import hashlib
import json
import operator
import threading
import uuid

import httpx
import pydantic

from zenodo_plugin_service import (
    connections,
    database,
    drafts,
    selection,
    zenodo,
)
from zenodo_plugin_service.auth import User
from zenodo_plugin_service.errors import PluginError
from zenodo_plugin_service.plugin_settings import PluginSettings

# Longer than any one step; it is renewed around the transfers.
_LOCK_SECONDS = 600
# Files held in memory at once, in this process and for one user.
_MAX_TRANSFERS = 8
_MAX_TRANSFERS_PER_INSTANCE = 3
_transferring: set[tuple[str, str, str]] = set()
_transfers_guard = threading.Lock()
# Zenodo's search of one's drafts lags behind their creation.
_SEARCH_DELAY = dt.timedelta(seconds=90)
_NOT_JSON = (
    'The maDMP is not a JSON file. An administrator has to choose a JSON '
    'format for the maDMP template in the plugin settings.'
)


class ReviewRequest(pydantic.BaseModel):
    projectUuid: uuid.UUID
    documentUuid: uuid.UUID
    documentOnly: bool = False
    separate: bool = False
    targetId: str | None = None
    generatedUuid: str | None = None
    fingerprint: str | None = None


def _now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


def serialize(row: dict, user: User) -> dict:
    return {
        'id': str(row['id']),
        'documentUuid': row['document_uuid'],
        'userName': row['user_name'],
        'mine': row['user_uuid'] == user.uuid,
        'createdAt': row['created_at'].isoformat(),
        'destination': row['destination'],
        # The account's address is its owner's business only.
        'account': row['zenodo_account']
        if row['user_uuid'] == user.uuid
        else None,
        'action': row['action'],
        'state': row['state'],
        'files': [
            {key: item[key] for key in ('filename', 'role', 'status')}
            | {'replaces': item['action'] == 'replace'}
            for item in row['files']
        ],
        'draftUrl': row['draft_url'],
        'community': row['community'],
        'communityStatus': row['community_status'],
        'metadataSkipped': row['metadata_skipped'],
        'error': row['error'],
        'remoteState': row['remote_state'],
        'checkedAt': row['checked_at'].isoformat()
        if row['checked_at']
        else None,
    }


# Reading history


def _visible(user: User, project_uuid: str) -> list[dict]:
    """Submissions of documents the user can currently download."""
    downloadable = {
        item['uuid'] for item in user.wizard.documents(project_uuid)
    }
    return [
        row
        for row in database.project_submissions(
            user.api_url,
            user.tenant_uuid,
            project_uuid,
        )
        if row['document_uuid'] in downloadable
    ]


def history(
    user: User,
    project_uuid: str,
    document_uuid: str | None = None,
) -> list[dict]:
    return [
        serialize(row, user)
        for row in _visible(user, project_uuid)
        if document_uuid is None or row['document_uuid'] == document_uuid
    ]


def _load(user: User, submission_id: str) -> dict:
    """A submission the user may see."""
    row = database.find_submission(
        user.api_url,
        user.tenant_uuid,
        submission_id,
    )
    if row and any(
        item['uuid'] == row['document_uuid']
        for item in user.wizard.documents(row['project_uuid'])
    ):
        return row
    msg = 'The submission does not exist or you cannot access it.'
    raise PluginError(msg, 404)


# Preparing


def _blocked(reason: str, **extra: object) -> dict:
    return {'status': 'blocked', 'reason': reason, **extra}


def _companion(
    user: User,
    settings: PluginSettings,
    project: dict,
    documents: list[dict],
    selected: dict,
    request: ReviewRequest,
) -> tuple[dict | None, dict | None]:
    """The maDMP to send along, or what to tell the user instead."""
    madmp = settings.madmp_for(project['knowledgeModelPackage']['uuid'])
    assert madmp is not None  # ruff: ignore[assert]
    found = selection.find_companion(
        documents,
        selected,
        madmp.templateUuid,
        madmp.formatUuid,
    )
    if found and found['state'] == selection.DONE:
        return found, None
    if found:
        return None, {'status': 'generating', 'generatedUuid': found['uuid']}
    if any(item['uuid'] == request.generatedUuid for item in documents):
        return None, _blocked('Generating the maDMP failed in the Wizard.')
    try:
        created = user.wizard.create_document(
            {
                'name': f'{project["name"]} maDMP',
                'projectUuid': project['uuid'],
                'projectEventUuid': selected.get('projectEventUuid'),
                'documentTemplateUuid': madmp.templateUuid,
                'formatUuid': madmp.formatUuid,
            },
        )
    except PluginError as error:
        if error.status == 403:  # ruff: ignore[magic-value-comparison]
            return None, _blocked(
                'There is no maDMP for this version of the questionnaire and '
                'you cannot generate one. Ask someone who can edit the '
                'project to generate it.',
            )
        return None, _blocked(f'The maDMP cannot be generated. {error.message}')
    if created.get('projectEventUuid') != selected.get('projectEventUuid'):
        return None, _blocked(
            'The questionnaire has changed since this document was made, and '
            'a matching maDMP cannot be generated. Generate both again.',
        )
    return None, {'status': 'generating', 'generatedUuid': created['uuid']}


def _existing_draft(
    client: zenodo.Zenodo,
    target: dict,
) -> tuple[dict | None, dict | None]:
    if not target['deposition_id']:
        return None, _blocked('That submission never reached Zenodo.')
    try:
        return client.deposition(target['deposition_id']), None
    except zenodo.ZenodoError as error:
        if error.gone:
            return None, _blocked(
                'That draft was deleted in Zenodo. Start a new submission.',
                canStartFresh=True,
            )
        return None, _blocked(
            'The state of that draft cannot be verified, so it will not be '
            f'changed. {error.message}',
            targetUrl=target['draft_url'],
        )


def review(
    http: httpx.Client,
    user: User,
    request: ReviewRequest,
) -> dict:
    """What would be uploaded. Generates the maDMP if it is missing."""
    project_uuid = str(request.projectUuid)
    project = user.wizard.project(project_uuid)
    settings = user.wizard.settings(project.get('workspaceUuid'))
    documents = user.wizard.documents(project_uuid)
    selected = next(
        (
            item
            for item in documents
            if item['uuid'] == str(request.documentUuid)
        ),
        None,
    )
    if not selected:
        msg = 'You cannot download this document.'
        raise PluginError(msg, 403)

    rows = _visible(user, project_uuid)
    target = None
    if request.targetId:
        target = next(
            (row for row in rows if str(row['id']) == request.targetId),
            None,
        )
        if not target:
            msg = 'The submission to update is not available.'
            raise PluginError(msg, 404)
    destination = target['destination'] if target else settings.destination

    unfinished = next(
        (
            row
            for row in rows
            if row['state'] == 'pending'
            and row['user_uuid'] == user.uuid
            and row['document_uuid'] == selected['uuid']
            and row['destination'] == destination
        ),
        None,
    )
    if unfinished:
        return {
            'status': 'unfinished',
            'submission': serialize(unfinished, user),
        }
    if not target and not request.separate:
        # Submitted meanwhile, from another tab or by someone else: a new
        # draft only when the user asks for a separate one.
        submitted = [
            row
            for row in rows
            if row['document_uuid'] == selected['uuid']
            and row['destination'] == destination
            and row['state'] in {'pending', 'done'}
        ]
        if submitted:
            return {
                'status': 'submitted',
                'submissions': [serialize(row, user) for row in submitted],
            }

    # Eligibility first: the action is offered on every document.
    plan = selection.plan(
        settings,
        selected,
        project['knowledgeModelPackage']['uuid'],
    )
    if not plan.mode:
        return _blocked(plan.reason or '')
    if selected['state'] != selection.DONE:
        return _blocked(
            'The document is still being generated. You can submit it when it '
            'is finished.'
            if selected['state'] in selection.RUNNING
            else 'Generating this document failed.',
        )

    if connections.describe(user, destination)['status'] != 'connected':
        return {'status': 'connect', 'destination': destination}
    client, account = connections.client_for(http, user, destination)

    chosen = [(selected, 'document')]
    if plan.mode == 'madmpOnly':
        chosen = [(selected, 'madmp')]
    elif plan.mode == 'withMadmp' and not (
        request.documentOnly and plan.document_only_allowed
    ):
        companion, instead = _companion(
            user,
            settings,
            project,
            documents,
            selected,
            request,
        )
        if instead:
            if instead['status'] == 'blocked':
                instead['canSendDocumentOnly'] = plan.document_only_allowed
            return instead
        assert companion is not None  # ruff: ignore[assert]
        chosen.append((companion, 'madmp'))

    files: list[dict] = []
    for document, role in chosen:
        url = user.wizard.download_url(document['uuid'])
        if role == 'madmp' and not selection.may_be_json(document, url):
            return _blocked(
                _NOT_JSON,
                canSendDocumentOnly=plan.mode == 'withMadmp'
                and plan.document_only_allowed,
            )
        name = (
            selection.madmp_filename(project['name'])
            if role == 'madmp' and len(chosen) > 1
            else selection.filename(document, url)
        )
        if any(item['filename'] == name for item in files):
            name = f'maDMP-{name}'
        files.append(
            {
                'documentUuid': document['uuid'],
                'filename': name,
                'role': role,
                'generated': document['uuid'] == request.generatedUuid,
                'action': 'add',
                'expectedMd5': None,
            },
        )

    description = user.wizard.project_description(project_uuid)
    metadata = drafts.proposed_metadata(
        project['name'],
        description,
        user.first_name,
        user.last_name,
        user.affiliation,
        settings.licence.id,
        settings.visibility,
    )
    result = {
        'status': 'ready',
        'action': 'create',
        'destination': destination,
        'account': account['account'],
        'accountId': account['accountId'],
        'files': files,
        'metadata': metadata,
        'licenceTitle': settings.licence.title,
        'community': settings.community.model_dump()
        if settings.community
        and destination == settings.destination
        and not target
        else None,
        'keptFiles': [],
        'changes': [],
        'metadataNote': None,
        'currentVisibility': None,
        'configuredVisibility': settings.visibility,
        # Shown before upload: it becomes public with the record.
        'description': description,
        'targetId': request.targetId,
        'targetUrl': None,
        'canSendDocumentOnly': plan.mode == 'withMadmp'
        and plan.document_only_allowed
        and len(chosen) > 1,
        'earlier': [],
    }

    if not target:
        if not request.separate:
            # Offered for a regenerated document: only the user can tell which
            # earlier draft it replaces.
            result['earlier'] = [
                serialize(row, user)
                for row in rows
                if row['document_uuid'] != selected['uuid']
                and row['state'] == 'done'
            ]
        return _seal(result)

    deposition, instead = _existing_draft(client, target)
    if instead:
        return instead
    assert deposition is not None  # ruff: ignore[assert]
    result['action'] = 'newVersion' if deposition['submitted'] else 'update'
    result['targetUrl'] = target['draft_url']

    downloadable = {item['uuid'] for item in documents}
    chain = [
        row
        for row in database.deposition_rows(
            user.api_url,
            user.tenant_uuid,
            target['deposition_id'],
            destination,
        )
        if row['document_uuid'] in downloadable
    ]
    written = {
        item['filename']: item['md5']
        for row in chain
        for item in row['files']
        if item['status'] == 'uploaded'
    }
    remote = drafts.checksums(deposition)
    for item in files:
        name = item['filename']
        if name not in remote:
            continue
        if remote[name] != written.get(name):
            return _blocked(
                f'"{name}" in the draft was not uploaded by the plugin or was '
                'changed in Zenodo. Replace it in Zenodo instead.',
                targetUrl=target['draft_url'],
            )
        item['action'] = 'replace'
        item['expectedMd5'] = remote[name]
    result['keptFiles'] = sorted(
        set(remote) - {item['filename'] for item in files},
    )

    baseline = max(
        (row for row in chain if row['written_metadata']),
        key=operator.itemgetter('written_at'),
        default=None,
    )
    sent = baseline['written_metadata'] if baseline else {}
    seen = (baseline['seen_metadata'] if baseline else None) or {}
    changes, note = drafts.metadata_changes(
        sent,
        seen,
        deposition['metadata'],
        metadata,
    )
    result['changes'] = changes
    result['metadataNote'] = note
    result['metadata'] = sent | {
        change['field']: change['proposed'] for change in changes
    }
    result['currentVisibility'] = deposition['metadata'].get('access_right')
    result['_baseline'] = {
        'written_metadata': sent or None,
        'seen_metadata': seen or None,
        'written_at': baseline['written_at'] if baseline else None,
    }
    return _seal(result)


def _seal(result: dict) -> dict:
    """Fingerprint what the user approves."""
    approved = {
        key: result[key]
        for key in (
            'action',
            'destination',
            'accountId',
            'metadata',
            'community',
            'changes',
            'targetId',
            'currentVisibility',
            'configuredVisibility',
            'description',
        )
    }
    approved['files'] = [
        (item['documentUuid'], item['filename'], item['action'])
        for item in result['files']
    ]
    result['fingerprint'] = hashlib.sha256(
        json.dumps(approved, sort_keys=True).encode(),
    ).hexdigest()
    return result


# Uploading


def public_review(review_result: dict) -> dict:
    """The review without what only the service needs."""
    return {k: v for k, v in review_result.items() if k != '_baseline'}


def submit(http: httpx.Client, user: User, request: ReviewRequest) -> dict:
    """Record the attempt the user approved. Nothing is sent yet."""
    current = review(http, user, request)
    if current['status'] == 'unfinished':
        return {'submission': current['submission']}
    if (
        current['status'] != 'ready'
        or current['fingerprint'] != request.fingerprint
    ):
        return {'review': public_review(current)}

    submission_id = str(uuid.uuid4())
    metadata = dict(current['metadata'])
    if current['action'] == 'create':
        metadata['keywords'] = [drafts.marker(submission_id)]
    target = None
    if current['targetId']:
        target = _load(user, current['targetId'])
    row = database.insert_submission(
        {
            'id': submission_id,
            'api_url': user.api_url,
            'tenant_uuid': user.tenant_uuid,
            'project_uuid': str(request.projectUuid),
            'document_uuid': str(request.documentUuid),
            'user_uuid': user.uuid,
            'user_name': user.name,
            'destination': current['destination'],
            'zenodo_user_id': current['accountId'],
            'zenodo_account': current['account'],
            'action': current['action'],
            'state': 'pending',
            'deposition_id': target['deposition_id'] if target else None,
            'draft_url': target['draft_url'] if target else None,
            'files': [
                item | {'status': 'pending', 'md5': None}
                for item in current['files']
            ],
            'sent_metadata': metadata,
            **current.get('_baseline', {}),
            'metadata_write': bool(current['changes']),
            'community': current['community'],
        },
    )
    return {'submission': serialize(row, user)}


def _open_draft(client: zenodo.Zenodo, row: dict) -> None:
    key = str(row['id'])
    if row['action'] == 'update':
        deposition = client.deposition(row['deposition_id'])
        if deposition['submitted']:
            msg = 'The draft was published meanwhile. Discard this attempt.'
            raise PluginError(msg)
    elif row['action'] == 'newVersion':
        published = client.deposition(row['deposition_id'])['metadata']
        deposition = client.new_version(row['deposition_id'])
        # Carry the baseline over to the new draft, but only while neither the
        # record nor its new draft has been edited in Zenodo.
        if (
            drafts.comparable(published)
            == drafts.comparable(row['seen_metadata'])
            == drafts.comparable(deposition['metadata'])
        ):
            database.update_submission(
                key,
                seen_metadata=deposition['metadata'],
            )
    else:
        deposition = None
        requested = row['draft_requested_at']
        if requested:
            # An earlier response got lost: look before creating another.
            deposition = client.find_by_keyword(drafts.marker(key))
            if not deposition and _now() - requested < _SEARCH_DELAY:
                msg = (
                    'Zenodo may still be creating the draft. Try again in a '
                    'minute.'
                )
                raise PluginError(msg)
        if not deposition:
            database.update_submission(key, draft_requested_at=_now())
            try:
                deposition = client.create_deposition(row['sent_metadata'])
            except zenodo.ZenodoError as error:
                status = error.remote_status
                if status and 400 <= status < 500:  # ruff: ignore[magic-value-comparison]
                    database.update_submission(key, draft_requested_at=None)
                raise
    values = {
        'deposition_id': str(deposition['id']),
        'draft_url': deposition['links']['html'],
        'bucket_url': deposition['links']['bucket'],
    }
    if row['action'] == 'create':
        values['seen_metadata'] = deposition['metadata']
        values['written_metadata'] = row['sent_metadata']
        values['written_at'] = _now()
    database.update_submission(key, **values)


def _write_metadata(client: zenodo.Zenodo, row: dict) -> None:
    current = client.deposition(row['deposition_id'])['metadata']
    values: dict = {'metadata_write': False}
    if drafts.comparable(current) == drafts.comparable(row['seen_metadata']):
        updated = client.update_deposition(
            row['deposition_id'],
            row['sent_metadata'],
        )
        values['seen_metadata'] = updated['metadata']
        values['written_metadata'] = row['sent_metadata']
        values['written_at'] = _now()
    else:
        values['metadata_skipped'] = True
    database.update_submission(str(row['id']), **values)


class _Busy(Exception):  # ruff: ignore[exception-class-without-error-suffix]
    pass


@contextlib.contextmanager
def _transfer(user: User) -> collections.abc.Generator[None]:
    with _transfers_guard:
        same_instance = sum(key[0] == user.api_url for key in _transferring)
        if (
            user.key in _transferring
            or len(_transferring) >= _MAX_TRANSFERS
            or same_instance >= _MAX_TRANSFERS_PER_INSTANCE
        ):
            raise _Busy
        _transferring.add(user.key)
    try:
        yield
    finally:
        with _transfers_guard:
            _transferring.discard(user.key)


def _keep_lock(key: str, token: str) -> None:
    if not database.renew_lock(key, token, _LOCK_SECONDS):
        msg = 'Another request took over this upload.'
        raise PluginError(msg, 409)


def _check_json(item: dict, content: bytes) -> None:
    if item['role'] != 'madmp':
        return
    try:
        json.loads(content)
    except ValueError:
        raise PluginError(_NOT_JSON) from None


def _check_madmp(user: User, row: dict) -> None:
    """Refuse a maDMP that is not JSON before anything is sent to Zenodo."""
    for item in row['files']:
        if item['role'] == 'madmp' and item['status'] != 'uploaded':
            _check_json(item, user.wizard.download(item['documentUuid']))


def _upload_next(
    client: zenodo.Zenodo,
    user: User,
    row: dict,
    token: str,
) -> None:
    files = row['files']
    item = next((f for f in files if f['status'] != 'uploaded'), None)
    if item:
        content = user.wizard.download(item['documentUuid'])
        _check_json(item, content)
        _keep_lock(str(row['id']), token)
        digest = hashlib.md5(content, usedforsecurity=False).hexdigest()
        remote = drafts.checksums(client.deposition(row['deposition_id']))
        there = remote.get(item['filename'])
        if there != digest:
            if there and there != item['expectedMd5']:
                msg = (
                    f'"{item["filename"]}" was changed in Zenodo and is not '
                    'overwritten.'
                )
                raise PluginError(msg)
            client.upload(row['bucket_url'], item['filename'], content)
        item['status'] = 'uploaded'
        item['md5'] = digest
    _keep_lock(str(row['id']), token)
    values: dict = {'files': files}
    if all(f['status'] == 'uploaded' for f in files):
        values |= {
            'state': 'done',
            'remote_state': 'draft',
            'checked_at': _now(),
        }
    database.update_submission(str(row['id']), **values)


def _own_pending(user: User, submission_id: str) -> dict:
    row = _load(user, submission_id)
    if row['user_uuid'] != user.uuid:
        msg = 'Only the person who started this upload can continue it.'
        raise PluginError(msg, 403)
    return row


def _account_client(
    http: httpx.Client,
    user: User,
    row: dict,
) -> zenodo.Zenodo:
    client, account = connections.client_for(http, user, row['destination'])
    if account['accountId'] != row['zenodo_user_id']:
        msg = (
            'This upload was started with another Zenodo account. Connect '
            'that account to continue.'
        )
        raise PluginError(msg, 409)
    return client


def advance(http: httpx.Client, user: User, submission_id: str) -> dict:
    """Do the next step of an upload."""
    row = _own_pending(user, submission_id)
    key = str(row['id'])
    if row['state'] != 'pending':
        return serialize(row, user)
    token = str(uuid.uuid4())
    if not database.lock_submission(key, token, _LOCK_SECONDS):
        return serialize(row, user) | {'busy': True, 'error': None}
    try:
        # Read again now that nobody else is changing it.
        row = _load(user, key)
        if row['state'] != 'pending':
            return serialize(row, user)
        downloadable = {
            item['uuid'] for item in user.wizard.documents(row['project_uuid'])
        }
        if not all(f['documentUuid'] in downloadable for f in row['files']):
            msg = 'You can no longer download all of these documents.'
            raise PluginError(msg, 403)
        client = _account_client(http, user, row)
        database.update_submission(key, error=None)
        if not row['bucket_url']:
            with _transfer(user):
                _check_madmp(user, row)
            _open_draft(client, row)
        elif row['community'] and not row['community_status']:
            # A failure must not stop the upload: the user can select it.
            try:
                client.select_community(
                    row['deposition_id'],
                    row['community']['id'],
                )
                status = 'selected'
            except zenodo.ZenodoError:
                status = 'failed'
            database.update_submission(key, community_status=status)
        elif row['metadata_write']:
            _write_metadata(client, row)
        else:
            with _transfer(user):
                _upload_next(client, user, row, token)
    except _Busy:
        return serialize(row, user) | {'busy': True, 'error': None}
    except PluginError as error:
        database.update_submission(key, error=error.message)
    finally:
        database.unlock_submission(key, token)
    return serialize(_load(user, key), user)


def _pending_to_discard(user: User, submission_id: str) -> dict:
    row = _own_pending(user, submission_id)
    if row['state'] != 'pending':
        msg = 'Only an unfinished upload can be discarded.'
        raise PluginError(msg)
    return row


def _discard_plan(http: httpx.Client, user: User, row: dict) -> dict:
    """What discarding the attempt does to Zenodo.

    `draft` is `none` (nothing was created), `delete` (the draft holds only
    what the plugin put there), `keep` (it holds more, or is published),
    `unchanged` (the draft belongs to an earlier submission) or `unknown`.
    Only a draft whose every file the plugin recorded uploading is deleted.
    """
    uploaded = {
        item['filename']: item['md5']
        for item in row['files']
        if item['status'] == 'uploaded'
    }
    plan: dict = {
        'draft': 'none',
        'draftUrl': row['draft_url'],
        'files': sorted(uploaded),
        'otherFiles': [],
        'reason': None,
        'depositionId': None,
    }
    if row['action'] != 'create':
        return plan | {'draft': 'unchanged'}
    if not row['draft_requested_at']:
        return plan
    try:
        client = _account_client(http, user, row)
        deposition_id = row['deposition_id']
        if not deposition_id:
            found = client.find_by_keyword(drafts.marker(str(row['id'])))
            deposition_id = str(found['id']) if found else None
        if not deposition_id:
            return plan | {
                'draft': 'unknown',
                'reason': 'The draft was not found in Zenodo.',
            }
        deposition = client.deposition(deposition_id)
    except zenodo.ZenodoError as error:
        if error.gone:
            return plan
        return plan | {'draft': 'unknown', 'reason': error.message}
    except PluginError as error:
        return plan | {'draft': 'unknown', 'reason': error.message}
    remote = drafts.checksums(deposition)
    plan |= {
        'draftUrl': deposition['links']['html'],
        'files': sorted(
            name for name, md5 in remote.items() if uploaded.get(name) == md5
        ),
        'otherFiles': sorted(
            name for name, md5 in remote.items() if uploaded.get(name) != md5
        ),
        'depositionId': deposition_id,
    }
    if deposition['submitted']:
        return plan | {'draft': 'keep', 'reason': 'It was published.'}
    if plan['otherFiles']:
        return plan | {
            'draft': 'keep',
            'reason': 'It holds files the plugin did not upload, or that '
            'were changed in Zenodo.',
        }
    return plan | {'draft': 'delete'}


def _public_plan(plan: dict) -> dict:
    return {k: v for k, v in plan.items() if k != 'depositionId'}


def discard_preview(
    http: httpx.Client,
    user: User,
    submission_id: str,
) -> dict:
    """What discarding would do, for the user to confirm. Changes nothing."""
    row = _pending_to_discard(user, submission_id)
    return _public_plan(_discard_plan(http, user, row))


def discard(http: httpx.Client, user: User, submission_id: str) -> dict:
    """Give up an unfinished attempt, removing the draft made only for it."""
    row = _pending_to_discard(user, submission_id)
    key = str(row['id'])
    token = str(uuid.uuid4())
    if not database.lock_submission(key, token, _LOCK_SECONDS):
        msg = 'The upload is running. Try again in a moment.'
        raise PluginError(msg, 409)
    try:
        # It may have finished between the first look and the lock.
        row = _pending_to_discard(user, key)
        # Looked at again: the draft may have changed since the preview.
        plan = _discard_plan(http, user, row)
        removed: bool | None = None
        if row['action'] == 'create' and row['draft_requested_at']:
            removed = plan['draft'] == 'none'
            if plan['draft'] == 'delete':
                try:
                    _account_client(http, user, row).delete_deposition(
                        plan['depositionId'],
                    )
                    removed = True
                except PluginError as error:
                    plan |= {'draft': 'unknown', 'reason': error.message}
        # Nothing of a new draft is left in Zenodo: keep nothing about it.
        if row['action'] == 'create' and (
            removed or not row['draft_requested_at']
        ):
            database.delete_submission(key)
        else:
            database.update_submission(key, state='discarded')
    finally:
        database.unlock_submission(key, token)
    return _public_plan(plan) | {'draftRemoved': removed}


def check(http: httpx.Client, user: User, submission_id: str) -> dict:
    """What is in Zenodo now, as far as the viewer's own account can see."""
    row = _load(user, submission_id)
    result = serialize(row, user) | {'currentFiles': None}
    if not row['deposition_id']:
        return result | {'remoteState': 'unverified'}
    state, files, account_id = 'unverified', None, None
    try:
        client, account = connections.client_for(
            http,
            user,
            row['destination'],
        )
        account_id = account['accountId']
        deposition = client.deposition(row['deposition_id'])
        state = 'published' if deposition['submitted'] else 'draft'
        files = sorted(drafts.checksums(deposition))
    except zenodo.ZenodoError as error:
        # Only the owner can tell a deleted draft from one hidden from them.
        if error.gone and account_id == row['zenodo_user_id']:
            state = 'deleted'
    except PluginError:
        pass
    if state != 'unverified':
        checked = _now()
        database.update_submission(
            str(row['id']),
            remote_state=state,
            checked_at=checked,
        )
        result['checkedAt'] = checked.isoformat()
    return result | {'remoteState': state, 'currentFiles': files}
