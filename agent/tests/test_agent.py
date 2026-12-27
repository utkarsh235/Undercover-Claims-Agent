import pytest
from langchain_core.messages import AIMessage, ToolMessage

from agent import main


def test_tool_call_arguments_keep_their_characters():
    message = AIMessage(
        content="",
        tool_calls=[
            {"name": "record_decision", "args": {"reason": "plan\u2019s"}, "id": "1"}
        ],
    )
    assert main.steps_of(message) == [
        ("tool_call", 'record_decision {"reason": "plan\u2019s"}')
    ]


def test_a_message_with_text_and_a_tool_call_gives_two_steps():
    message = AIMessage(
        content="Checking the policy.",
        tool_calls=[{"name": "get_policy", "args": {"policy_id": "P"}, "id": "1"}],
    )
    assert main.steps_of(message) == [
        ("message", "Checking the policy."),
        ("tool_call", 'get_policy {"policy_id": "P"}'),
    ]


def test_a_tool_reply_with_a_section_name_is_a_read_step():
    text = "## 9. Repeat claims\n\nBefore deciding..."
    name = "Claims manual, 9. Repeat claims"
    message = ToolMessage(
        content=text, name="read_section", tool_call_id="1", artifact=name
    )
    assert main.steps_of(message) == [("read", f"{name}\n\n{text}")]


def test_model_name(monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key")
    monkeypatch.delenv("MODEL_NAME", raising=False)
    default = main.model()
    assert default.model_name == "deepseek/deepseek-v4.1-flash"
    assert default.reasoning_effort == "low"
    assert default.request_timeout == main.MODEL_TIMEOUT
    assert default.max_tokens == main.MAX_OUTPUT_TOKENS
    monkeypatch.setenv("MODEL_NAME", "openrouter/free")
    override = main.model()
    assert override.model_name == "openrouter/free"
    assert override.reasoning_effort is None


def test_a_missing_key_says_what_to_do(monkeypatch):
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="OPENROUTER_API_KEY is not set"):
        main.model()
