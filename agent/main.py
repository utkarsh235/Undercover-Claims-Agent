"""What the UnderCover agents share: the backend, the model and step reporting."""

import json
import os
from functools import cache
from typing import Any

import httpx
from dotenv import load_dotenv
from langchain.agents.middleware import ModelRetryMiddleware
from langchain_core.messages import AIMessage, AnyMessage, ToolMessage
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

load_dotenv()

BACKEND_URL = os.getenv("UNDERCOVER_BACKEND_URL", "http://127.0.0.1:8000")
BACKEND_TIMEOUT = 30
OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MODEL = "deepseek/deepseek-v4.1-flash"
MODEL_TIMEOUT = 120
MAX_OUTPUT_TOKENS = 8192
MAX_RETRIES = 2
RETRY_DELAY = 1.0


@cache
def backend() -> httpx.Client:
    """Return the client for the UnderCover backend, shared to reuse connections."""
    return httpx.Client(base_url=BACKEND_URL, timeout=BACKEND_TIMEOUT)


def request(
    method: str, path: str, body: dict[str, Any] | None = None
) -> httpx.Response:
    """Send one request to the backend."""
    return backend().request(method, path, json=body)


def model() -> ChatOpenAI:
    """Return the model named in MODEL_NAME, or DeepSeek V4.1 Flash by default."""
    key = os.getenv("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("OPENROUTER_API_KEY is not set: add it to .env")
    name = os.getenv("MODEL_NAME")
    return ChatOpenAI(
        model=name or DEFAULT_MODEL,
        base_url=OPENROUTER_BASE_URL,
        api_key=SecretStr(key),
        reasoning_effort=None if name else "low",
        timeout=MODEL_TIMEOUT,
        max_completion_tokens=MAX_OUTPUT_TOKENS,
        max_retries=0,
    )


def retry_model_calls() -> ModelRetryMiddleware:
    """Retry a failed model call with backoff: the one place model calls retry."""
    return ModelRetryMiddleware(
        max_retries=MAX_RETRIES, initial_delay=RETRY_DELAY, on_failure="error"
    )


def instructions(name: str) -> str:
    """Fetch one agent's instructions from the backend: "queue" or "claim"."""
    response = request("GET", "/api/agent/instructions")
    response.raise_for_status()
    return response.json()[name]


def add_step(claim_id: str, thread_id: str, kind: str, content: str) -> None:
    """Report one step of the agent's work to the backend."""
    body = {"thread_id": thread_id, "kind": kind, "content": content}
    request("POST", f"/api/claims/{claim_id}/steps", body).raise_for_status()


def steps_of(message: AnyMessage) -> list[tuple[str, str]]:
    """Describe a message from the run as steps: (kind, content).

    A tool reply that carries a section's name as its artifact is a section the
    agent read, and becomes a `read` step headed by that name.
    """
    if isinstance(message, ToolMessage):
        if message.artifact:
            return [("read", f"{message.artifact}\n\n{message.text}")]
        return [("tool_result", f"{message.name}: {message.text}")]
    steps = []
    if isinstance(message, AIMessage):
        if message.text:
            steps.append(("message", message.text))
        for call in message.tool_calls:
            args = json.dumps(call["args"], ensure_ascii=False)
            steps.append(("tool_call", f"{call['name']} {args}"))
    return steps
