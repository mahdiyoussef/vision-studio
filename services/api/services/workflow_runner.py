"""Hash-aware resumable workflow runner for dataset, training, and evaluation pipelines."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable


def canonical_step_hash(step_name: str, params: dict[str, Any], upstream_hashes: list[str]) -> str:
    payload = json.dumps(
        {"step": step_name, "params": params, "upstream": upstream_hashes},
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


@dataclass
class StepSpec:
    name: str
    params: dict[str, Any]
    fn: Callable[[dict[str, Any]], dict[str, Any]]
    writes: list[str] = field(default_factory=list)


class WorkflowRunner:
    """Executes ordered steps, reusing cached outputs when input+parameter hashes match."""

    def __init__(self, state_path: Path | None = None):
        self.state_path = state_path
        self._state: dict[str, dict[str, Any]] = {}
        if state_path and state_path.exists():
            self._state = json.loads(state_path.read_text(encoding="utf-8"))

    def _save(self) -> None:
        if self.state_path:
            self.state_path.parent.mkdir(parents=True, exist_ok=True)
            self.state_path.write_text(json.dumps(self._state, indent=2, sort_keys=True), encoding="utf-8")

    def preview(self, steps: list[StepSpec]) -> list[dict[str, Any]]:
        """Preview which steps will reuse cache vs execute, and what writes they perform."""
        plan = []
        upstream_hashes: list[str] = []
        invalidated = False
        for step in steps:
            step_hash = canonical_step_hash(step.name, step.params, upstream_hashes)
            cached = self._state.get(step.name)
            reusable = (not invalidated) and cached is not None and cached.get("hash") == step_hash
            if not reusable:
                invalidated = True
            plan.append({
                "step": step.name,
                "hash": step_hash,
                "action": "reuse" if reusable else "execute",
                "writes": step.writes,
            })
            upstream_hashes.append(step_hash)
        return plan

    def run(self, steps: list[StepSpec], *, dry_run: bool = False) -> dict[str, Any]:
        if dry_run:
            return {"dry_run": True, "steps": self.preview(steps), "outputs": {}}

        outputs: dict[str, Any] = {}
        step_reports = []
        upstream_hashes: list[str] = []
        invalidated = False

        for step in steps:
            step_hash = canonical_step_hash(step.name, step.params, upstream_hashes)
            cached = self._state.get(step.name)
            if (not invalidated) and cached is not None and cached.get("hash") == step_hash:
                outputs[step.name] = cached["output"]
                step_reports.append({"step": step.name, "hash": step_hash, "status": "reused"})
            else:
                invalidated = True
                result = step.fn(outputs)
                self._state[step.name] = {"hash": step_hash, "output": result}
                outputs[step.name] = result
                step_reports.append({"step": step.name, "hash": step_hash, "status": "executed"})
                self._save()
            upstream_hashes.append(step_hash)

        return {"dry_run": False, "steps": step_reports, "outputs": outputs}
