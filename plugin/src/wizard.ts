// What the settings look up in the wizard: document templates and knowledge
// models.
import { getApiUrlAndToken, requestJson } from '@ds-wizard/plugin-sdk/requests'
import { z } from 'zod'

const TemplateSchema = z.object({
    uuid: z.string(),
    id: z.string(),
    name: z.string(),
    version: z.string(),
    description: z.string().default(''),
    formats: z.array(z.object({ uuid: z.string(), name: z.string() })),
})

const PackageSchema = z.object({
    uuid: z.string(),
    id: z.string(),
    name: z.string(),
    version: z.string(),
    description: z.string().default(''),
})

export type Template = z.infer<typeof TemplateSchema>
export type KnowledgeModel = z.infer<typeof PackageSchema>

function get<T extends z.ZodTypeAny>(path: string, schema: T) {
    const { apiUrl, token } = getApiUrlAndToken()
    return requestJson(`${apiUrl}${path}`, schema, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
}

export const loadTemplates = () => get('/document-templates/all', z.array(TemplateSchema))

export async function searchKnowledgeModels(q: string): Promise<KnowledgeModel[]> {
    const page = await get(
        `/knowledge-model-packages/suggestions?${new URLSearchParams({ q, phase: 'ReleasedKnowledgeModelPackagePhase', size: '20' })}`,
        z.object({ _embedded: z.object({ knowledgeModelPackages: z.array(PackageSchema) }) }),
    )
    return page._embedded.knowledgeModelPackages
}

export async function knowledgeModelVersions(uuid: string) {
    const detail = await get(
        `/knowledge-model-packages/${uuid}`,
        z.object({ versions: z.array(z.object({ uuid: z.string(), version: z.string() })) }),
    )
    return detail.versions
}
