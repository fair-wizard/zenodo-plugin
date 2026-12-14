import { SettingsComponentProps } from '@ds-wizard/plugin-sdk/elements'
import { Alert } from '@ds-wizard/plugin-sdk/ui/Alert'
import { Button } from '@ds-wizard/plugin-sdk/ui/Button'
import { CheckboxGroup, FieldGroup, RadioGroup } from '@ds-wizard/plugin-sdk/ui/Field'
import { Grid, Inline, Stack } from '@ds-wizard/plugin-sdk/ui/Layout'
import { Muted } from '@ds-wizard/plugin-sdk/ui/Text'
import { useState } from 'react'

import { api } from '../api'
import { Destination, EligibleDocument, MadmpTemplate, SettingsData } from '../data/settings-data'
import AddDocumentModal from './AddDocumentModal'
import AddMadmpModal from './AddMadmpModal'
import ItemCards from './ItemCards'
import ItemSummary from './ItemSummary'
import TypeHint from './TypeHint'

const templateSummary = (d: EligibleDocument) => ({
    label: d.templateName,
    code: `${d.templateId}:${d.templateVersion}`,
    badges: [d.formatName],
})

export default function Settings({
    settings,
    onSettingsChange,
}: SettingsComponentProps<SettingsData>) {
    const [adding, setAdding] = useState<'document' | 'madmp' | null>(null)

    const set = (changes: Partial<SettingsData>) => onSettingsChange({ ...settings, ...changes })

    const modes = Object.entries(settings.modes)
        .filter(([, enabled]) => enabled)
        .map(([mode]) => mode)

    const addEligible = (item: EligibleDocument) => {
        set({
            eligibleDocuments: [
                ...settings.eligibleDocuments.filter(
                    (other) =>
                        other.templateUuid !== item.templateUuid ||
                        other.formatUuid !== item.formatUuid,
                ),
                item,
            ],
        })
        setAdding(null)
    }

    // One template per knowledge model version: adding another replaces it.
    const addMadmp = (item: MadmpTemplate) => {
        set({
            madmpTemplates: [
                ...settings.madmpTemplates.filter(
                    (other) => other.knowledgeModelPackageUuid !== item.knowledgeModelPackageUuid,
                ),
                item,
            ],
        })
        setAdding(null)
    }

    return (
        <Stack loose>
            <RadioGroup
                label="Destination"
                inline
                value={settings.destination}
                // A community exists only at the destination it was found at.
                onChange={(destination) =>
                    set({ destination: destination as Destination, community: null })
                }
                options={[
                    {
                        value: 'sandbox',
                        label: 'Zenodo Sandbox',
                        description: 'For testing. Nothing gets a real DOI.',
                        icon: 'fa-flask',
                    },
                    {
                        value: 'production',
                        label: 'Zenodo',
                        description: 'The production repository.',
                        icon: 'fa-globe',
                    },
                ]}
            />

            <FieldGroup
                legend="Eligible documents"
                hint="Only documents made with these can be submitted. “Submit to Zenodo” is in every document’s menu."
                stacked
            >
                {settings.eligibleDocuments.length === 0 && (
                    <Alert tone="warning">Add at least one, or nobody can submit anything.</Alert>
                )}
                <ItemCards
                    items={settings.eligibleDocuments.map((item) => ({
                        key: `${item.templateUuid}-${item.formatUuid}`,
                        content: <ItemSummary {...templateSummary(item)} />,
                        removeLabel: `Remove ${item.templateName} ${item.formatName}`,
                        onRemove: () =>
                            set({
                                eligibleDocuments: settings.eligibleDocuments.filter(
                                    (other) => other !== item,
                                ),
                            }),
                    }))}
                />
                <Inline>
                    <Button icon="fa-plus" onClick={() => setAdding('document')}>
                        Add document
                    </Button>
                </Inline>
            </FieldGroup>

            <FieldGroup legend="Submission modes" stacked>
                <CheckboxGroup
                    label="Users can submit"
                    values={modes}
                    onChange={(values) =>
                        set({
                            modes: {
                                documentOnly: values.includes('documentOnly'),
                                withMadmp: values.includes('withMadmp'),
                                madmpOnly: values.includes('madmpOnly'),
                            },
                        })
                    }
                    options={[
                        {
                            value: 'documentOnly',
                            label: 'Document only',
                            description: 'The selected document on its own.',
                        },
                        {
                            value: 'withMadmp',
                            label: 'Document with maDMP',
                            description: 'The document and the maDMP of the same revision.',
                        },
                        {
                            value: 'madmpOnly',
                            label: 'maDMP only',
                            description: 'The maDMP JSON on its own.',
                        },
                    ]}
                    error={modes.length === 0 ? 'Enable at least one mode.' : undefined}
                />
            </FieldGroup>

            <FieldGroup
                legend="Accompanying maDMP"
                hint="For each knowledge model version, the document template and JSON format that produce its maDMP."
                stacked
            >
                {settings.modes.withMadmp && settings.madmpTemplates.length === 0 && (
                    <Alert tone="warning">
                        “Document with maDMP” needs a template here to take effect.
                    </Alert>
                )}
                <ItemCards
                    items={settings.madmpTemplates.map((item) => ({
                        key: item.knowledgeModelPackageUuid,
                        content: (
                            <Grid>
                                <Stack>
                                    <Muted>Knowledge model</Muted>
                                    <ItemSummary
                                        label={item.knowledgeModelName}
                                        code={`${item.knowledgeModelId}:${item.knowledgeModelVersion}`}
                                    />
                                </Stack>
                                <Stack>
                                    <Muted>maDMP template</Muted>
                                    <ItemSummary {...templateSummary(item)} />
                                </Stack>
                            </Grid>
                        ),
                        removeLabel: `Remove maDMP of ${item.knowledgeModelName}`,
                        onRemove: () =>
                            set({
                                madmpTemplates: settings.madmpTemplates.filter(
                                    (other) => other !== item,
                                ),
                            }),
                    }))}
                />
                <Inline>
                    <Button icon="fa-plus" onClick={() => setAdding('madmp')}>
                        Add maDMP template
                    </Button>
                </Inline>
            </FieldGroup>

            <FieldGroup legend="Record" hint="Applied to new drafts." stacked>
                <TypeHint
                    label="Licence"
                    placeholder="Select licence"
                    value={settings.licence}
                    search={(q) => api.licences(settings.destination, q)}
                    keyOf={(l) => l.id}
                    view={(l) => ({ label: l.title, code: l.id })}
                    onChange={(licence) => licence && set({ licence })}
                />
                <RadioGroup
                    label="File visibility after publication"
                    inline
                    value={settings.visibility}
                    onChange={(visibility) =>
                        set({ visibility: visibility as SettingsData['visibility'] })
                    }
                    options={[
                        {
                            value: 'open',
                            label: 'Public',
                            description: 'Anybody can download the files.',
                            icon: 'fa-lock-open',
                        },
                        {
                            value: 'restricted',
                            label: 'Restricted',
                            description: 'Only the record’s metadata is public.',
                            icon: 'fa-lock',
                        },
                    ]}
                />
                <TypeHint
                    label="Community (optional)"
                    placeholder="Select community"
                    value={settings.community}
                    search={(q) => api.communities(settings.destination, q)}
                    keyOf={(c) => c.id}
                    view={(c) => ({ label: c.title, code: c.slug })}
                    onChange={(community) => set({ community })}
                    clearable
                />
            </FieldGroup>

            {adding === 'document' && (
                <AddDocumentModal onAdd={addEligible} onClose={() => setAdding(null)} />
            )}
            {adding === 'madmp' && (
                <AddMadmpModal onAdd={addMadmp} onClose={() => setAdding(null)} />
            )}
        </Stack>
    )
}
