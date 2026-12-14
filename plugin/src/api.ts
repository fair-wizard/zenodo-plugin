// The plugin's own service, called as the signed-in wizard user.
import { getApiUrlAndToken } from '@ds-wizard/plugin-sdk/requests'

import { Destination } from './data/settings-data'

export type Connection = {
    destination: Destination
    status: 'connected' | 'expired' | 'none'
    account: string | null
    expiresAt: string | null
}

export type FileEntry = {
    filename: string
    role: 'document' | 'madmp'
    status: 'pending' | 'uploaded'
    replaces: boolean
}

export type Submission = {
    id: string
    documentUuid: string
    userName: string
    mine: boolean
    createdAt: string
    destination: Destination
    /** Only on one's own submissions. */
    account: string | null
    action: 'create' | 'update' | 'newVersion'
    state: 'pending' | 'done' | 'discarded'
    files: FileEntry[]
    draftUrl: string | null
    community: { title: string; slug: string } | null
    communityStatus: 'selected' | 'failed' | null
    metadataSkipped: boolean
    error: string | null
    remoteState: 'draft' | 'published' | 'deleted' | 'unverified' | null
    checkedAt: string | null
    currentFiles?: string[] | null
    busy?: boolean
}

export type Review = {
    status: 'ready'
    action: Submission['action']
    destination: Destination
    account: string
    fingerprint: string
    files: {
        filename: string
        role: FileEntry['role']
        generated: boolean
        action: 'add' | 'replace'
    }[]
    metadata: {
        title: string
        description?: string
        creators: { name: string; affiliation?: string }[]
        access_right: 'open' | 'restricted'
    }
    licenceTitle: string
    community: { title: string; slug: string } | null
    keptFiles: string[]
    changes: { field: string; current: string | null; proposed: string }[]
    /** The project's description, as sent with a new draft. */
    description: string | null
    /** The visibility the draft has in Zenodo now. */
    currentVisibility: string | null
    /** The visibility the plugin's settings ask for. */
    configuredVisibility: 'open' | 'restricted'
    metadataNote: string | null
    targetUrl: string | null
    canSendDocumentOnly: boolean
    earlier: Submission[]
}

export type Preparation =
    | Review
    | { status: 'connect'; destination: Destination }
    | { status: 'generating'; generatedUuid: string }
    | {
          status: 'blocked'
          reason: string
          canSendDocumentOnly?: boolean
          canStartFresh?: boolean
          targetUrl?: string | null
      }
    | { status: 'unfinished'; submission: Submission }

export type ReviewRequest = {
    projectUuid: string
    documentUuid: string
    documentOnly?: boolean
    separate?: boolean
    targetId?: string
    generatedUuid?: string
    fingerprint?: string
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
    const { apiUrl, token } = getApiUrlAndToken()
    const response = await fetch(`${__API_URL__}${path}`, {
        method,
        headers: {
            Authorization: `Bearer ${token ?? ''}`,
            'X-Dsw-Api-Url': new URL(apiUrl, window.location.href).href,
            ...(body ? { 'Content-Type': 'application/json' } : {}),
        },
        body: body ? JSON.stringify(body) : undefined,
    })
    const payload = await response.json().catch(() => null)
    if (!response.ok) {
        throw new Error(payload?.message ?? `The request failed (${response.status}).`)
    }
    return payload as T
}

const query = (params: Record<string, string>) => new URLSearchParams(params).toString()

export const api = {
    connections: () => request<Connection[]>('GET', '/connections'),
    startConnection: (destination: Destination) =>
        request<{ authorizeUrl: string; state: string; callbackOrigin: string }>(
            'POST',
            `/connections/${destination}/start`,
        ),
    completeConnection: (state: string, code: string) =>
        request<Connection>('POST', '/connections/complete', { state, code }),
    disconnect: (destination: Destination) =>
        request<Connection>('DELETE', `/connections/${destination}`),
    licences: (destination: Destination, q: string) =>
        request<{ id: string; title: string }[]>('GET', `/licences?${query({ destination, q })}`),
    communities: (destination: Destination, q: string) =>
        request<{ id: string; slug: string; title: string }[]>(
            'GET',
            `/communities?${query({ destination, q })}`,
        ),
    projectSubmissions: (projectUuid: string) =>
        request<Submission[]>('GET', `/projects/${projectUuid}/submissions`),
    documentSubmissions: (projectUuid: string, documentUuid: string) =>
        request<Submission[]>(
            'GET',
            `/projects/${projectUuid}/documents/${documentUuid}/submissions`,
        ),
    review: (body: ReviewRequest) => request<Preparation>('POST', '/review', body),
    submit: (body: ReviewRequest) =>
        request<{ submission?: Submission; review?: Preparation }>('POST', '/submissions', body),
    advance: (id: string) => request<Submission>('POST', `/submissions/${id}/advance`),
    check: (id: string) => request<Submission>('POST', `/submissions/${id}/check`),
    discard: (id: string) =>
        request<{ draftRemoved: boolean | null; draftUrl: string | null }>(
            'POST',
            `/submissions/${id}/discard`,
        ),
}

export const errorMessage = (error: unknown) =>
    error instanceof Error ? error.message : 'Something went wrong.'
