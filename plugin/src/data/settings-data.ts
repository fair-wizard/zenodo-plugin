import { makeJsonCodec } from '@ds-wizard/plugin-sdk/utils'
import { z } from 'zod'

// The service reads the same settings: keep `plugin_settings.py` in step.

const EligibleDocumentSchema = z.object({
    templateUuid: z.string(),
    templateId: z.string(),
    templateName: z.string(),
    templateVersion: z.string(),
    formatUuid: z.string(),
    formatName: z.string(),
})

const MadmpTemplateSchema = EligibleDocumentSchema.extend({
    knowledgeModelPackageUuid: z.string(),
    knowledgeModelName: z.string(),
    knowledgeModelId: z.string(),
    knowledgeModelVersion: z.string(),
})

export const SettingsDataSchema = z.object({
    destination: z.enum(['sandbox', 'production']).default('sandbox'),
    eligibleDocuments: z.array(EligibleDocumentSchema).default([]),
    modes: z
        .object({
            documentOnly: z.boolean(),
            withMadmp: z.boolean(),
            madmpOnly: z.boolean(),
        })
        .default({ documentOnly: true, withMadmp: true, madmpOnly: true }),
    madmpTemplates: z.array(MadmpTemplateSchema).default([]),
    licence: z
        .object({ id: z.string(), title: z.string() })
        .default({ id: 'cc-by-4.0', title: 'Creative Commons Attribution 4.0 International' }),
    visibility: z.enum(['open', 'restricted']).default('open'),
    community: z
        .object({ id: z.string(), slug: z.string(), title: z.string() })
        .nullable()
        .default(null),
})

export type SettingsData = z.infer<typeof SettingsDataSchema>
export type EligibleDocument = z.infer<typeof EligibleDocumentSchema>
export type MadmpTemplate = z.infer<typeof MadmpTemplateSchema>
export type Destination = SettingsData['destination']

export const DefaultSettingsData: SettingsData = SettingsDataSchema.parse({})

export const SettingsDataCodec = makeJsonCodec(SettingsDataSchema, DefaultSettingsData)

export const destinationNames: Record<Destination, string> = {
    sandbox: 'Zenodo Sandbox',
    production: 'Zenodo',
}
