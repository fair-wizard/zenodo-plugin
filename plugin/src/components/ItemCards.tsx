import { IconButton } from '@ds-wizard/plugin-sdk/ui/Button'
import { Card } from '@ds-wizard/plugin-sdk/ui/Card'
import { token } from '@ds-wizard/plugin-sdk/ui/tokens'
import { ReactNode } from 'react'

export type Item = { key: string; content: ReactNode; removeLabel: string; onRemove: () => void }

// What has been added, a card each, close together.
export default function ItemCards({ items }: { items: Item[] }) {
    if (items.length === 0) return null
    return (
        <div
            style={{
                display: 'flex',
                flexDirection: 'column',
                gap: token('--ui-space-3'),
                // A field group is a wrapping column, which measures a box
                // without a definite width as far taller than it is.
                inlineSize: '100%',
            }}
        >
            {items.map((item) => (
                <Card key={item.key}>
                    {/* The content takes what is left, so the button keeps its place. */}
                    <div
                        style={{
                            display: 'flex',
                            alignItems: 'center',
                            gap: token('--ui-space-4'),
                        }}
                    >
                        <div style={{ flex: '1 1 0', minInlineSize: 0, overflowWrap: 'anywhere' }}>
                            {item.content}
                        </div>
                        <IconButton
                            icon="fa-trash"
                            label={item.removeLabel}
                            variant="danger"
                            quiet
                            onClick={item.onRemove}
                        />
                    </div>
                </Card>
            ))}
        </div>
    )
}
