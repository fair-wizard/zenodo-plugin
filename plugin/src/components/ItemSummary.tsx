import { Badge } from '@ds-wizard/plugin-sdk/ui/Badge'
import { ItemIcon } from '@ds-wizard/plugin-sdk/ui/ItemIcon'
import { Label, Muted } from '@ds-wizard/plugin-sdk/ui/Text'

export type Summary = {
    label: string
    /** An identifier, shown as a badge under the name. */
    code?: string
    badges?: string[]
    description?: string
}

// One thing as a row, as the wizard's typehint inputs draw it: the round icon,
// then the name, the identifier and what the thing is.
export default function ItemSummary({ label, code, badges = [], description }: Summary) {
    return (
        <span className="c-item-summary">
            <ItemIcon name={label} />
            <span className="c-item-summary__lines">
                <Label>{label}</Label>
                {(code || badges.length > 0) && (
                    // Wraps, so a long badge does not squeeze the identifier away.
                    <span className="c-item-summary__code" style={{ flexWrap: 'wrap' }}>
                        {code && (
                            <span className="c-item-summary__id">
                                <Badge>{code}</Badge>
                            </span>
                        )}
                        {badges.map((badge) => (
                            <Badge key={badge}>{badge}</Badge>
                        ))}
                    </span>
                )}
                {description && <Muted>{description}</Muted>}
            </span>
        </span>
    )
}
