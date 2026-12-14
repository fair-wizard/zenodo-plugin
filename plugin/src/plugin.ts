import { PluginBuilder } from '@ds-wizard/plugin-sdk/core'
import { Plugin } from '@ds-wizard/plugin-sdk/types'
import { makeNullCodec } from '@ds-wizard/plugin-sdk/utils'

import Settings from './components/Settings'
import SubmissionsTab from './components/SubmissionsTab'
import SubmitDialog from './components/SubmitDialog'
import UserSettings from './components/UserSettings'
import { SettingsDataCodec } from './data/settings-data'
import { pluginMetadata } from './metadata'

export default function (_settingsInput: unknown, _userSettingsInput: unknown): Plugin {
    return (
        PluginBuilder.create(pluginMetadata, SettingsDataCodec, makeNullCodec())
            // No template or format filter: the wizard would fix it at page load from
            // the organization's settings, hiding what a workspace enables. The
            // dialog checks the settings in force instead.
            .addDocumentAction(
                'fas fa-cloud-arrow-up',
                'Submit to Zenodo',
                'x-zenodo-submission-document-action',
                SubmitDialog,
            )
            .addProjectTab(
                'fas fa-cloud-arrow-up',
                'Submissions',
                'zenodo-submissions',
                'x-zenodo-submission-project-tab',
                SubmissionsTab,
            )
            .addSettings('x-zenodo-submission-settings', Settings)
            .addUserSettings('x-zenodo-submission-user-settings', UserSettings)
            .createPlugin()
    )
}
