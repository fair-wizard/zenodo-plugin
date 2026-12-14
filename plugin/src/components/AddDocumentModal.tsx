import { useState } from 'react'

import { EligibleDocument } from '../data/settings-data'
import AddModal from './AddModal'
import TemplateFields, { chosenDocument, noTemplate } from './TemplateFields'

type Props = { onAdd: (item: EligibleDocument) => void; onClose: () => void }

export default function AddDocumentModal({ onAdd, onClose }: Props) {
    const [choice, setChoice] = useState(noTemplate)
    const [tried, setTried] = useState(false)

    const add = () => {
        const item = chosenDocument(choice)
        if (item) onAdd(item)
        else setTried(true)
    }

    return (
        <AddModal title="Add eligible document" onClose={onClose} onAdd={add}>
            <TemplateFields
                value={choice}
                onChange={setChoice}
                error={tried && !choice.template ? 'Select a document template.' : undefined}
            />
        </AddModal>
    )
}
