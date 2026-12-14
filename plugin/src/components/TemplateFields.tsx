import { SelectField } from '@ds-wizard/plugin-sdk/ui/Field'

import { EligibleDocument } from '../data/settings-data'
import { loadTemplates, Template } from '../wizard'
import TypeHint from './TypeHint'

let templates: Promise<Template[]> | null = null

async function searchTemplates(q: string): Promise<Template[]> {
    templates ??= loadTemplates()
    const needle = q.toLowerCase()
    try {
        return (await templates)
            .filter((t) => `${t.name} ${t.id}:${t.version}`.toLowerCase().includes(needle))
            .slice(0, 20)
    } catch (error) {
        templates = null
        throw error
    }
}

export type TemplateChoice = { template: Template | null; formatUuid: string }

export const noTemplate: TemplateChoice = { template: null, formatUuid: '' }

export function chosenDocument({ template, formatUuid }: TemplateChoice): EligibleDocument | null {
    const format = template?.formats.find((f) => f.uuid === formatUuid)
    if (!template || !format) return null
    return {
        templateUuid: template.uuid,
        templateId: template.id,
        templateName: template.name,
        templateVersion: template.version,
        formatUuid: format.uuid,
        formatName: format.name,
    }
}

type Props = {
    value: TemplateChoice
    onChange: (value: TemplateChoice) => void
    error?: string
}

// The inputs for a document template version and one of its formats.
export default function TemplateFields({ value, onChange, error }: Props) {
    return (
        <>
            <TypeHint
                label="Document template"
                placeholder="Select document template"
                value={value.template}
                search={searchTemplates}
                keyOf={(t) => t.uuid}
                view={(t) => ({
                    label: t.name,
                    code: `${t.id}:${t.version}`,
                    description: t.description,
                })}
                onChange={(template) =>
                    onChange({ template, formatUuid: template?.formats[0]?.uuid ?? '' })
                }
                clearable
                error={error}
            />
            {value.template && (
                <SelectField
                    label="Format"
                    value={value.formatUuid}
                    onChange={(formatUuid) => onChange({ ...value, formatUuid })}
                    options={value.template.formats.map((f) => ({ value: f.uuid, label: f.name }))}
                />
            )}
        </>
    )
}
