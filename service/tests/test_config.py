import pytest

from zenodo_plugin_service.config import url_allowed

ALLOWED = 'https://*.fair-wizard.com/api'


@pytest.mark.parametrize(
    ('url', 'allowed'),
    [
        ('https://acme.fair-wizard.com/api', True),
        ('https://acme.fair-wizard.com/api/', True),
        ('http://acme.fair-wizard.com/api', False),
        ('https://evil.com/x.fair-wizard.com/api', False),
        ('https://acme.fair-wizard.com@evil.com/api', False),
        ('https://acme.fair-wizard.com:8443/api', False),
        ('https://acme.fair-wizard.com/api?x=1', False),
    ],
)
def test_url_allowed(url, allowed):
    assert url_allowed(url, ALLOWED) is allowed
