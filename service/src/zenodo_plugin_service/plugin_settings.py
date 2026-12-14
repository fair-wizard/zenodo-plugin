"""The plugin's settings as the wizard stores them (see the plugin's schema)."""

import json
import typing

import pydantic


class Model(pydantic.BaseModel):
    model_config = pydantic.ConfigDict(extra='ignore')


class EligibleDocument(Model):
    templateUuid: str
    formatUuid: str


class MadmpTemplate(Model):
    knowledgeModelPackageUuid: str
    templateUuid: str
    formatUuid: str


class Modes(Model):
    documentOnly: bool = True
    withMadmp: bool = True
    madmpOnly: bool = True


class Licence(Model):
    id: str = 'cc-by-4.0'
    title: str = 'Creative Commons Attribution 4.0 International'


class Community(Model):
    id: str
    slug: str
    title: str


class PluginSettings(Model):
    destination: typing.Literal['sandbox', 'production'] = 'sandbox'
    eligibleDocuments: list[EligibleDocument] = []
    modes: Modes = Modes()
    madmpTemplates: list[MadmpTemplate] = []
    licence: Licence = Licence()
    visibility: typing.Literal['open', 'restricted'] = 'open'
    community: Community | None = None

    def is_eligible(self, template_uuid: str, format_uuid: str) -> bool:
        return any(
            item.templateUuid == template_uuid
            and item.formatUuid == format_uuid
            for item in self.eligibleDocuments
        )

    def madmp_for(self, package_uuid: str) -> MadmpTemplate | None:
        return next(
            (
                item
                for item in self.madmpTemplates
                if item.knowledgeModelPackageUuid == package_uuid
            ),
            None,
        )


def parse_settings(raw: object) -> PluginSettings:
    if isinstance(raw, str):
        raw = json.loads(raw) if raw.strip() else None
    # As in the plugin: settings that do not parse mean the defaults.
    try:
        return PluginSettings.model_validate(raw or {})
    except pydantic.ValidationError:
        return PluginSettings()
