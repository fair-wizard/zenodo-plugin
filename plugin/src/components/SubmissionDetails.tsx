import { Alert } from '@ds-wizard/plugin-sdk/ui/Alert'
import { Button, LinkButton } from '@ds-wizard/plugin-sdk/ui/Button'
import { CopyTextButton } from '@ds-wizard/plugin-sdk/ui/Copy'
import { Inline, Stack } from '@ds-wizard/plugin-sdk/ui/Layout'
import { Subtitle } from '@ds-wizard/plugin-sdk/ui/Text'
import { useState } from 'react'

import { api, errorMessage, Submission } from '../api'
import { destinationNames } from '../data/settings-data'
import Facts from './Facts'
import FileList from './FileList'
import { StatusBadge, when } from './status'

type Props = {
    submission: Submission
    /** Under a list row, which already says who, when, where and the status. */
    inList?: boolean
}

export default function SubmissionDetails({ submission, inList }: Props) {
    const [checked, setChecked] = useState<Submission | null>(null)
    const [checking, setChecking] = useState(false)
    const [error, setError] = useState<string | null>(null)
    const shown = checked ?? submission

    const check = () => {
        setChecking(true)
        setError(null)
        api.check(submission.id)
            .then(setChecked)
            .catch((e) => setError(errorMessage(e)))
            .finally(() => setChecking(false))
    }

    return (
        <Stack>
            {error && <Alert tone="danger">{error}</Alert>}
            {(!inList || checked) && (
                <Inline>
                    <StatusBadge submission={shown} />
                </Inline>
            )}
            <Facts
                items={[
                    ...(inList
                        ? []
                        : [
                              { term: 'Submitted by', description: shown.userName },
                              { term: 'Submitted', description: when(shown.createdAt) },
                              {
                                  term: 'Destination',
                                  description: destinationNames[shown.destination],
                              },
                          ]),
                    ...(shown.account
                        ? [{ term: 'Zenodo account', description: shown.account }]
                        : []),
                    ...(shown.checkedAt
                        ? [{ term: 'Last checked', description: when(shown.checkedAt) }]
                        : []),
                    ...(shown.community && shown.communityStatus === 'selected'
                        ? [{ term: 'Community', description: shown.community.title }]
                        : []),
                ]}
            />

            <Subtitle>Files uploaded by the plugin</Subtitle>
            <FileList
                files={shown.files.map((file) => ({
                    filename: file.filename,
                    role: file.role,
                    note:
                        file.status === 'pending'
                            ? { label: 'Not confirmed in Zenodo', tone: 'warning' }
                            : { label: 'Uploaded', tone: 'success' },
                }))}
            />
            {checked?.currentFiles && (
                <>
                    <Subtitle>Files currently in Zenodo</Subtitle>
                    <FileList files={checked.currentFiles.map((filename) => ({ filename }))} />
                </>
            )}

            {checked?.remoteState === 'unverified' && (
                <Alert tone="warning">
                    Your Zenodo account cannot verify the current draft. The upload history above
                    stays as recorded.
                </Alert>
            )}
            {shown.community && shown.communityStatus === 'failed' && (
                <Alert tone="warning">
                    The community could not be selected. Select “{shown.community.title}” (
                    {shown.community.slug}) in Zenodo.
                </Alert>
            )}
            {shown.metadataSkipped && (
                <Alert tone="warning">
                    The metadata was edited in Zenodo, so it was not changed.
                </Alert>
            )}

            <Inline>
                {shown.draftUrl && (
                    <>
                        <LinkButton href={shown.draftUrl} external>
                            Open in Zenodo
                        </LinkButton>
                        <CopyTextButton value={shown.draftUrl} label="Copy draft link" />
                    </>
                )}
                <Button variant="ghost" icon="fa-rotate" loading={checking} onClick={check}>
                    Check in Zenodo
                </Button>
            </Inline>
        </Stack>
    )
}
