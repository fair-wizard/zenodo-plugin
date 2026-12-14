import { UserSettingsComponentProps } from '@ds-wizard/plugin-sdk/elements'
import { AsyncBlock } from '@ds-wizard/plugin-sdk/ui/AsyncBlock'
import { Stack } from '@ds-wizard/plugin-sdk/ui/Layout'
import { useEffect, useState } from 'react'

import { api, Connection, errorMessage } from '../api'
import { SettingsData } from '../data/settings-data'
import ConnectionPanel from './ConnectionPanel'

export default function UserSettings(_props: UserSettingsComponentProps<SettingsData, null>) {
    const [connections, setConnections] = useState<Connection[] | null>(null)
    const [error, setError] = useState<string>()

    useEffect(() => {
        api.connections()
            .then(setConnections)
            .catch((e) => setError(errorMessage(e)))
    }, [])

    return (
        <AsyncBlock loading={!connections && !error} error={error}>
            <Stack loose>
                {connections?.map((connection) => (
                    <ConnectionPanel
                        key={connection.destination}
                        destination={connection.destination}
                        connection={connection}
                        onChange={(changed) =>
                            setConnections((previous) =>
                                (previous ?? []).map((c) =>
                                    c.destination === changed.destination ? changed : c,
                                ),
                            )
                        }
                    />
                ))}
            </Stack>
        </AsyncBlock>
    )
}
