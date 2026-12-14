"""Metadata of a draft, and what may be changed in an existing one.

The rule: the plugin only overwrites what it can tell it wrote itself. Pure
functions.
"""

import html

# Zenodo fills these in or changes them by itself.
_VOLATILE = ('doi', 'prereserve_doi', 'publication_date')
# What an update may change. The attribution is left to Zenodo.
UPDATABLE = ('title', 'description', 'license', 'access_right')


def marker(submission_id: str) -> str:
    """A keyword by which a draft whose creation got lost is found again."""
    return f'wizard-submission:{submission_id}'


def proposed_metadata(  # ruff: ignore[too-many-parameters, too-many-positional-parameters]
    project_name: str,
    description: str | None,
    first_name: str,
    last_name: str,
    affiliation: str | None,
    licence: str,
    visibility: str,
) -> dict:
    creator = {
        'name': f'{last_name}, {first_name}' if first_name else last_name,
    }
    if affiliation:
        creator['affiliation'] = affiliation
    metadata = {
        'title': project_name,
        'upload_type': 'publication',
        'publication_type': 'datamanagementplan',
        'creators': [creator],
        'license': licence,
        'access_right': visibility,
    }
    if description:
        metadata['description'] = f'<p>{html.escape(description)}</p>'
    return metadata


def comparable(metadata: dict | None) -> dict:
    return {
        key: value
        for key, value in (metadata or {}).items()
        if key not in _VOLATILE
    }


def metadata_changes(
    sent: dict,
    seen: dict,
    current: dict,
    proposed: dict,
) -> tuple[list[dict], str | None]:
    """Fields to change, and why nothing is changed when nothing can be.

    `sent` is what the plugin last wrote, `seen` what Zenodo showed after that
    write and `current` what it shows now.
    """
    changes = [
        {
            'field': field,
            'current': current.get(field),
            'proposed': proposed[field],
        }
        for field in UPDATABLE
        if field in proposed and proposed[field] != sent.get(field)
    ]
    if changes and comparable(current) != comparable(seen):
        return [], (
            'The metadata was edited in Zenodo, so the plugin leaves all of it '
            'as it is.'
        )
    return changes, None


def checksums(deposition: dict) -> dict[str, str]:
    return {
        item['filename']: item['checksum']
        for item in deposition.get('files') or []
    }
