import { Alert } from '@ds-wizard/plugin-sdk/ui/Alert'
import { LinkButton } from '@ds-wizard/plugin-sdk/ui/Button'
import { Inline, Stack } from '@ds-wizard/plugin-sdk/ui/Layout'
import { Body } from '@ds-wizard/plugin-sdk/ui/Text'

import { DiscardPlan } from '../api'
import FileList from './FileList'

// What discarding an unfinished upload does to Zenodo, for the user to confirm.
export default function DiscardSummary({ plan }: { plan: DiscardPlan }) {
    const files = (
        <FileList
            files={[
                ...plan.files.map((filename) => ({
                    filename,
                    note: { label: 'Uploaded by the plugin', tone: 'neutral' as const },
                })),
                ...plan.otherFiles.map((filename) => ({
                    filename,
                    note: { label: 'Not uploaded by the plugin', tone: 'warning' as const },
                })),
            ]}
        />
    )
    const hasFiles = plan.files.length + plan.otherFiles.length > 0

    let summary
    switch (plan.draft) {
        case 'none':
            summary = <Body>Nothing was sent to Zenodo yet.</Body>
            break
        case 'delete':
            summary = (
                <Alert tone="warning">
                    {hasFiles
                        ? 'Discarding deletes the draft in Zenodo, with these files:'
                        : 'Discarding deletes the draft in Zenodo. It has no files yet.'}
                </Alert>
            )
            break
        case 'keep':
            summary = (
                <Alert tone="info">
                    The draft in Zenodo is kept. {plan.reason} Only this upload is discarded. Delete
                    the draft in Zenodo yourself if you no longer need it.
                </Alert>
            )
            break
        case 'unchanged':
            summary = (
                <Alert tone="info">
                    The draft belongs to an earlier submission and is not changed.
                    {hasFiles && ' Files this upload already sent stay in it:'}
                </Alert>
            )
            break
        case 'unknown':
            summary = (
                <Alert tone="warning">
                    The draft in Zenodo cannot be checked, so it is kept. {plan.reason}
                </Alert>
            )
            break
    }

    return (
        <Stack>
            {summary}
            {plan.draft !== 'none' && hasFiles && files}
            {plan.draft !== 'none' && plan.draftUrl && (
                <Inline>
                    <LinkButton href={plan.draftUrl} external>
                        Open in Zenodo
                    </LinkButton>
                </Inline>
            )}
        </Stack>
    )
}
