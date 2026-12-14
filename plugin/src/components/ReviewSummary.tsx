import { Alert } from '@ds-wizard/plugin-sdk/ui/Alert'
import { Stack } from '@ds-wizard/plugin-sdk/ui/Layout'
import { Table } from '@ds-wizard/plugin-sdk/ui/Table'
import { Muted, Subtitle } from '@ds-wizard/plugin-sdk/ui/Text'

import { Review } from '../api'
import { destinationNames } from '../data/settings-data'
import Facts from './Facts'
import FileList, { ListedFile } from './FileList'

const fieldNames: Record<string, string> = {
    title: 'Title',
    description: 'Description',
    license: 'Licence',
    access_right: 'File visibility after publication',
}

const visibility = { open: 'Public', restricted: 'Restricted' }

const actions = {
    create: 'A new private draft is created.',
    update: 'The existing private draft is updated.',
    newVersion: 'A new version of the published record is prepared as a private draft.',
}

function noteOf(file: Review['files'][number]): ListedFile['note'] {
    if (file.action === 'replace')
        return { label: 'Replaces the file in the draft', tone: 'warning' }
    if (file.role !== 'madmp') return undefined
    return file.generated
        ? { label: 'Newly generated', tone: 'info' }
        : { label: 'Existing export', tone: 'neutral' }
}

// Zenodo keeps descriptions as HTML.
const shown = (field: string, value: string) =>
    field === 'description'
        ? (new DOMParser().parseFromString(value, 'text/html').body.textContent ?? '')
        : value

// What the files will be after publication, whatever the plugin has been told.
function Visibility({ review }: { review: Review }) {
    const written = review.changes.some((c) => c.field === 'access_right')
    const after = written ? review.metadata.access_right : review.currentVisibility
    const names: Record<string, string> = visibility
    const wanted = review.configuredVisibility
    return (
        <Alert tone={after === wanted ? 'info' : 'warning'}>
            After this update, file visibility on publication is{' '}
            {(after && (names[after] ?? after)) || 'unknown'}.
            {after !== wanted &&
                ` The settings ask for ${visibility[wanted]}: check it in Zenodo before publishing.`}
        </Alert>
    )
}

// Everything the user approves before anything is sent.
export default function ReviewSummary({ review }: { review: Review }) {
    return (
        <Stack>
            <Alert icon="fa-cloud-arrow-up">{actions[review.action]}</Alert>

            <Subtitle>Files</Subtitle>
            <FileList
                files={review.files.map((file) => ({
                    filename: file.filename,
                    role: file.role,
                    note: noteOf(file),
                }))}
            />
            {review.keptFiles.length > 0 && (
                <Muted>Kept as they are in Zenodo: {review.keptFiles.join(', ')}</Muted>
            )}

            <Subtitle>Record</Subtitle>
            <Facts
                items={[
                    { term: 'Destination', description: destinationNames[review.destination] },
                    { term: 'Account', description: review.account },
                    ...(review.action === 'create'
                        ? [
                              { term: 'Title', description: review.metadata.title },
                              {
                                  term: 'Creator',
                                  description: review.metadata.creators
                                      .map((c) =>
                                          c.affiliation ? `${c.name} (${c.affiliation})` : c.name,
                                      )
                                      .join(', '),
                              },
                              {
                                  term: 'Description',
                                  description: review.description ?? 'None',
                              },
                              { term: 'Licence', description: review.licenceTitle },
                              ...(review.community
                                  ? [
                                        {
                                            term: 'Community',
                                            description: `${review.community.title} (${review.community.slug})`,
                                        },
                                    ]
                                  : []),
                              { term: 'Status', description: 'Private draft' },
                              {
                                  term: 'File visibility after publication',
                                  description: visibility[review.metadata.access_right],
                              },
                          ]
                        : []),
                ]}
            />

            {review.action !== 'create' && (
                <>
                    <Subtitle>Metadata changes</Subtitle>
                    {review.changes.length > 0 ? (
                        <Table
                            caption="Metadata changes"
                            rows={review.changes}
                            rowKey={(change) => change.field}
                            columns={[
                                {
                                    key: 'field',
                                    label: 'Field',
                                    render: (c) => fieldNames[c.field] ?? c.field,
                                },
                                {
                                    key: 'current',
                                    label: 'Current',
                                    render: (c) =>
                                        c.current ? shown(c.field, c.current) : '(empty)',
                                },
                                {
                                    key: 'proposed',
                                    label: 'New',
                                    render: (c) => shown(c.field, c.proposed),
                                },
                            ]}
                        />
                    ) : (
                        !review.metadataNote && <Muted>No metadata changes.</Muted>
                    )}
                    {review.metadataNote && <Alert tone="info">{review.metadataNote}</Alert>}
                    <Visibility review={review} />
                </>
            )}
            <Muted>
                The metadata of a published record is public even when its files are restricted.
                Nothing is published until you do it in Zenodo.
            </Muted>
        </Stack>
    )
}
