import { PluginMetadata } from '@ds-wizard/plugin-sdk/types'

import pkg from '../package.json' with { type: 'json' }

export const pluginMetadata: PluginMetadata = {
    uuid: '896a8be2-67c3-4984-8e29-0925f45f5bf2',
    name: 'Zenodo Submission Plugin',
    description: 'Submit generated documents and maDMPs to Zenodo.',
    version: pkg.version,
}
