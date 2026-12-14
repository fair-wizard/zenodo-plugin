import { Alert } from '@ds-wizard/plugin-sdk/ui/Alert'
import { SelectField } from '@ds-wizard/plugin-sdk/ui/Field'
import { useState } from 'react'

import { errorMessage } from '../api'
import { MadmpTemplate } from '../data/settings-data'
import { KnowledgeModel, knowledgeModelVersions, searchKnowledgeModels } from '../wizard'
import AddModal from './AddModal'
import TemplateFields, { chosenDocument, noTemplate } from './TemplateFields'
import TypeHint from './TypeHint'

type Props = { onAdd: (item: MadmpTemplate) => void; onClose: () => void }

export default function AddMadmpModal({ onAdd, onClose }: Props) {
    const [model, setModel] = useState<KnowledgeModel | null>(null)
    const [versions, setVersions] = useState<{ uuid: string; version: string }[]>([])
    const [choice, setChoice] = useState(noTemplate)
    const [tried, setTried] = useState(false)
    const [error, setError] = useState<string | null>(null)

    const chooseModel = (chosen: KnowledgeModel | null) => {
        setModel(chosen)
        setVersions([])
        setError(null)
        if (!chosen) return
        knowledgeModelVersions(chosen.uuid)
            .then(setVersions)
            .catch((e) => setError(errorMessage(e)))
    }

    const add = () => {
        const item = chosenDocument(choice)
        if (!item || !model) {
            setTried(true)
            return
        }
        onAdd({
            ...item,
            knowledgeModelPackageUuid: model.uuid,
            knowledgeModelName: model.name,
            knowledgeModelId: model.id,
            knowledgeModelVersion: model.version,
        })
    }

    return (
        <AddModal title="Add maDMP template" onClose={onClose} onAdd={add}>
            {error && <Alert tone="danger">{error}</Alert>}
            <TypeHint
                label="Knowledge model"
                placeholder="Select knowledge model"
                value={model}
                search={searchKnowledgeModels}
                keyOf={(m) => m.uuid}
                view={(m) => ({
                    label: m.name,
                    code: `${m.id}:${m.version}`,
                    description: m.description,
                })}
                onChange={chooseModel}
                clearable
                error={tried && !model ? 'Select a knowledge model.' : undefined}
            />
            {model && versions.length > 0 && (
                <SelectField
                    label="Version"
                    value={model.uuid}
                    onChange={(uuid) =>
                        setModel({
                            ...model,
                            uuid,
                            version: versions.find((v) => v.uuid === uuid)!.version,
                        })
                    }
                    options={versions.map((v) => ({ value: v.uuid, label: v.version }))}
                />
            )}
            <TemplateFields
                value={choice}
                onChange={setChoice}
                error={tried && !choice.template ? 'Select a document template.' : undefined}
            />
        </AddModal>
    )
}
