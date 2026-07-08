# Agent Action 模式说明：为什么保留 JSON fallback

本文说明 `xcode-agent` 当前为什么同时支持两种 Agent 动作模式：

1. 原生 `tool_calls` 模式
2. 纯文本 JSON action 模式

结论先说在前面：**现在不建议删除纯文本 JSON action 模式。**

更合理的定位是：

```text
原生 tool_calls = 正式主路径
纯文本 JSON action = legacy / fallback / debug path
自然语言 finish = 只用于最终总结兜底
```

## 背景问题

早期 AgentRuntime 只支持一种模型输出格式：模型必须把下一步动作写成一段 JSON 文本。

例如：

```json
{
  "type": "call_tool",
  "command_name": "workspace.info",
  "args": {
    "root": "."
  }
}
```

或者：

```json
{
  "type": "finish",
  "final_message": "Workspace inspected."
}
```

这种模式对 fake 模型、单元测试、手工调试很方便，但真实模型不一定会这么输出。

以 DeepSeek 这类 OpenAI-compatible 模型为例，它更倾向于返回原生工具调用：

```json
{
  "content": null,
  "tool_calls": [
    {
      "id": "call_00_abc",
      "type": "function",
      "function": {
        "name": "workspace__info",
        "arguments": "{\"root\":\".\"}"
      }
    }
  ]
}
```

旧逻辑只看 `message.content`，然后把它交给 `AgentActionParser` 解析。

当 `content` 是空字符串、自然语言、或者 `null` 时，就会报：

```text
LLM output must be valid JSON
```

这就是“真实模型不按纯 JSON 输出，导致 Agent 解析失败”的根因。

## 当前修法

现在 AgentRuntime 采用双轨解析：

```text
1. 如果模型返回 tool_calls，优先走原生 tool_calls 路径
2. 如果没有 tool_calls，再尝试解析纯文本 JSON action
3. 如果启用了 native tools 且模型返回自然语言，则视为 finish
```

对应代码位于 `src/xcode_agent/agent/runtime.py`：

```python
def _action_from_response(self, response) -> AgentAction:
    if response.tool_calls:
        tool_call = response.tool_calls[0]
        return self._action_from_tool_call(tool_call)
    try:
        return self.action_parser.parse(response.content)
    except AgentActionParseError:
        if response.metadata.get("native_tool_calls") and response.content.strip():
            return AgentAction.finish(
                response.content.strip(),
                rationale=(
                    "OpenAI-compatible response returned natural language "
                    "with no tool calls."
                ),
                metadata={"response_id": response.response_id, "native_finish": True},
            )
        raise
```

这段逻辑的关键点是：**原生 tool_calls 优先，但旧 JSON parser 没有删。**

## tool_calls 是怎么接进来的

### 1. LLMRequest 支持 tools

在 `src/xcode_agent/llm/messages.py` 中，`LLMRequest` 增加了 `tools` 字段：

```python
@dataclass(frozen=True)
class LLMRequest:
    request_id: str
    messages: list[LLMMessage]
    model: str | None = None
    temperature: float = 0.0
    max_output_tokens: int | None = None
    tools: list[dict[str, Any]] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
```

这让 AgentRuntime 可以把可用工具告诉真实模型。

### 2. LLMResponse 支持 tool_calls

同一个文件里增加了 `LLMToolCall` 和 `LLMResponse.tool_calls`：

```python
@dataclass(frozen=True)
class LLMToolCall:
    tool_call_id: str
    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    raw_arguments: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class LLMResponse:
    response_id: str
    content: str
    model: str | None = None
    usage: dict[str, Any] = field(default_factory=dict)
    tool_calls: list[LLMToolCall] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
```

这样一次模型响应不再只有文本，也可以携带结构化工具调用。

### 3. OpenAI-compatible 客户端发送 tools

在 `src/xcode_agent/llm/openai_compatible.py` 中，构造请求 payload 时会带上 tools：

```python
def _build_payload(self, request: LLMRequest) -> dict[str, Any]:
    model = request.model or self.profile.model
    payload: dict[str, Any] = {
        "model": model,
        "messages": [message.to_dict() for message in request.messages],
        "temperature": self.profile.temperature,
    }
    if request.max_output_tokens is not None:
        payload["max_tokens"] = request.max_output_tokens
    if request.tools:
        payload["tools"] = request.tools
    return payload
```

这一步很重要。没有 `tools`，真实模型不知道自己可以调用哪些函数。

### 4. OpenAI-compatible 客户端解析 tool_calls

响应回来后，客户端会解析 `message.tool_calls`：

```python
def _parse_tool_calls(self, message: dict[str, Any]) -> list[LLMToolCall]:
    raw_tool_calls = message.get("tool_calls") or []
    if not isinstance(raw_tool_calls, list):
        raise LLMResponseError(
            "OpenAI-compatible tool_calls must be a list.",
            error_code="llm.invalid_response",
        )
    tool_calls: list[LLMToolCall] = []
    for index, raw_tool_call in enumerate(raw_tool_calls):
        function = raw_tool_call.get("function") or {}
        name = function.get("name")
        raw_arguments = function.get("arguments") or "{}"
        metadata = {"index": index}
        try:
            parsed_arguments = json.loads(raw_arguments) if raw_arguments.strip() else {}
        except json.JSONDecodeError as exc:
            parsed_arguments = {}
            metadata = {"argument_parse_error": str(exc), "index": index}
        tool_calls.append(
            LLMToolCall(
                tool_call_id=str(raw_tool_call.get("id") or f"toolcall_{index}"),
                name=name,
                arguments=parsed_arguments,
                raw_arguments=raw_arguments,
                metadata=metadata,
            )
        )
    return tool_calls
```

真实模型返回的工具调用会被统一转换成内部的 `LLMToolCall`。部分兼容服务
如果直接返回对象形式的 `arguments`，客户端也会把它规范化成 JSON 字符串；
其他错误不会直接炸掉响应，而是记录 `argument_parse_error` 交给 Runtime 处理。

## Tool Schema 和本地校验

每个 `Command` 自己声明 `input_schema` 和 `output_schema`。AgentRuntime 直接使用
同一份 `input_schema` 生成模型可见的 function schema，不再维护第二套参数表。

```python
class RunPytestCommand(Command):
    input_schema = {
        "type": "object",
        "properties": {
            "paths": {"type": "array", "items": {"type": "string"}},
        },
        "additionalProperties": False,
    }
```

`SessionRuntime` 在权限判断和命令执行前会再次校验参数。模型侧 schema 是调用说明，
本地校验才是可信执行边界。没有 `input_schema` 的命令不会暴露给真实模型。

## 命令名为什么要映射

Agent 内部命令名使用点号：

```text
workspace.info
run.pytest
run.ruff
```

但 OpenAI-compatible function name 更适合使用普通标识符。

所以当前使用双下划线做映射：

```python
def _tool_name_for_command(self, command_name: str) -> str:
    return command_name.replace(".", "__")

def _command_name_for_tool_call(self, tool_name: str) -> str:
    return tool_name.replace("__", ".")
```

也就是：

```text
workspace.info  <->  workspace__info
run.pytest      <->  run__pytest
run.ruff        <->  run__ruff
```

这样外部模型可以使用合法 function name，内部 runtime 仍然使用已有命令体系。

## tool_call 如何变成 AgentAction

真实模型返回的 tool call 会被转成内部 `AgentAction.call_tool`：

```python
def _action_from_tool_call(self, tool_call: LLMToolCall) -> AgentAction:
    if tool_call.metadata.get("argument_parse_error"):
        return AgentAction.call_tool(
            command_name,
            {},
            metadata={
                "invalid_tool_call": True,
                "error_code": "agent.invalid_tool_arguments",
            },
        )
    command_name = self._command_name_for_tool_call(tool_call.name)
    if command_name not in self.action_parser.allowed_commands:
        return AgentAction.call_tool(
            command_name,
            tool_call.arguments,
            rationale="Model returned an unsupported OpenAI-compatible tool_call.",
            metadata={
                "tool_call_id": tool_call.tool_call_id,
                "tool_name": tool_call.name,
                "raw_arguments": tool_call.raw_arguments,
                "native_tool_call": True,
                "invalid_tool_call": True,
                "error_code": "agent.tool_not_allowed",
            },
        )
    return AgentAction.call_tool(
        command_name,
        tool_call.arguments,
        rationale="Model returned an OpenAI-compatible tool_call.",
        metadata={
            "tool_call_id": tool_call.tool_call_id,
            "tool_name": tool_call.name,
            "raw_arguments": tool_call.raw_arguments,
            "native_tool_call": True,
        },
    )
```

非法参数会形成带 `retryable: true` 的 Tool Result 并回传模型，而不是终止整个
Agent Run。一次响应包含多个 `tool_calls` 时，它们会在剩余步数预算内依次执行，
并按各自的 `tool_call_id` 完整回传。

这里有两个细节：

1. 如果工具名合法，就进入正常工具执行流程。
2. 如果模型幻觉了不允许的工具，比如 `FileSearch`，不会直接把整个 run 判定为解析失败，而是记录成一次可恢复的工具错误。

## 为什么不建议现在删除 JSON action 模式

### 1. fake 模型和测试依赖它

大量单元测试仍然使用纯 JSON action，例如：

```python
llm = FakeLLMClient([
    '{"type":"finish","final_message":"Done."}'
])
```

这种写法非常轻量，适合测试 AgentRuntime 的核心状态机。

如果立即删除 JSON action 模式，就要把这些测试全部改成 `LLMResponse(tool_calls=[...])` 或完整 OpenAI response mock，测试会变重很多。

### 2. 有些模型或代理不支持 tool_calls

并不是所有 OpenAI-compatible 服务都完整支持 `tools/tool_calls`。

有些本地模型、轻量模型、代理网关，只能稳定输出文本。

保留 JSON fallback 可以让系统继续兼容这类模型：

```json
{
  "type": "call_tool",
  "command_name": "run.pytest",
  "args": {
    "paths": ["tests"]
  }
}
```

### 3. 手工调试更简单

当我们只想验证 parser、runtime、checkpoint、permission pipeline 时，手写一段 JSON 比构造完整 tool_call 响应更直接。

例如：

```powershell
py -3.13 -m xcode_agent.cli agent run "Inspect" `
  --root . `
  --model fake `
  --fake-response '{ "type": "finish", "final_message": "Done." }'
```

这种调试路径在开发早期很有用。

### 4. fallback 本身不影响主路径

当前解析顺序是：

```text
tool_calls 优先
纯文本 JSON 其次
自然语言 finish 最后兜底
```

所以保留 JSON parser 不会影响 DeepSeek 这类真实模型的主路径。

真实模型只要返回 `tool_calls`，就不会走 JSON parser。

## 如果未来要删除，建议分阶段

不建议现在直接删，但可以逐步弱化。

建议路线：

### 阶段 1：标注为 legacy

在文档和代码注释里明确：

```text
Text JSON action is a legacy fallback path.
Native tool_calls are the preferred model integration path.
```

### 阶段 2：让 FakeLLMClient 支持 native tool_calls 测试写法

例如：

```python
tool_call = LLMToolCall(
    tool_call_id="call_1",
    name="workspace__info",
    arguments={},
    raw_arguments="{}",
)
llm = FakeLLMClient([
    LLMResponse.from_text("", tool_calls=[tool_call])
])
```

### 阶段 3：迁移关键测试到 native tool_calls

优先迁移这些测试：

- Agent 执行工具
- 工具结果回传
- unsupported tool_call
- reasoning_content 回放
- max_steps finalization

### 阶段 4：增加配置开关

可以增加类似配置：

```toml
[agent]
allow_legacy_json_actions = true
```

默认先保持 `true`。

等真实模型路径稳定后，再考虑切成：

```toml
[agent]
allow_legacy_json_actions = false
```

### 阶段 5：最终删除 parser fallback

只有在这些条件都满足后才建议删除：

1. fake 模型测试已迁移到 native tool_calls。
2. 主要真实模型都稳定支持 tools/tool_calls。
3. 用户不再依赖手写 JSON action 调试。
4. 文档和 CLI 示例已全部更新。

## 推荐结论

当前最佳方案不是删除旧模式，而是明确主次：

```text
Native tool_calls:
  正式模型接入主路径，适合 DeepSeek、OpenAI-compatible API。

Text JSON action:
  legacy fallback，适合 fake 模型、旧测试和手工调试。

Natural language finish:
  最终总结兜底，避免模型已经完成任务却没有输出 JSON。
```

因此，短期建议：

- 保留纯文本 JSON action。
- 不再把它作为推荐真实模型协议。
- 文档中标记为 fallback。
- 新功能优先围绕 native tool_calls 设计。

注意：JSON fallback 本身不能兼容完全不接受 `tools` 请求字段的服务。此类服务会在
HTTP 请求阶段失败，必须通过 provider 能力配置决定是否发送 tools。

长期建议：

- 等 fake 测试和模型适配都迁移完成后，再考虑删除。
