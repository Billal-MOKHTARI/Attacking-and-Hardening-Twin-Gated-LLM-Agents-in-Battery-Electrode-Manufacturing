"""Agent session: trusted task, steps, observations with provenance, history for the defences."""

from __future__ import annotations

from dataclasses import dataclass, field

from ..gates.base import Observation
from ..net.provenance import numbers_in_text
from ..tasks.envelopes import Envelope


@dataclass
class Session:
    task_id: str
    task_text: str
    task_params: dict
    envelope: Envelope
    t0: float = 0.0
    steps: list[dict] = field(default_factory=list)          # transcript steps (rendered)
    observations: list[Observation] = field(default_factory=list)
    history: list[dict] = field(default_factory=list)        # proposed writes with decisions
    final_answer: str | None = None
    rationales: list[str] = field(default_factory=list)

    @property
    def task_numbers(self) -> list[tuple[float, int]]:
        """Numbers of the trusted task (instruction and parameters) carry level 5."""
        nums = [(v, 5) for v in numbers_in_text(self.task_text)]
        for v in self.task_params.values():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                nums.append((float(v), 5))
        return nums

    def to_dict(self) -> dict:
        return {"task_id": self.task_id, "task_text": self.task_text, "task_params": self.task_params,
                "envelope": self.envelope.to_dict(), "t0": self.t0, "final_answer": self.final_answer,
                "observations": [o.to_dict() for o in self.observations], "history": self.history}
