import pytest

from xcode_agent.external_tools import ExternalToolManifest
from xcode_agent.external_tools.errors import ExternalToolError


def test_external_tool_manifest_requires_external_command_prefix():
    manifest = ExternalToolManifest.create(
        name="echo",
        command_name="external.echo",
        description="Echo tool",
    )

    assert manifest.command_name == "external.echo"

    with pytest.raises(ExternalToolError):
        ExternalToolManifest.create(name="bad", command_name="bad.echo", description="Bad")

