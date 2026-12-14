import { Badge, BadgeTone } from '@ds-wizard/plugin-sdk/ui/Badge'

import { Submission } from '../api'

export const when = (value: string) => new Date(value).toLocaleString()

export function ago(value: string): string {
    const format = new Intl.RelativeTimeFormat('en', { numeric: 'auto' })
    let amount = (new Date(value).getTime() - Date.now()) / 1000
    const units: [Intl.RelativeTimeFormatUnit, number][] = [
        ['second', 60],
        ['minute', 60],
        ['hour', 24],
        ['day', 30],
        ['month', 12],
    ]
    for (const [unit, size] of units) {
        if (Math.abs(amount) < size) return format.format(Math.round(amount), unit)
        amount /= size
    }
    return format.format(Math.round(amount), 'year')
}

export function statusOf(submission: Submission): { label: string; tone: BadgeTone; icon: string } {
    if (submission.state === 'pending') {
        return { label: 'Upload not finished', tone: 'warning', icon: 'fa-triangle-exclamation' }
    }
    switch (submission.remoteState) {
        case 'published':
            return { label: 'Published', tone: 'success', icon: 'fa-check' }
        case 'deleted':
            return { label: 'Draft deleted in Zenodo', tone: 'danger', icon: 'fa-trash' }
        case 'unverified':
            return { label: 'Status unverified', tone: 'neutral', icon: 'fa-question' }
        default:
            return { label: 'Private draft', tone: 'info', icon: 'fa-lock' }
    }
}

export function StatusBadge({ submission }: { submission: Submission }) {
    const { label, tone, icon } = statusOf(submission)
    return (
        <Badge tone={tone} icon={icon}>
            {label}
        </Badge>
    )
}
