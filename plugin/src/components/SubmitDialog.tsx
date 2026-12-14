import { DocumentActionComponentProps } from '@ds-wizard/plugin-sdk/elements'
import { Alert } from '@ds-wizard/plugin-sdk/ui/Alert'
import { AsyncBlock } from '@ds-wizard/plugin-sdk/ui/AsyncBlock'
import { Button, LinkButton } from '@ds-wizard/plugin-sdk/ui/Button'
import { Card } from '@ds-wizard/plugin-sdk/ui/Card'
import { DialogBody, DialogFooter, DialogHeader } from '@ds-wizard/plugin-sdk/ui/Dialog'
import { SelectField } from '@ds-wizard/plugin-sdk/ui/Field'
import { Inline, Stack } from '@ds-wizard/plugin-sdk/ui/Layout'
import { Body, Muted, Subtitle } from '@ds-wizard/plugin-sdk/ui/Text'
import { ReactNode, useCallback, useEffect, useRef, useState } from 'react'

import { api, errorMessage, Preparation, ReviewRequest, Submission } from '../api'
import { SettingsData } from '../data/settings-data'
import { runUpload } from '../upload'
import ConnectionPanel from './ConnectionPanel'
import ReviewSummary from './ReviewSummary'
import { when } from './status'
import SubmissionDetails from './SubmissionDetails'

type Options = Pick<ReviewRequest, 'documentOnly' | 'separate' | 'targetId' | 'generatedUuid'>

type View =
    | { name: 'loading' }
    | { name: 'history'; submissions: Submission[] }
    | { name: 'preparation'; preparation: Preparation; changed?: boolean }
    | { name: 'upload'; submission: Submission }

export default function SubmitDialog({
    document,
    onActionClose,
}: DocumentActionComponentProps<SettingsData, null>) {
    const [view, setView] = useState<View>({ name: 'loading' })
    const [error, setError] = useState<string | null>(null)
    const [busy, setBusy] = useState(false)
    const options = useRef<Options>({})
    const alive = useRef(true)
    const timer = useRef<number>(undefined)
    const projectUuid = document?.project.uuid
    const documentUuid = document?.uuid

    const body = useCallback(
        (): ReviewRequest => ({
            projectUuid: projectUuid!,
            documentUuid: documentUuid!,
            ...options.current,
        }),
        [projectUuid, documentUuid],
    )

    const prepare = useCallback(
        (changes: Options = {}) => {
            options.current = { ...options.current, ...changes }
            window.clearTimeout(timer.current)
            setError(null)
            setView({ name: 'loading' })
            const attempt = () => {
                api.review(body())
                    .then((preparation) => {
                        if (!alive.current) return
                        setView({ name: 'preparation', preparation })
                        if (preparation.status === 'generating') {
                            options.current.generatedUuid = preparation.generatedUuid
                            timer.current = window.setTimeout(attempt, 3000)
                        }
                    })
                    .catch((e) => setError(errorMessage(e)))
            }
            attempt()
        },
        [body],
    )

    // The history first; preparing, which may generate a maDMP, only when
    // there is none or the user asks for it.
    useEffect(() => {
        alive.current = true
        if (projectUuid && documentUuid) {
            api.documentSubmissions(projectUuid, documentUuid)
                .then((submissions) => {
                    if (!alive.current) return
                    if (submissions.length > 0) setView({ name: 'history', submissions })
                    else prepare()
                })
                .catch((e) => setError(errorMessage(e)))
        }
        return () => {
            alive.current = false
            window.clearTimeout(timer.current)
        }
    }, [projectUuid, documentUuid, prepare])

    const upload = (submission: Submission) => {
        setView({ name: 'upload', submission })
        runUpload(submission, (next) => setView({ name: 'upload', submission: next }))
    }

    const confirm = (fingerprint: string) => {
        setBusy(true)
        setError(null)
        api.submit({ ...body(), fingerprint })
            .then((result) => {
                if (result.submission) upload(result.submission)
                else if (result.review) {
                    setView({ name: 'preparation', preparation: result.review, changed: true })
                }
            })
            .catch((e) => setError(errorMessage(e)))
            .finally(() => setBusy(false))
    }

    const discard = (submission: Submission) => {
        setBusy(true)
        setError(null)
        api.discard(submission.id)
            .then((result) => {
                if (result.draftRemoved === false) {
                    setError(
                        'The upload was discarded, but its draft could not be removed. Check your uploads in Zenodo.',
                    )
                    setView({ name: 'history', submissions: [] })
                } else prepare({ targetId: undefined })
            })
            .catch((e) => setError(errorMessage(e)))
            .finally(() => setBusy(false))
    }

    let content: ReactNode = document ? (
        <AsyncBlock loading={!error} />
    ) : (
        <Alert tone="danger">The document could not be read.</Alert>
    )
    let action: ReactNode = null
    let closeLabel = 'Close'

    if (view.name === 'history') {
        content = (
            <Stack loose>
                {view.submissions.map((submission) => (
                    <Card key={submission.id}>
                        <SubmissionDetails submission={submission} />
                        <Inline>
                            {submission.state === 'done' && (
                                <Button onClick={() => prepare({ targetId: submission.id })}>
                                    {submission.remoteState === 'published'
                                        ? 'Create new version'
                                        : 'Update draft'}
                                </Button>
                            )}
                            {submission.state === 'pending' && submission.mine && (
                                <>
                                    <Button variant="primary" onClick={() => upload(submission)}>
                                        Resume upload
                                    </Button>
                                    <Button loading={busy} onClick={() => discard(submission)}>
                                        Discard
                                    </Button>
                                </>
                            )}
                        </Inline>
                    </Card>
                ))}
            </Stack>
        )
        action = (
            <Button onClick={() => prepare({ separate: true, targetId: undefined })}>
                Create separate submission
            </Button>
        )
    } else if (view.name === 'preparation') {
        const preparation = view.preparation
        switch (preparation.status) {
            case 'connect':
                content = (
                    <ConnectionPanel
                        destination={preparation.destination}
                        onChange={() => prepare()}
                    />
                )
                closeLabel = 'Cancel'
                break
            case 'generating':
                content = (
                    <Stack>
                        <AsyncBlock loading loadingLabel="Preparing the maDMP…" />
                        <Muted>
                            The maDMP is added to the project’s Documents and stays there even if
                            you cancel the upload.
                        </Muted>
                    </Stack>
                )
                closeLabel = 'Cancel'
                break
            case 'blocked':
                content = <Alert tone="warning">{preparation.reason}</Alert>
                action = (
                    <>
                        {preparation.targetUrl && (
                            <LinkButton href={preparation.targetUrl} external>
                                Open in Zenodo
                            </LinkButton>
                        )}
                        {preparation.canStartFresh && (
                            <Button
                                onClick={() => prepare({ separate: true, targetId: undefined })}
                            >
                                Start a new submission
                            </Button>
                        )}
                        {preparation.canSendDocumentOnly && (
                            <Button onClick={() => prepare({ documentOnly: true })}>
                                Send document only
                            </Button>
                        )}
                    </>
                )
                break
            case 'unfinished':
                content = (
                    <Stack>
                        <Alert tone="info">
                            An earlier upload of this document is not finished.
                        </Alert>
                        <SubmissionDetails submission={preparation.submission} />
                        {preparation.submission.files.some((f) => f.replaces) && (
                            <Muted>
                                Resuming replaces:{' '}
                                {preparation.submission.files
                                    .filter((f) => f.replaces && f.status === 'pending')
                                    .map((f) => f.filename)
                                    .join(', ')}
                            </Muted>
                        )}
                    </Stack>
                )
                action = (
                    <>
                        <Button loading={busy} onClick={() => discard(preparation.submission)}>
                            Discard
                        </Button>
                        <Button variant="primary" onClick={() => upload(preparation.submission)}>
                            Resume upload
                        </Button>
                    </>
                )
                break
            case 'ready':
                content = (
                    <Stack>
                        {view.changed && (
                            <Alert tone="warning">
                                Something changed. Review the summary again before uploading.
                            </Alert>
                        )}
                        {preparation.earlier.length > 0 && (
                            <SelectField
                                label="Replaces an earlier submission?"
                                value=""
                                onChange={(targetId) => targetId && prepare({ targetId })}
                                options={[
                                    { value: '', label: 'No, create a new draft' },
                                    ...preparation.earlier.map((s) => ({
                                        value: s.id,
                                        label: `${s.files.map((f) => f.filename).join(', ')} (${when(s.createdAt)})`,
                                    })),
                                ]}
                            />
                        )}
                        <ReviewSummary review={preparation} />
                    </Stack>
                )
                closeLabel = 'Cancel'
                action = (
                    <>
                        {preparation.canSendDocumentOnly && !options.current.documentOnly && (
                            <Button variant="ghost" onClick={() => prepare({ documentOnly: true })}>
                                Send document only
                            </Button>
                        )}
                        <Button
                            variant="primary"
                            loading={busy}
                            onClick={() => confirm(preparation.fingerprint)}
                        >
                            Upload to Zenodo
                        </Button>
                    </>
                )
                break
        }
    } else if (view.name === 'upload') {
        const submission = view.submission
        const done = submission.state === 'done'
        content = (
            <Stack>
                {done && <Alert tone="success">Uploaded to a private draft.</Alert>}
                {submission.error && <Alert tone="danger">{submission.error}</Alert>}
                {!done && !submission.error && (
                    <>
                        <AsyncBlock loading loadingLabel="Uploading…" />
                        <Muted>You can close this dialog. The upload continues.</Muted>
                    </>
                )}
                <SubmissionDetails submission={submission} />
                {done && <Body>Choose “Submit for review” or “Publish” in Zenodo when ready.</Body>}
            </Stack>
        )
        if (submission.error && submission.mine) {
            action = (
                <>
                    <Button loading={busy} onClick={() => discard(submission)}>
                        Discard
                    </Button>
                    <Button
                        variant="primary"
                        onClick={() => upload({ ...submission, error: null })}
                    >
                        Try again
                    </Button>
                </>
            )
        }
    }

    return (
        <>
            <DialogHeader title="Submit to Zenodo" />
            <DialogBody>
                <Stack>
                    {error && <Alert tone="danger">{error}</Alert>}
                    {document && <Subtitle level={3}>{document.name}</Subtitle>}
                    {content}
                </Stack>
            </DialogBody>
            <DialogFooter>
                <Button variant={action ? 'ghost' : 'primary'} onClick={onActionClose}>
                    {closeLabel}
                </Button>
                {action}
            </DialogFooter>
        </>
    )
}
