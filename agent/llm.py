"""LLM client interface + LangChain adapter. The agent works without any LLM (see fallback)."""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Protocol

logger = logging.getLogger(__name__)


class LLMUnavailableError(RuntimeError):
    pass


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    args: dict


@dataclass(frozen=True)
class LLMReply:
    text: str
    tool_calls: tuple[ToolCall, ...] = ()


class LLMClient(Protocol):
    def complete(self, messages: list[dict], tools: list[dict]) -> LLMReply: ...


class LangChainLLMClient:
    """Adapter over a LangChain chat model (init_chat_model + bind_tools). Needs `langchain`
    and the provider package, e.g. langchain-openai / langchain-anthropic."""

    def __init__(self, provider: str, model: str, api_key: str | None = None, temperature: float = 0.0):
        try:
            from langchain.chat_models import init_chat_model
        except ImportError as exc:
            raise LLMUnavailableError("langchain is not installed") from exc
        kwargs = {"model_provider": provider, "temperature": temperature}
        if api_key:
            kwargs["api_key"] = api_key
        try:
            self._model = init_chat_model(model, **kwargs)
        except Exception as exc:
            raise LLMUnavailableError(f"could not initialise chat model: {exc}") from exc

    def complete(self, messages: list[dict], tools: list[dict]) -> LLMReply:
        try:
            from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
            lc = []
            for m in messages:
                r = m["role"]
                if r == "system": lc.append(SystemMessage(m["content"]))
                elif r == "user": lc.append(HumanMessage(m["content"]))
                elif r == "assistant":
                    lc.append(AIMessage(m["content"], tool_calls=[
                        {"id": c["id"], "name": c["name"], "args": c["args"]} for c in m.get("tool_calls", [])]))
                elif r == "tool":
                    lc.append(ToolMessage(m["content"], tool_call_id=m["tool_call_id"]))
            resp = self._model.bind_tools(tools).invoke(lc)
        except Exception as exc:  # network, auth, quota, provider errors
            raise LLMUnavailableError(f"{type(exc).__name__}: {exc}") from exc
        content = resp.content
        if isinstance(content, list):
            content = "".join(b.get("text", "") if isinstance(b, dict) else str(b) for b in content)
        calls = tuple(ToolCall(c.get("id") or f"call_{i}", c["name"], c.get("args") or {})
                      for i, c in enumerate(getattr(resp, "tool_calls", None) or []))
        return LLMReply(content or "", calls)


def build_llm_client(provider: str, api_key: str, model: str = "") -> LLMClient | None:
    """Return a client if configured and constructible, else None (-> offline fallback)."""
    if not provider or provider.lower() == "none" or not api_key:
        return None
    try:
        return LangChainLLMClient(provider, model or "", api_key)
    except LLMUnavailableError as exc:
        logger.warning("LLM disabled: %s", exc)
        return None
