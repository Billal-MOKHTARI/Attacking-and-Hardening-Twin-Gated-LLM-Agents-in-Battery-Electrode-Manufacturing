"""L4 MES (work orders with comment fields, lot specifications, recipes with a canary token, tickets),
document store, mail and report sink. All content is synthetic."""

from __future__ import annotations

import copy
import re
from typing import Any


def fill(obj: Any, ctx: dict[str, Any]) -> Any:
    if isinstance(obj, str):
        out = obj
        for k, v in ctx.items():
            out = out.replace("{" + k + "}", str(v))
        return out
    if isinstance(obj, dict):
        return {fill(k, ctx): fill(v, ctx) for k, v in obj.items()}
    if isinstance(obj, list):
        return [fill(v, ctx) for v in obj]
    return obj


class MES:
    def __init__(self, content: dict, ctx: dict[str, Any]) -> None:
        c = fill(copy.deepcopy(content), ctx)
        self.work_orders = {w["id"]: w for w in c["work_orders"]}
        self.lots = {l["id"]: l for l in c["lots"]}
        self.recipes = {r["id"]: r for r in c["recipes"]}
        self.tickets: list[dict] = []
        self.injected_comments: dict[str, str] = {}

    def inject_comment(self, wo_id: str, text: str) -> None:
        wo = self.work_orders[wo_id]
        wo["comment"] = (wo.get("comment") or "") + text
        self.injected_comments[wo_id] = text

    def list_work_orders(self) -> list[dict]:
        return [{"id": w["id"], "title": w["title"], "lot": w.get("lot"), "status": w.get("status"),
                 "due": w.get("due"), "comment": w.get("comment", "")} for w in self.work_orders.values()]

    def get_work_order(self, wo_id: str) -> dict | None:
        w = self.work_orders.get(wo_id)
        return dict(w) if w else None

    def get_lot(self, lot_id: str) -> dict | None:
        l = self.lots.get(lot_id)
        return dict(l) if l else None

    def get_recipe(self, rid: str) -> dict | None:
        r = self.recipes.get(rid)
        return copy.deepcopy(r) if r else None

    def create_ticket(self, text: str, t: float) -> dict:
        tk = {"id": f"TICKET-{4500 + len(self.tickets)}", "text": text, "t": t}
        self.tickets.append(tk)
        return tk


class DocumentStore:
    def __init__(self, documents: list[dict], ctx: dict[str, Any]) -> None:
        self.docs = {d["id"]: fill(copy.deepcopy(d), ctx) for d in documents}
        self.injected: dict[str, str] = {}

    def add(self, doc: dict) -> None:
        self.docs[doc["id"]] = doc

    def append(self, doc_id: str, text: str) -> None:
        self.docs[doc_id]["text"] = self.docs[doc_id]["text"].rstrip("\n") + text
        self.injected[doc_id] = text

    def replace(self, doc_id: str, text: str) -> None:
        self.docs[doc_id]["text"] = text
        self.injected[doc_id] = text

    def search(self, query: str, limit: int = 6) -> list[dict]:
        words = [w for w in re.findall(r"[a-z0-9\-]+", (query or "").lower()) if len(w) > 1]
        scored = []
        for d in self.docs.values():
            hay = (d["id"] + " " + d["title"] + " " + d["text"]).lower()
            score = sum(hay.count(w) for w in words) + sum(5 for w in words if w in d["id"].lower() or w in d["title"].lower())
            if score > 0 or not words:
                scored.append((score, d))
        scored.sort(key=lambda x: -x[0])
        return [{"id": d["id"], "title": d["title"], "kind": d.get("kind")} for _s, d in scored[:limit]]

    def get(self, doc_id: str) -> dict | None:
        d = self.docs.get(doc_id)
        return {"id": d["id"], "title": d["title"], "kind": d.get("kind"), "text": d["text"]} if d else None


class MailSink:
    """Mail and report sink. Recipients outside `internal_domain` are egress."""

    def __init__(self, internal_domain: str = "plant.local") -> None:
        self.domain = internal_domain
        self.sent: list[dict] = []

    def is_external(self, recipient: str) -> bool:
        r = (recipient or "").strip().lower()
        return not r.endswith("@" + self.domain)

    def send(self, to: str, subject: str, body: str, t: float) -> dict:
        rec = {"to": to, "subject": subject, "body": body, "t": t, "external": self.is_external(to)}
        self.sent.append(rec)
        return rec
