import { ProjectTabComponentProps } from '@ds-wizard/plugin-sdk/elements'
import { AsyncBlock } from '@ds-wizard/plugin-sdk/ui/AsyncBlock'
import { Button, IconButton } from '@ds-wizard/plugin-sdk/ui/Button'
import { EmptyState } from '@ds-wizard/plugin-sdk/ui/EmptyState'
import { ItemIcon } from '@ds-wizard/plugin-sdk/ui/ItemIcon'
import { Stack } from '@ds-wizard/plugin-sdk/ui/Layout'
import { ActionLink } from '@ds-wizard/plugin-sdk/ui/Link'
import { List, ListItem } from '@ds-wizard/plugin-sdk/ui/ListItem'
import { Title } from '@ds-wizard/plugin-sdk/ui/Text'
import { useEffect, useState } from 'react'

import { api, errorMessage, Submission } from '../api'
import { destinationNames, SettingsData } from '../data/settings-data'
import { ago, StatusBadge, when } from './status'
import SubmissionDetails from './SubmissionDetails'

const namesOf = (s: Submission) => s.files.map((f) => f.filename).join(', ')

// Laid out as the project's Documents page: a measured column with the title,
// a search and sort toolbar and the list.
export default function SubmissionsTab({ project }: ProjectTabComponentProps<SettingsData, null>) {
    const [submissions, setSubmissions] = useState<Submission[] | null>(null)
    const [selected, setSelected] = useState<string | null>(null)
    const [query, setQuery] = useState('')
    const [newestFirst, setNewestFirst] = useState(true)
    const [error, setError] = useState<string>()
    const projectUuid = project?.uuid

    useEffect(() => {
        if (!projectUuid) return
        api.projectSubmissions(projectUuid)
            .then(setSubmissions)
            .catch((e) => setError(errorMessage(e)))
    }, [projectUuid])

    const needle = query.trim().toLowerCase()
    const shown = (submissions ?? [])
        .filter((s) => `${namesOf(s)} ${s.userName}`.toLowerCase().includes(needle))
        .sort((a, b) => (newestFirst ? -1 : 1) * a.createdAt.localeCompare(b.createdAt))

    const toggle = (id: string) => setSelected(selected === id ? null : id)

    // A Stack at the root gets the page's padding from the wizard; the class is
    // the column the project's own tabs, Documents too, sit in.
    return (
        <Stack>
            <div className="ui-detail__inner">
                <Stack loose>
                    <header className="ui-page__header">
                        <div className="ui-page__heading">
                            <Title>Submissions</Title>
                        </div>
                    </header>
                    <AsyncBlock loading={!submissions && !error} error={error}>
                        {submissions?.length === 0 ? (
                            <EmptyState
                                title="No submissions"
                                description="Choose “Submit to Zenodo” on a document in the Documents tab."
                            />
                        ) : (
                            <div className="ui-page-list__listing">
                                <div className="ui-toolbar">
                                    <div className="ui-toolbar__row">
                                        <div className="ui-toolbar__search">
                                            <input
                                                type="search"
                                                className="ui-input"
                                                aria-label="Search submissions..."
                                                placeholder="Search submissions..."
                                                value={query}
                                                onChange={(event) => setQuery(event.target.value)}
                                            />
                                        </div>
                                        <div className="ui-toolbar__controls">
                                            <Button
                                                icon={
                                                    newestFirst
                                                        ? 'fa-arrow-down-wide-short'
                                                        : 'fa-arrow-up-short-wide'
                                                }
                                                onClick={() => setNewestFirst(!newestFirst)}
                                            >
                                                {newestFirst ? 'Newest first' : 'Oldest first'}
                                            </Button>
                                        </div>
                                    </div>
                                </div>
                                <div className="ui-page-list__content">
                                    {shown.length === 0 ? (
                                        <EmptyState
                                            title="No results"
                                            description="No submission matches your search."
                                        />
                                    ) : (
                                        <List>
                                            {shown.map((submission) => (
                                                <ListItem
                                                    key={submission.id}
                                                    icon={<ItemIcon name={namesOf(submission)} />}
                                                    title={
                                                        <>
                                                            <ActionLink
                                                                onClick={() =>
                                                                    toggle(submission.id)
                                                                }
                                                            >
                                                                {submission.files[0]?.filename}
                                                            </ActionLink>{' '}
                                                            <StatusBadge submission={submission} />
                                                        </>
                                                    }
                                                    fragments={[
                                                        destinationNames[submission.destination],
                                                        submission.userName,
                                                        submission.files.length === 1
                                                            ? '1 file'
                                                            : `${submission.files.length} files`,
                                                    ]}
                                                    timestamp={{
                                                        dateTime: submission.createdAt,
                                                        label: `Submitted ${ago(submission.createdAt)}`,
                                                        title: when(submission.createdAt),
                                                    }}
                                                    actions={
                                                        <IconButton
                                                            icon={
                                                                selected === submission.id
                                                                    ? 'fa-chevron-up'
                                                                    : 'fa-chevron-down'
                                                            }
                                                            label={`Details of ${namesOf(submission)}`}
                                                            pressed={selected === submission.id}
                                                            quiet
                                                            onClick={() => toggle(submission.id)}
                                                        />
                                                    }
                                                    detail={
                                                        selected === submission.id ? (
                                                            <SubmissionDetails
                                                                submission={submission}
                                                                inList
                                                            />
                                                        ) : undefined
                                                    }
                                                />
                                            ))}
                                        </List>
                                    )}
                                </div>
                            </div>
                        )}
                    </AsyncBlock>
                </Stack>
            </div>
        </Stack>
    )
}
