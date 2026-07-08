from xcode_agent.policy.decision import Decision, RiskLevel
from xcode_agent.policy.permission import PermissionPolicy
from xcode_agent.tools.base import ToolMetadata


class DummyTool:
    def __init__(self, metadata):
        self.metadata = metadata

    @property
    def name(self):
        return self.metadata.name

    @property
    def risk_level(self):
        return self.metadata.risk_level

    @property
    def is_read_only(self):
        return self.metadata.is_read_only

    @property
    def is_destructive(self):
        return self.metadata.is_destructive


def test_read_only_tool_allowed():
    tool = DummyTool(
        ToolMetadata(name="Read", description="", risk_level=RiskLevel.LOW, is_read_only=True)
    )
    assert PermissionPolicy().decide(tool).decision == Decision.ALLOW


def test_high_risk_tool_asks():
    tool = DummyTool(
        ToolMetadata(name="Write", description="", risk_level=RiskLevel.HIGH, is_read_only=False)
    )
    assert PermissionPolicy().decide(tool).decision == Decision.ASK


def test_destructive_tool_denied():
    tool = DummyTool(ToolMetadata(name="Delete", description="", is_destructive=True))
    assert PermissionPolicy().decide(tool).decision == Decision.DENY
