"""Which files a submission consists of. Pure functions."""

import dataclasses
import mimetypes
import pathlib
import re
import urllib.parse

from zenodo_plugin_service.plugin_settings import PluginSettings

DONE = 'DoneDocumentState'
RUNNING = ('QueuedDocumentState', 'InProgressDocumentState')


@dataclasses.dataclass(frozen=True)
class Plan:
    """The mode for a selected document.

    `mode` is `documentOnly`, `withMadmp`, `madmpOnly` or `None` when nothing
    applies. `document_only_allowed` says whether the document may be sent
    alone when the maDMP cannot be had.
    """

    mode: str | None
    document_only_allowed: bool = False
    reason: str | None = None


def is_format(document: dict, template_uuid: str, format_uuid: str) -> bool:
    return (
        document['documentTemplate']['uuid'] == template_uuid
        and document['format']['uuid'] == format_uuid
    )


def plan(  # ruff: ignore[too-many-return-statements]
    settings: PluginSettings,
    document: dict,
    package_uuid: str,
) -> Plan:
    template = document['documentTemplate']['uuid']
    format_uuid = document['format']['uuid']
    if not settings.is_eligible(template, format_uuid):
        return Plan(
            None,
            reason='Documents of this template and format cannot be submitted. '
            'An administrator chooses which can, in the plugin settings.',
        )
    madmp = settings.madmp_for(package_uuid)
    modes = settings.modes
    if madmp and is_format(document, madmp.templateUuid, madmp.formatUuid):
        if modes.madmpOnly:
            return Plan('madmpOnly')
        if modes.documentOnly:
            return Plan('documentOnly', document_only_allowed=True)
    else:
        if madmp and modes.withMadmp:
            return Plan('withMadmp', document_only_allowed=modes.documentOnly)
        if modes.documentOnly:
            return Plan('documentOnly', document_only_allowed=True)
        if modes.withMadmp:
            return Plan(
                None,
                reason='An administrator has to configure the maDMP template '
                'for this knowledge model first.',
            )
    return Plan(None, reason='No submission mode applies to this document.')


def find_companion(
    documents: list[dict],
    selected: dict,
    template_uuid: str,
    format_uuid: str,
) -> dict | None:
    """The newest usable export of the same questionnaire revision."""
    matching = [
        item
        for item in documents
        if item['uuid'] != selected['uuid']
        and is_format(item, template_uuid, format_uuid)
        and item.get('projectEventUuid') == selected.get('projectEventUuid')
        and item['state'] in {DONE, *RUNNING}
    ]
    matching.sort(
        key=lambda item: (item['state'] == DONE, item['createdAt']),
        reverse=True,
    )
    return matching[0] if matching else None


def safe_name(value: str) -> str:
    cleaned = re.sub(r'[^\w.\- ]+', '', value).strip(' .')
    return re.sub(r'\s+', '-', cleaned)[:120] or 'document'


def extension(document: dict, url: str | None = None) -> str:
    """The extension the Wizard gives the document's file, or '' if unknown.

    Nothing in the Wizard says what a format produces: this is read from the
    download link, or guessed from the format's name.
    """
    found = ''
    if url:
        path = urllib.parse.unquote(urllib.parse.urlsplit(url).path)
        found = pathlib.PurePosixPath(path).suffix
    if not found:
        format_name = document['format']['name'].lower()
        word = format_name.split()[0] if format_name else ''
        found = f'.{word}' if mimetypes.guess_type(f'x.{word}')[0] else ''
    return found.lower()


def filename(document: dict, url: str | None = None) -> str:
    """The document's name, with the extension the Wizard gives its files."""
    suffix = extension(document, url)
    name = safe_name(document['name'])
    return name if name.lower().endswith(suffix) else name + suffix


def may_be_json(document: dict, url: str | None = None) -> bool:
    """False only when the file is known to be something else."""
    return extension(document, url) in {'', '.json'}


def madmp_filename(project_name: str) -> str:
    return f'{safe_name(project_name)}-maDMP.json'
