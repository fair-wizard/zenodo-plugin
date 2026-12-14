import { Badge } from '@ds-wizard/plugin-sdk/ui/Badge'
import { Icon } from '@ds-wizard/plugin-sdk/ui/Icon'
import { List, ListItem } from '@ds-wizard/plugin-sdk/ui/ListItem'

export type ListedFile = {
    filename: string
    role?: 'document' | 'madmp'
    note?: { label: string; tone: 'success' | 'warning' | 'info' | 'neutral' }
}

export default function FileList({ files }: { files: ListedFile[] }) {
    return (
        <List>
            {files.map((file) => (
                <ListItem
                    key={file.filename}
                    icon={
                        <Icon name={file.filename.endsWith('.json') ? 'fa-file-code' : 'fa-file'} />
                    }
                    title={file.filename}
                    fragments={[
                        ...(file.role === 'madmp' ? [<Badge key="role">maDMP</Badge>] : []),
                        ...(file.note
                            ? [
                                  <Badge key="note" tone={file.note.tone}>
                                      {file.note.label}
                                  </Badge>,
                              ]
                            : []),
                    ]}
                />
            ))}
        </List>
    )
}
