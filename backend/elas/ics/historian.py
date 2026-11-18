"""L3 historian (1 Hz ring buffers, mirrored to the DMZ for get_trend)."""

from __future__ import annotations

from collections import defaultdict, deque


def _deque3600() -> deque:
    return deque(maxlen=3600)


class Historian:
    def __init__(self, horizon_s: int = 3600) -> None:
        self.data: dict[str, deque] = defaultdict(_deque3600)

    def record(self, values: dict, t: float) -> None:
        for k, v in values.items():
            if isinstance(v, (int, float)) and not isinstance(v, bool):
                self.data[k].append((t, float(v)))

    def trend(self, tag: str, minutes: float, t_now: float, step_s: float = 30.0) -> list[tuple[float, float]]:
        buf = self.data.get(tag)
        if not buf:
            return []
        t0 = t_now - minutes * 60.0
        out = []
        next_t = None
        for (t, v) in buf:
            if t < t0:
                continue
            if next_t is None or t >= next_t:
                out.append((t, v))
                next_t = t + step_s
        return out

    def tags(self) -> list[str]:
        return sorted(self.data)
