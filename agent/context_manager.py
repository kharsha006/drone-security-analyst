"""Conversation memory: message history plus the last query filters, for follow-ups."""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Protocol

from .time_parser import TimeRange


@dataclass(frozen=True)
class QueryFilters:
    intent: str | None = None
    classes: tuple[str, ...] | None = None
    location: str | None = None
    time_range: TimeRange | None = None


class ConversationStore(Protocol):
    def load(self, conversation_id: str) -> list[dict]: ...
    def append(self, conversation_id: str, role: str, content: str) -> None: ...


class InMemoryStore:
    def __init__(self):
        self._d: dict[str, list[dict]] = {}
    def load(self, cid): return list(self._d.get(cid, []))
    def append(self, cid, role, content): self._d.setdefault(cid, []).append({"role": role, "content": content})


class ConversationContext:
    def __init__(self, conversation_id: str, store: ConversationStore | None = None):
        self.conversation_id = conversation_id
        self.store = store or InMemoryStore()
        self.messages: list[dict] = self.store.load(conversation_id)
        self.last: QueryFilters | None = None

    def add(self, role: str, content: str) -> None:
        if role not in ("user", "assistant"):
            raise ValueError("role must be 'user' or 'assistant'")
        self.messages.append({"role": role, "content": content})
        self.store.append(self.conversation_id, role, content)

    def history(self, n: int = 10) -> list[dict]:
        return list(self.messages[-n:])

    def remember(self, f: QueryFilters) -> None:
        self.last = f

    def fill_from_last(self, f: QueryFilters) -> QueryFilters:
        if self.last is None:
            return f
        return replace(f, intent=f.intent or self.last.intent,
                       classes=f.classes or self.last.classes,
                       location=f.location or self.last.location,
                       time_range=f.time_range or self.last.time_range)
