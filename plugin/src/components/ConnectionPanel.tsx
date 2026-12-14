import { Alert } from '@ds-wizard/plugin-sdk/ui/Alert'
import { Badge } from '@ds-wizard/plugin-sdk/ui/Badge'
import { Button } from '@ds-wizard/plugin-sdk/ui/Button'
import { Card } from '@ds-wizard/plugin-sdk/ui/Card'
import { Inline, Stack } from '@ds-wizard/plugin-sdk/ui/Layout'
import { Muted } from '@ds-wizard/plugin-sdk/ui/Text'
import { useEffect, useRef, useState } from 'react'

import { api, Connection, errorMessage } from '../api'
import { Destination, destinationNames } from '../data/settings-data'
import Facts from './Facts'

type Props = {
    destination: Destination
    connection?: Connection
    onChange: (connection: Connection) => void
}

// The account for one destination, with the sign-in in a popup window.
export default function ConnectionPanel({ destination, connection, onChange }: Props) {
    const [busy, setBusy] = useState(false)
    const [error, setError] = useState<string | null>(null)
    const cleanup = useRef<() => void>(() => {})

    useEffect(() => () => cleanup.current(), [])

    const finish = (message: string | null) => {
        cleanup.current()
        setBusy(false)
        setError(message)
    }

    const connect = () => {
        cleanup.current()
        setError(null)
        // Opened right on the click, or the browser blocks it.
        const popup = window.open('', '_blank', 'width=600,height=700')
        if (!popup) {
            setError('The sign-in window was blocked. Allow pop-ups and try again.')
            return
        }
        setBusy(true)
        api.startConnection(destination)
            .then(({ authorizeUrl, state, callbackOrigin }) => {
                let received = false
                const onMessage = (event: MessageEvent) => {
                    const data = event.data
                    if (event.origin !== callbackOrigin || data?.type !== 'zenodo-oauth') return
                    if (data.state !== state) return
                    received = true
                    if (!data.code) {
                        finish('Access was not granted. Connect again to continue.')
                        return
                    }
                    api.completeConnection(state, data.code)
                        .then((result) => {
                            finish(null)
                            onChange(result)
                        })
                        .catch((e) => finish(errorMessage(e)))
                }
                window.addEventListener('message', onMessage)
                let closedTicks = 0
                const timer = window.setInterval(() => {
                    // A moment's grace: the window closes right after it reports.
                    if (popup.closed && !received && ++closedTicks > 2) {
                        finish('The sign-in was interrupted. Connect again to continue.')
                    }
                }, 500)
                cleanup.current = () => {
                    window.removeEventListener('message', onMessage)
                    window.clearInterval(timer)
                }
                popup.location.href = authorizeUrl
            })
            .catch((e) => {
                popup.close()
                finish(errorMessage(e))
            })
    }

    const disconnect = () => {
        setError(null)
        api.disconnect(destination)
            .then(onChange)
            .catch((e) => setError(errorMessage(e)))
    }

    const connected = connection?.status === 'connected'

    const status = connected
        ? ({ label: 'Connected', tone: 'success' } as const)
        : connection?.status === 'expired'
          ? ({ label: 'Authorization expired', tone: 'warning' } as const)
          : ({ label: 'Not connected', tone: 'neutral' } as const)

    return (
        <Card title={destinationNames[destination]} headingLevel={3}>
            <Stack>
                {error && <Alert tone="danger">{error}</Alert>}
                <Inline>
                    <Badge tone={status.tone}>{status.label}</Badge>
                </Inline>
                {connected && (
                    <Facts
                        items={[
                            { term: 'Account', description: connection.account ?? '' },
                            ...(connection.expiresAt
                                ? [
                                      {
                                          term: 'Valid until',
                                          description: `${new Date(connection.expiresAt).toLocaleString()} (renewed when possible)`,
                                      },
                                  ]
                                : []),
                        ]}
                    />
                )}
                <Inline>
                    <Button
                        variant={connected ? 'secondary' : 'primary'}
                        icon="fa-link"
                        loading={busy}
                        onClick={connect}
                    >
                        {connected ? 'Switch account' : 'Connect account'}
                    </Button>
                    {connection && connection.status !== 'none' && (
                        <Button variant="ghost" onClick={disconnect}>
                            Disconnect
                        </Button>
                    )}
                </Inline>
                {connected && (
                    <Muted>
                        Disconnecting removes the access stored here. To revoke it in Zenodo too,
                        remove the application in your Zenodo account.
                    </Muted>
                )}
            </Stack>
        </Card>
    )
}
