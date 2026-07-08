from xcode_agent.agent import AgentActionParser, AgentRuntime, build_run_policy
from xcode_agent.commands.base import Command, CommandResult
from xcode_agent.commands.registry import CommandRegistry
from xcode_agent.core.session_runtime import SessionRuntime
from xcode_agent.events import EventBus, TestEventSink
from xcode_agent.llm import FakeLLMClient, LLMMessage, LLMResponse, LLMToolCall
from xcode_agent.policy.decision import RiskLevel
from xcode_agent.workspace.workspace import Workspace


class FailingCommand(Command):
    name = "agent.fail"
    description = "Fail for agent runtime tests."

    def execute(self, event_stream=None, **kwargs):
        raise RuntimeError("boom")


class HighRiskCommand(Command):
    name = "agent.high_risk"
    description = "High-risk command."
    risk_level = RiskLevel.HIGH

    def execute(self, event_stream=None, **kwargs):
        return CommandResult(ok=True, content={"ok": True})


class ValidationCommand(Command):
    name = "run.pytest"
    description = "Run pytest for agent runtime tests."
    input_schema = {
        "type": "object",
        "properties": {
            "paths": {"type": "array", "items": {"type": "string"}},
        },
    }

    def __init__(self):
        self.called = False

    def execute(self, event_stream=None, **kwargs):
        self.called = True
        return CommandResult(ok=True, content={"called": True, "paths": kwargs.get("paths")})


def test_agent_runtime_finish_only_writes_checkpoint_and_context(tmp_path):
    (tmp_path / "XCODE.md").write_text("Use safe tools.", encoding="utf-8")
    sink = TestEventSink()
    llm = FakeLLMClient(['{"type":"finish","final_message":"Done."}'])
    runtime = AgentRuntime(
        llm_client=llm,
        session_runtime=SessionRuntime(CommandRegistry(), event_bus=EventBus([sink])),
    )

    result = runtime.run("Inspect", workspace=tmp_path)

    assert result.status == "ok"
    assert result.final_message == "Done."
    assert result.metadata["checkpoint_path"]
    assert "Use safe tools." in llm.requests[0].messages[0].content
    assert "agent.run.completed" in sink.event_types()


def test_agent_runtime_records_prompt_estimate_and_usage_calibration(tmp_path):
    sink = TestEventSink()
    llm = FakeLLMClient(
        [
            LLMResponse.from_text(
                '{"type":"finish","final_message":"Done."}',
                usage={"prompt_tokens": 42, "completion_tokens": 8, "total_tokens": 50},
            )
        ]
    )
    runtime = AgentRuntime(
        llm_client=llm,
        session_runtime=SessionRuntime(CommandRegistry(), event_bus=EventBus([sink])),
        model="deepseek-v4-flash",
        model_profile="deepseek",
        history_max_tokens=1_000,
        max_output_tokens=128,
    )

    result = runtime.run("Inspect", workspace=tmp_path)

    requested = next(event for event in sink.events if event.type == "agent.llm.requested")
    calibrated = next(
        event for event in sink.events if event.type == "agent.llm.usage_calibrated"
    )
    usage_report = result.metadata["llm_usage_report"]

    assert requested.payload["prompt_estimate"]["estimated_prompt_tokens"] > 0
    assert calibrated.payload["actual_prompt_tokens"] == 42
    assert usage_report["actual_prompt_tokens"] == 42
    assert usage_report["estimated_prompt_tokens"] > 0
    assert usage_report["safe_input_tokens"] == 1_000


def test_agent_runtime_direct_answers_capability_question_without_tools(tmp_path):
    llm = FakeLLMClient(["本地文件搜索功能可以按文件名和内容查找。"])
    runtime = AgentRuntime(llm_client=llm)

    result = runtime.run("介绍一下你的本地文件搜索功能", workspace=tmp_path)

    assert result.status == "ok"
    assert result.final_message == "本地文件搜索功能可以按文件名和内容查找。"
    assert len(result.steps) == 1
    assert result.steps[0].action is not None
    assert result.steps[0].action.type == "finish"
    assert llm.requests[0].tools == []
    assert result.metadata["run_policy"]["direct_answer"] is True
    assert result.metadata["run_policy"]["intent"] == "capability"
    assert result.metadata["termination_reason"] == "finished"


def test_run_policy_allows_context_for_specific_file_explanation():
    policy = build_run_policy(
        "介绍一下 src/xcode_agent/agent/runtime.py",
        default_max_steps=8,
    )

    assert policy.direct_answer is False
    assert policy.intent == "inspection"
    assert policy.allow_tools is True
    assert policy.allow_validation_tools is False


def test_agent_runtime_denies_validation_tool_for_plain_inspection(tmp_path):
    command = ValidationCommand()
    registry = CommandRegistry()
    registry.register(command)
    llm = FakeLLMClient(
        [
            '{"type":"call_tool","command_name":"run.pytest","args":{"paths":["tests"]}}',
            '{"type":"finish","final_message":"Validation was not needed."}',
        ]
    )
    runtime = AgentRuntime(
        llm_client=llm,
        session_runtime=SessionRuntime(registry),
        max_steps=2,
    )

    result = runtime.run("Inspect workspace", workspace=tmp_path)

    assert result.status == "ok"
    assert command.called is False
    assert result.steps[0].observation is not None
    assert result.steps[0].observation.error_code == "agent.tool_policy_denied"
    assert "run.pytest is a validation tool" in result.steps[0].observation.summary
    assert result.metadata["run_policy"]["allow_validation_tools"] is False


def test_agent_runtime_allows_validation_tool_for_explicit_validation(tmp_path):
    command = ValidationCommand()
    registry = CommandRegistry()
    registry.register(command)
    llm = FakeLLMClient(
        [
            '{"type":"call_tool","command_name":"run.pytest","args":{"paths":["tests"]}}',
            '{"type":"finish","final_message":"Validation completed."}',
        ]
    )
    runtime = AgentRuntime(
        llm_client=llm,
        session_runtime=SessionRuntime(registry),
        max_steps=2,
    )

    result = runtime.run("run pytest", workspace=tmp_path)

    assert result.status == "ok"
    assert command.called is True
    assert result.steps[0].observation is not None
    assert result.steps[0].observation.status == "ok"
    assert result.metadata["run_policy"]["intent"] == "validation"
    assert result.metadata["run_policy"]["allow_validation_tools"] is True


def test_agent_runtime_fits_messages_and_tool_schemas_to_prompt_budget():
    runtime = AgentRuntime(
        llm_client=FakeLLMClient(),
        history_max_tokens=500,
        max_output_tokens=64,
    )
    messages = [
        LLMMessage(role="system", content="system rules " + "s " * 400),
        LLMMessage(role="user", content="current task " + "u " * 400),
        LLMMessage(role="assistant", content="assistant context " + "a " * 400),
    ]
    tools = [
        {
            "type": "function",
            "function": {
                "name": "huge_tool",
                "description": "d" * 800,
                "parameters": {"type": "object", "properties": {"x": {"type": "string"}}},
            },
        }
    ]

    fitted, report = runtime._fit_messages_to_prompt_budget(messages, tools=tools)
    estimate = runtime._estimate_llm_prompt(fitted, tools=tools)

    assert report["trimmed"] is True
    assert estimate["estimated_prompt_tokens"] <= 1_000
    assert estimate["message_tokens"] <= report["message_budget_tokens"]


def test_agent_runtime_executes_tool_through_session_runtime(tmp_path):
    Workspace.init(tmp_path)
    sink = TestEventSink()
    llm = FakeLLMClient(
        [
            '{"type":"call_tool","command_name":"workspace.info","args":{}}',
            '{"type":"finish","final_message":"Workspace inspected."}',
        ]
    )
    from xcode_agent.commands import default_command_registry

    runtime = AgentRuntime(
        llm_client=llm,
        session_runtime=SessionRuntime(default_command_registry(), event_bus=EventBus([sink])),
    )

    result = runtime.run("Inspect workspace", workspace=tmp_path)

    assert result.status == "ok"
    assert result.steps[0].observation is not None
    assert result.steps[0].observation.status == "ok"
    assert "permission.allowed" in sink.event_types()
    assert "agent.tool.observed" in sink.event_types()


def test_agent_runtime_executes_native_tool_call_through_session_runtime(tmp_path):
    Workspace.init(tmp_path)
    sink = TestEventSink()
    tool_call = LLMToolCall(
        tool_call_id="call_1",
        name="workspace__info",
        arguments={},
        raw_arguments="{}",
    )
    llm = FakeLLMClient(
        [
            LLMResponse.from_text(
                "",
                tool_calls=[tool_call],
                metadata={
                    "assistant_tool_calls": [tool_call.to_assistant_tool_call()],
                    "native_tool_calls": True,
                },
            ),
            '{"type":"finish","final_message":"Workspace inspected."}',
        ]
    )
    from xcode_agent.commands import default_command_registry

    runtime = AgentRuntime(
        llm_client=llm,
        session_runtime=SessionRuntime(default_command_registry(), event_bus=EventBus([sink])),
    )

    result = runtime.run("Inspect workspace", workspace=tmp_path)

    assert result.status == "ok"
    assert result.steps[0].action is not None
    assert result.steps[0].action.command_name == "workspace.info"
    assert result.steps[0].action.metadata["tool_call_id"] == "call_1"
    assert result.steps[0].observation is not None
    assert result.steps[0].observation.status == "ok"
    assert "permission.allowed" in sink.event_types()
    assert "agent.tool.observed" in sink.event_types()
    first_request = llm.requests[0]
    tool_names = {tool["function"]["name"] for tool in first_request.tools}
    assert "workspace__info" in tool_names


def test_agent_runtime_executes_and_replays_all_native_tool_calls(tmp_path):
    Workspace.init(tmp_path)
    first_tool_call = LLMToolCall(
        tool_call_id="call_1",
        name="workspace__info",
        arguments={},
        raw_arguments="{}",
    )
    second_tool_call = LLMToolCall(
        tool_call_id="call_2",
        name="tool__list",
        arguments={},
        raw_arguments="{}",
    )
    llm = FakeLLMClient(
        [
            LLMResponse.from_text(
                "",
                tool_calls=[first_tool_call, second_tool_call],
                metadata={
                    "assistant_tool_calls": [
                        first_tool_call.to_assistant_tool_call(),
                        second_tool_call.to_assistant_tool_call(),
                    ],
                    "native_tool_calls": True,
                },
            ),
            '{"type":"finish","final_message":"Workspace inspected."}',
        ]
    )
    from xcode_agent.commands import default_command_registry

    runtime = AgentRuntime(
        llm_client=llm,
        session_runtime=SessionRuntime(default_command_registry()),
    )

    result = runtime.run("Inspect workspace", workspace=tmp_path)

    assert result.status == "ok"
    second_request_messages = [message.to_dict() for message in llm.requests[1].messages]
    assistant_tool_messages = [
        message
        for message in second_request_messages
        if message["role"] == "assistant" and message.get("tool_calls")
    ]
    tool_result_messages = [
        message for message in second_request_messages if message["role"] == "tool"
    ]
    assert len(assistant_tool_messages) == 1
    assert [
        tool_call["id"] for tool_call in assistant_tool_messages[0]["tool_calls"]
    ] == ["call_1", "call_2"]
    assert [message["tool_call_id"] for message in tool_result_messages] == [
        "call_1",
        "call_2",
    ]
    assert [step.action.command_name for step in result.steps[:2]] == [
        "workspace.info",
        "tool.list",
    ]


def test_agent_runtime_tool_list_returns_agent_commands(tmp_path):
    Workspace.init(tmp_path)
    tool_call = LLMToolCall(
        tool_call_id="call_1",
        name="tool__list",
        arguments={},
        raw_arguments="{}",
    )
    llm = FakeLLMClient(
        [
            LLMResponse.from_text(
                "",
                tool_calls=[tool_call],
                metadata={
                    "assistant_tool_calls": [tool_call.to_assistant_tool_call()],
                    "native_tool_calls": True,
                },
            ),
            '{"type":"finish","final_message":"Tools inspected."}',
        ]
    )
    from xcode_agent.commands import default_command_registry

    runtime = AgentRuntime(
        llm_client=llm,
        session_runtime=SessionRuntime(default_command_registry()),
    )

    result = runtime.run("List tools", workspace=tmp_path)

    assert result.status == "ok"
    observation = result.steps[0].observation
    assert observation is not None
    assert observation.tool_result is not None
    names = {item["name"] for item in observation.tool_result.content}
    assert "workspace.info" in names
    assert "tool.list" in names
    assert "FileSearch" not in names


def test_agent_runtime_records_unsupported_native_tool_call_and_continues(tmp_path):
    Workspace.init(tmp_path)
    tool_call = LLMToolCall(
        tool_call_id="call_1",
        name="FileSearch",
        arguments={"pattern": "**/*"},
        raw_arguments='{"pattern":"**/*"}',
    )
    llm = FakeLLMClient(
        [
            LLMResponse.from_text(
                "",
                tool_calls=[tool_call],
                metadata={
                    "assistant_tool_calls": [tool_call.to_assistant_tool_call()],
                    "native_tool_calls": True,
                },
            ),
            '{"type":"finish","final_message":"Unsupported tool observed."}',
        ]
    )

    runtime = AgentRuntime(llm_client=llm)

    result = runtime.run("Use unsupported native tool", workspace=tmp_path)

    assert result.status == "ok"
    assert result.steps[0].action is not None
    assert result.steps[0].action.command_name == "FileSearch"
    assert result.steps[0].observation is not None
    assert result.steps[0].observation.error_code == "agent.tool_not_allowed"
    second_request_messages = [message.to_dict() for message in llm.requests[1].messages]
    assert any(
        message.get("role") == "tool" and message.get("tool_call_id") == "call_1"
        for message in second_request_messages
    )


def test_agent_runtime_returns_invalid_arguments_as_retryable_tool_error(tmp_path):
    Workspace.init(tmp_path)
    tool_call = LLMToolCall(
        tool_call_id="call_bad_args",
        name="workspace__info",
        arguments={},
        raw_arguments='{invalid',
        metadata={"argument_parse_error": "Expecting property name"},
    )
    llm = FakeLLMClient(
        [
            LLMResponse.from_text(
                "",
                tool_calls=[tool_call],
                metadata={
                    "assistant_tool_calls": [tool_call.to_assistant_tool_call()],
                    "native_tool_calls": True,
                },
            ),
            '{"type":"finish","final_message":"Bad arguments observed."}',
        ]
    )
    runtime = AgentRuntime(llm_client=llm)

    result = runtime.run("Recover from invalid arguments", workspace=tmp_path)

    assert result.status == "ok"
    observation = result.steps[0].observation
    assert observation is not None
    assert observation.error_code == "agent.invalid_tool_arguments"
    assert observation.tool_result is not None
    assert observation.tool_result.metadata["retryable"] is True
    second_request_messages = [message.to_dict() for message in llm.requests[1].messages]
    assert any(
        message.get("role") == "tool"
        and message.get("tool_call_id") == "call_bad_args"
        and "valid JSON object" in message.get("content", "")
        for message in second_request_messages
    )


def test_agent_runtime_tool_schema_comes_from_registered_command(tmp_path):
    from xcode_agent.commands import default_command_registry

    registry = default_command_registry()
    runtime = AgentRuntime(
        llm_client=FakeLLMClient(),
        session_runtime=SessionRuntime(registry),
    )

    definitions = {
        item["function"]["name"]: item["function"]["parameters"]
        for item in runtime._llm_tool_definitions()
    }

    assert definitions["run__pytest"] == registry.resolve("run.pytest").input_schema
    assert definitions["patch__create"] == registry.resolve("patch.create").input_schema
    assert definitions["web__search"] == registry.resolve("web.search").input_schema
    assert definitions["web__fetch"] == registry.resolve("web.fetch").input_schema


def test_agent_runtime_replays_native_reasoning_content(tmp_path):
    Workspace.init(tmp_path)
    tool_call = LLMToolCall(
        tool_call_id="call_1",
        name="workspace__info",
        arguments={},
        raw_arguments="{}",
    )
    llm = FakeLLMClient(
        [
            LLMResponse.from_text(
                "",
                tool_calls=[tool_call],
                metadata={
                    "assistant_tool_calls": [tool_call.to_assistant_tool_call()],
                    "native_tool_calls": True,
                    "reasoning_content": "thinking before tool call",
                },
            ),
            '{"type":"finish","final_message":"Workspace inspected."}',
        ]
    )
    from xcode_agent.commands import default_command_registry

    runtime = AgentRuntime(
        llm_client=llm,
        session_runtime=SessionRuntime(default_command_registry()),
    )

    result = runtime.run("Inspect workspace", workspace=tmp_path)

    assert result.status == "ok"
    second_request_messages = [message.to_dict() for message in llm.requests[1].messages]
    assistant_tool_messages = [
        message
        for message in second_request_messages
        if message["role"] == "assistant" and message.get("tool_calls")
    ]
    assert assistant_tool_messages[0]["reasoning_content"] == "thinking before tool call"


def test_agent_runtime_records_tool_failure_then_can_finish(tmp_path):
    registry = CommandRegistry()
    registry.register(FailingCommand())
    sink = TestEventSink()
    llm = FakeLLMClient(
        [
            '{"type":"call_tool","command_name":"agent.fail","args":{}}',
            '{"type":"finish","final_message":"Failure observed."}',
        ]
    )
    runtime = AgentRuntime(
        llm_client=llm,
        session_runtime=SessionRuntime(registry, event_bus=EventBus([sink])),
        action_parser=AgentActionParser(["agent.fail"]),
    )

    result = runtime.run("Fail once", workspace=tmp_path)

    assert result.status == "ok"
    assert result.steps[0].observation is not None
    assert result.steps[0].observation.error_code == "tool.failed"
    assert "tool.failed" in sink.event_types()


def test_agent_runtime_keeps_permission_pipeline_enforced(tmp_path):
    registry = CommandRegistry()
    registry.register(HighRiskCommand())
    sink = TestEventSink()
    llm = FakeLLMClient(
        [
            '{"type":"call_tool","command_name":"agent.high_risk","args":{}}',
            '{"type":"finish","final_message":"Denied safely."}',
        ]
    )
    runtime = AgentRuntime(
        llm_client=llm,
        session_runtime=SessionRuntime(registry, event_bus=EventBus([sink])),
        action_parser=AgentActionParser(["agent.high_risk"]),
    )

    result = runtime.run("Try high-risk", workspace=tmp_path)

    assert result.status == "ok"
    assert result.steps[0].observation is not None
    assert result.steps[0].observation.error_code == "permission.denied"
    assert "permission.denied" in sink.event_types()


def test_agent_runtime_parse_failure_returns_dotted_error_code(tmp_path):
    runtime = AgentRuntime(llm_client=FakeLLMClient(["not json"]))

    result = runtime.run("Bad output", workspace=tmp_path)

    assert result.status == "error"
    assert result.metadata["error_code"] == "agent.action_parse_failed"


def test_agent_runtime_max_steps_exceeded(tmp_path):
    runtime = AgentRuntime(
        llm_client=FakeLLMClient(
            [
                '{"type":"call_tool","command_name":"workspace.info","args":{}}',
                '{"type":"call_tool","command_name":"workspace.info","args":{}}',
                "",
            ]
        ),
        max_steps=2,
    )

    result = runtime.run("Loop", workspace=tmp_path)

    assert result.status == "error"
    assert result.metadata["error_code"] == "agent.max_steps_exceeded"
    assert len(result.steps) == 2


def test_agent_runtime_finalizes_without_tools_after_max_steps(tmp_path):
    Workspace.init(tmp_path)
    tool_call = LLMToolCall(
        tool_call_id="call_1",
        name="workspace__info",
        arguments={},
        raw_arguments="{}",
    )
    llm = FakeLLMClient(
        [
            LLMResponse.from_text(
                "",
                tool_calls=[tool_call],
                metadata={
                    "assistant_tool_calls": [tool_call.to_assistant_tool_call()],
                    "native_tool_calls": True,
                },
            ),
            "Workspace inspected. No files were modified.",
        ]
    )
    from xcode_agent.commands import default_command_registry

    runtime = AgentRuntime(
        llm_client=llm,
        session_runtime=SessionRuntime(default_command_registry()),
        max_steps=1,
    )

    result = runtime.run("Inspect workspace", workspace=tmp_path)

    assert result.status == "ok"
    assert result.final_message == "Workspace inspected. No files were modified."
    assert result.metadata["finalized_after_max_steps"] is True
    assert result.steps[-1].action is not None
    assert result.steps[-1].action.type == "finish"
    assert llm.requests[-1].tools == []


def test_agent_runtime_finalizes_after_max_steps_even_if_last_tool_failed(tmp_path):
    registry = CommandRegistry()
    registry.register(FailingCommand())
    llm = FakeLLMClient(
        [
            '{"type":"call_tool","command_name":"agent.fail","args":{}}',
            "I could not complete every step, but the available observation is: the tool failed.",
        ]
    )
    runtime = AgentRuntime(
        llm_client=llm,
        session_runtime=SessionRuntime(registry),
        action_parser=AgentActionParser(["agent.fail"]),
        max_steps=1,
    )

    result = runtime.run("Fail once then summarize", workspace=tmp_path)

    assert result.status == "error"
    assert result.metadata["finalized_after_max_steps"] is True
    assert result.metadata["error_code"] == "tool.failed"
    assert "tool failed" in result.final_message
    assert result.steps[0].observation is not None
    assert result.steps[0].observation.status == "error"
    assert result.steps[-1].action is not None
    assert result.steps[-1].action.type == "finish"
    assert llm.requests[-1].tools == []
