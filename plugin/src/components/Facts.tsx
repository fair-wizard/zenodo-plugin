import { DescriptionList, DescriptionListItem } from '@ds-wizard/plugin-sdk/ui/DescriptionList'
import { Grid } from '@ds-wizard/plugin-sdk/ui/Layout'

// Label and value pairs in columns, so that a summary can be read at a glance.
export default function Facts({ items }: { items: DescriptionListItem[] }) {
    return (
        <Grid>
            {items.map((item) => (
                <DescriptionList key={item.term} items={[item]} />
            ))}
        </Grid>
    )
}
