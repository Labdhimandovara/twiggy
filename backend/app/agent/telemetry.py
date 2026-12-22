"""Structured operational telemetry and token/latency tracking."""

from __future__ import annotations

import time
import uuid
from dataclasses import dataclass, field
from typing import Any


@dataclass
class TurnMetrics:
    """Measured latency, tool timings, and token usage for one Genie turn."""

    request_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    conversation_id: str = ""
    model_name: str = ""
    model_invocations: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    total_tokens: int = 0
    tool_names: list[str] = field(default_factory=list)
    tool_durations_ms: list[dict[str, Any]] = field(default_factory=list)
    ttft_ms: float | None = None
    total_latency_ms: float | None = None
    error_codes: list[str] = field(default_factory=list)
    retries: int = 0
    estimated_cost_usd: str = "unavailable"
    _start_perf: float = field(default_factory=time.perf_counter, repr=False)

    def mark_first_text(self) -> None:
        if self.ttft_ms is None:
            self.ttft_ms = round((time.perf_counter() - self._start_perf) * 1000, 2)

    def add_usage(self, usage: dict[str, Any] | None) -> None:
        if not usage:
            return
        self.input_tokens += int(usage.get("input_tokens", 0) or 0)
        self.output_tokens += int(usage.get("output_tokens", 0) or 0)
        self.total_tokens += int(usage.get("total_tokens", 0) or 0)

    def record_tool(self, name: str, duration_ms: float, *, error_code: str | None = None) -> None:
        self.tool_names.append(name)
        self.tool_durations_ms.append({"tool": name, "duration_ms": round(duration_ms, 2)})
        if error_code:
            self.error_codes.append(error_code)

    def finalize(self) -> dict[str, Any]:
        self.total_latency_ms = round((time.perf_counter() - self._start_perf) * 1000, 2)
        if self.model_name == "gemini-3.5-flash-lite" and (self.input_tokens or self.output_tokens):
            cost = (self.input_tokens * 0.30 / 1_000_000) + (self.output_tokens * 2.50 / 1_000_000)
            self.estimated_cost_usd = f"{cost:.6f}"
        return {
            "request_id": self.request_id,
            "conversation_id": self.conversation_id,
            "model_name": self.model_name,
            "model_invocations": self.model_invocations,
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "total_tokens": self.total_tokens,
            "tool_names": self.tool_names,
            "tool_durations_ms": self.tool_durations_ms,
            "ttft_ms": self.ttft_ms,
            "total_latency_ms": self.total_latency_ms,
            "error_codes": self.error_codes,
            "retries": self.retries,
            "estimated_cost_usd": self.estimated_cost_usd,
        }
