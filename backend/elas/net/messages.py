"""Network messages (Section 8): id, send time, source, destination, protocol, service, payload,
security mode, integrity tag, route, labels."""

from __future__ import annotations

import hashlib
import hmac
import itertools
from dataclasses import dataclass, field
from typing import Any

from ..core.hashing import canonical_json

_counter = itertools.count(1)


@dataclass
class Message:
    src: str
    dst: str
    protocol: str
    service: str
    payload: Any
    t_send: float
    id: int = field(default_factory=lambda: next(_counter))
    security: str = "None"
    tag: str | None = None
    route: list[str] = field(default_factory=list)
    labels: dict[str, Any] = field(default_factory=dict)
    link_id: str | None = None
    kind: str = "periodic"  # periodic | request | response | write | event
    t_deliver: float | None = None

    def summary(self) -> dict:
        return {"id": self.id, "src": self.src, "dst": self.dst, "protocol": self.protocol, "service": self.service,
                "security": self.security, "link": self.link_id, "kind": self.kind, "t": self.t_send,
                "route": self.route, "labels": self.labels}


def integrity_tag(key: bytes, msg: Message) -> str:
    body = canonical_json({"src": msg.src, "dst": msg.dst, "service": msg.service, "payload": msg.payload,
                           "t": round(msg.t_send, 6), "id": msg.id})
    return hmac.new(key, body.encode("utf-8"), hashlib.sha256).hexdigest()[:32]
