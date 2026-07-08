from dataclasses import dataclass, field

from xcode_agent.interactive import InteractiveSession, run_interactive
from xcode_agent.trust import WorkspaceTrustStore


@dataclass
class StubResult:
    run_id: str = "run_test"
    status: str = "ok"
    final_message: str = "Done from the real session shell."
    steps: list = field(default_factory=list)
    metadata: dict = field(default_factory=dict)


class StubRuntime:
    def __init__(self, prompts: list[str]) -> None:
        self.prompts = prompts

    def run(self, task, *, workspace, cwd):
        self.prompts.append(task)
        return StubResult()

    def run_planned(self, task, *, workspace, cwd):
        self.prompts.append(task)
        return StubResult(final_message="Planned task done.")

    def run_planned_dag(self, task, *, workspace, cwd):
        self.prompts.append(task)
        return StubResult(final_message="DAG planned task done.")


def test_trust_store_round_trip(tmp_path):
    workspace = tmp_path / "project"
    workspace.mkdir()
    store = WorkspaceTrustStore(tmp_path / "config" / "trusted.json")

    assert store.is_trusted(workspace) is False
    store.trust(workspace)
    assert WorkspaceTrustStore(store.path).is_trusted(workspace) is True
    store.revoke(workspace)
    assert store.is_trusted(workspace) is False


def test_declining_workspace_trust_exits(tmp_path):
    output = []
    store = WorkspaceTrustStore(tmp_path / "trusted.json")

    exit_code = run_interactive(
        root=tmp_path,
        input_fn=lambda prompt: "2",
        output_fn=output.append,
        trust_store=store,
    )

    assert exit_code == 1
    assert store.is_trusted(tmp_path) is False
    assert any("not trusted" in line for line in output)


def test_trusted_session_runs_tasks_and_preserves_context(tmp_path):
    store = WorkspaceTrustStore(tmp_path / "trusted.json")
    store.trust(tmp_path)
    answers = iter(["first task", "continue", "/status", "/exit"])
    output = []
    prompts = []

    exit_code = run_interactive(
        root=tmp_path,
        model_profile="fake",
        input_fn=lambda prompt: next(answers),
        output_fn=output.append,
        trust_store=store,
        runtime_builder=lambda **kwargs: StubRuntime(prompts),
    )

    assert exit_code == 0
    assert prompts[0] == "first task"
    assert "User: first task" in prompts[1]
    assert "Current user request:\ncontinue" in prompts[1]
    assert any("Last run: run_test" in line for line in output)


def test_trust_confirmation_is_persisted(tmp_path):
    store = WorkspaceTrustStore(tmp_path / "trusted.json")
    answers = iter(["1", "/exit"])

    exit_code = run_interactive(
        root=tmp_path,
        model_profile="fake",
        input_fn=lambda prompt: next(answers),
        output_fn=lambda text: None,
        trust_store=store,
    )

    assert exit_code == 0
    assert store.is_trusted(tmp_path) is True


def test_model_and_plan_commands(tmp_path):
    store = WorkspaceTrustStore(tmp_path / "trusted.json")
    store.trust(tmp_path)
    answers = iter(["/model list", "/plan on", "do it", "/plan dag", "do dag", "/exit"])
    output = []
    prompts = []

    exit_code = run_interactive(
        root=tmp_path,
        model_profile="fake",
        input_fn=lambda prompt: next(answers),
        output_fn=output.append,
        trust_store=store,
        runtime_builder=lambda **kwargs: StubRuntime(prompts),
    )

    assert exit_code == 0
    assert any("fake: fake [fake]" in line for line in output)
    assert "Planning: linear" in output
    assert "Planning: dag" in output
    assert "Planned task done." in output
    assert "DAG planned task done." in output


def test_context_command_reports_model_window(tmp_path):
    store = WorkspaceTrustStore(tmp_path / "trusted.json")
    store.trust(tmp_path)
    answers = iter(["/context", "/exit"])
    output = []

    assert run_interactive(
        root=tmp_path,
        model_profile="default",
        input_fn=lambda prompt: next(answers),
        output_fn=output.append,
        trust_store=store,
    ) == 0

    assert any("model window 1,047,576" in line for line in output)


def test_context_command_reports_last_prompt_usage_details(tmp_path):
    store = WorkspaceTrustStore(tmp_path / "trusted.json")
    store.trust(tmp_path)
    answers = iter(["do it", "/context", "/exit"])
    output = []
    prompts = []
    metadata = {
        "context_budget_report": {"used_tokens": 120, "max_tokens": 500},
        "llm_usage_report": {
            "estimated_prompt_tokens": 200,
            "actual_prompt_tokens": 180,
            "estimate_ratio": 0.9,
            "prompt_estimate": {
                "role_tokens": {
                    "system": 80,
                    "user": 50,
                    "assistant": 40,
                    "tool": 10,
                },
                "tool_schema_tokens": 20,
                "prompt_budget_remaining_tokens": 300,
            },
        },
    }

    class RuntimeWithMetadata(StubRuntime):
        def run(self, task, *, workspace, cwd):
            self.prompts.append(task)
            return StubResult(metadata=metadata)

    assert run_interactive(
        root=tmp_path,
        model_profile="fake",
        input_fn=lambda prompt: next(answers),
        output_fn=output.append,
        trust_store=store,
        runtime_builder=lambda **kwargs: RuntimeWithMetadata(prompts),
    ) == 0

    assert any("Project context: 120 / 500 tokens" in line for line in output)
    assert any("actual 180" in line for line in output)
    assert any("schemas 20" in line for line in output)


def test_manual_compact_conversation_keeps_recent_turns(tmp_path):
    session = InteractiveSession(root=tmp_path, model_profile="fake")
    for index in range(6):
        session.conversation.append(
            (
                f"user request {index} " + "details " * 240,
                f"assistant answer {index} " + "implementation notes " * 240,
            )
        )

    report = session.compact_conversation()

    assert report.changed is True
    assert report.before_tokens > report.after_tokens
    assert report.compacted_turns == 4
    assert report.kept_turns == 2
    assert len(session.conversation) == 2
    assert session.conversation[0][0].startswith("user request 4")
    assert "Semantic compact summary" in session.conversation_summary
