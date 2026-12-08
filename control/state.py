"""Controller workflow state for ChaosTwin dashboard integration."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any


@dataclass
class ControllerState:
    """Tracks the current status and artifacts of the healing workflow."""

    phase: str = "idle"
    status: str = "idle"
    running: bool = False
    started_at: str | None = None
    completed_at: str | None = None
    shadow_root: str | None = None
    target_url: str | None = None
    target_file: str | None = None
    allowed_function: str | None = None
    backup_file: str | None = None
    thresholds: dict[str, float] = field(default_factory=dict)
    baseline_report: dict[str, Any] | None = None
    baseline_metrics: dict[str, float] | None = None
    anomaly_detected: bool | None = None
    anomaly_reasons: list[str] = field(default_factory=list)
    patch_applied: bool = False
    patch_diff: str | None = None
    patch_message: str | None = None
    repair_mode: str = "runtime_fault"
    repair_source: str | None = None
    fault_status: str = "unknown"
    repair_action: str | None = None
    llm_diagnosis: str | None = None
    llm_model: str | None = None
    llm_error: str | None = None
    gate_results: dict[str, Any] | None = None
    post_repair_report: dict[str, Any] | None = None
    post_repair_metrics: dict[str, float] | None = None
    verification: dict[str, Any] | None = None
    error: str | None = None
    history: list[dict[str, str]] = field(default_factory=list)

    def reset_for_run(
        self,
        shadow_root: str,
        target_url: str,
        target_file: str,
        allowed_function: str,
        max_p95_ms: float,
        max_error_rate: float,
        repair_mode: str = "runtime_fault",
    ) -> None:
        """Reset transient fields at the start of a workflow run."""
        now = datetime.now().isoformat()
        self.phase = "baseline_load_test"
        self.status = "running"
        self.running = True
        self.started_at = now
        self.completed_at = None
        self.shadow_root = shadow_root
        self.target_url = target_url
        self.target_file = target_file
        self.allowed_function = allowed_function
        self.backup_file = None
        self.thresholds = {
            "max_p95_ms": max_p95_ms,
            "max_error_rate": max_error_rate,
        }
        self.baseline_report = None
        self.baseline_metrics = None
        self.anomaly_detected = None
        self.anomaly_reasons = []
        self.patch_applied = False
        self.patch_diff = None
        self.patch_message = None
        self.repair_mode = repair_mode
        self.repair_source = None
        self.repair_action = None
        self.llm_diagnosis = None
        self.llm_model = None
        self.llm_error = None
        self.gate_results = None
        self.post_repair_report = None
        self.post_repair_metrics = None
        self.verification = None
        self.error = None
        self.history = [{"phase": "baseline_load_test", "timestamp": now}]

    def set_phase(self, phase: str, status: str | None = None) -> None:
        """Update the current workflow phase and record a timestamped entry."""
        self.phase = phase
        if status is not None:
            self.status = status
        self.history.append(
            {"phase": phase, "timestamp": datetime.now().isoformat()}
        )

    def finish(self, phase: str, status: str, error: str | None = None) -> None:
        """Mark the workflow run as finished."""
        self.running = False
        self.completed_at = datetime.now().isoformat()
        self.error = error
        self.set_phase(phase, status=status)

    def to_dict(self) -> dict[str, Any]:
        """Serialize controller state for API and dashboard responses."""
        return asdict(self)


_controller_state = ControllerState()


def get_state() -> ControllerState:
    """Return the singleton controller state instance."""
    return _controller_state
