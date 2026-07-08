import pytest

from xcode_agent.agent import AgentActionParseError
from xcode_agent.agent.parser import AgentActionParser


def test_parse_call_tool_action():
    action = AgentActionParser().parse(
        '{"type":"call_tool","command_name":"workspace.info","args":{},"rationale":"Inspect."}'
    )

    assert action.type == "call_tool"
    assert action.command_name == "workspace.info"
    assert action.args == {}


def test_parse_finish_action():
    action = AgentActionParser().parse(
        '{"type":"finish","final_message":"Completed.","rationale":"Done."}'
    )

    assert action.type == "finish"
    assert action.final_message() == "Completed."


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '{"type":"call_tool","args":{}}',
        '{"type":"call_tool","command_name":"workspace.info","args":[]}',
        '{"type":"call_tool","command_name":"shell.exec","args":{}}',
    ],
)
def test_parse_rejects_invalid_or_unsafe_actions(text):
    with pytest.raises(AgentActionParseError) as exc:
        AgentActionParser().parse(text)

    assert exc.value.error_code == "agent.action_parse_failed"
