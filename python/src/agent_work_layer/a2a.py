"""The A2A binding (SPEC.md §9.2): Work Orders, Work Reports and reviews as A2A data parts, AWL states
as A2A task states, and the actions a worker's A2A task asks of the manager's desk.

No A2A SDK: parts and tasks are A2A v0.3's JSON as plain dicts, so this works with any A2A
implementation. It matches ``agent-work-layer/a2a`` in the TypeScript SDK, except that this package
has no desk: :func:`task_actions` returns what to apply instead of applying it.
"""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Mapping, Optional, Sequence

from .errors import AwlError
from .validate import ORDER_SPECS, REPORT_SPECS, _plain, _report_shape, _schema_findings, validate_order

#: The URI an agent lists in its Agent Card's ``capabilities.extensions``, and a message in its ``extensions``.
AWL_A2A_EXTENSION = "https://github.com/probita-ai/agent-work-layer/blob/main/SPEC.md#92-a2a"

#: Media types of the AWL data parts, carried in each part's ``metadata.mediaType``.
AWL_MEDIA_TYPES: Mapping[str, str] = {
    "order": "application/vnd.awl.work-order+json",
    "report": "application/vnd.awl.work-report+json",
    "review": "application/vnd.awl.review+json",
}

#: The order lifecycle states (SPEC.md §6).
STATES = ("offered", "accepted", "working", "blocked", "submitted", "approved", "declined", "expired", "cancelled")

State = Literal["offered", "accepted", "working", "blocked", "submitted", "approved", "declined", "expired", "cancelled"]
A2ATaskState = Literal[
    "submitted", "working", "input-required", "completed", "canceled", "failed", "rejected", "auth-required", "unknown"
]

_TASK_STATE: Mapping[str, str] = {
    "offered": "submitted",
    "accepted": "working",
    "working": "working",
    "blocked": "input-required",
    "submitted": "input-required",
    "approved": "completed",
    "declined": "rejected",
    "expired": "failed",
    "cancelled": "canceled",
}


def _part(data: Any, media_type: str) -> Dict[str, Any]:
    return {"kind": "data", "data": copy.deepcopy(_plain(data)), "metadata": {"mediaType": media_type}}


def order_part(order: Any) -> Dict[str, Any]:
    """A Work Order (a dict or a :class:`WorkOrder`) as an A2A data part."""
    return _part(order, AWL_MEDIA_TYPES["order"])


def report_part(report: Any) -> Dict[str, Any]:
    """A Work Report (a dict or a :class:`WorkReport`) as an A2A data part."""
    return _part(report, AWL_MEDIA_TYPES["report"])


def review_part(review: Mapping[str, Any]) -> Dict[str, Any]:
    """A review as an A2A data part. Raises ``AwlError("BAD_REQUEST")`` when it is not a valid review."""
    check_review(review)
    return _part(dict(review), AWL_MEDIA_TYPES["review"])


def check_review(review: Any) -> None:
    """Raises ``AwlError("BAD_REQUEST")`` unless ``review`` is a valid review: ``order_id``, ``decision``
    ``"approve"`` or ``"rework"``, a ``reason`` for a rework, and ``effects`` only on an approval (§4.6)."""
    ok = (
        isinstance(review, Mapping)
        and isinstance(review.get("order_id"), str)
        and bool(review["order_id"])
        and review.get("decision") in ("approve", "rework")
        and (review.get("reason") is None or isinstance(review["reason"], str))
        and (
            review.get("effects") is None
            or (isinstance(review["effects"], list) and all(isinstance(e, str) for e in review["effects"]))
        )
    )
    if not ok:
        raise AwlError("BAD_REQUEST", "a review needs order_id, decision approve or rework, and optional reason and effects")
    if review["decision"] == "rework" and not (review.get("reason") or "").strip():
        raise AwlError("BAD_REQUEST", "rework needs a reason the worker can act on")
    if review["decision"] == "rework" and review.get("effects") is not None:
        raise AwlError("BAD_REQUEST", "only an approval can choose effects")


@dataclass
class AwlParts:
    """The AWL documents found in a message's or artifact's parts."""

    orders: List[Dict[str, Any]] = field(default_factory=list)
    reports: List[Dict[str, Any]] = field(default_factory=list)
    reviews: List[Dict[str, Any]] = field(default_factory=list)


def read_parts(parts: Optional[Sequence[Any]]) -> AwlParts:
    """Reads the AWL data parts among ``parts``, by ``metadata.mediaType``; other parts are ignored.

    An order must pass the order checks, and a report the Work Report schema (R1); a report's other
    checks need its order (:func:`validate_report`). Raises ``AwlError("VALIDATION_FAILED")`` with the
    findings, or ``AwlError("BAD_REQUEST")`` for a bad review.
    """
    out = AwlParts()
    for p in parts or ():
        if not isinstance(p, Mapping) or p.get("kind") != "data":
            continue
        metadata = p.get("metadata")
        media_type = metadata.get("mediaType") if isinstance(metadata, Mapping) else None
        data = p.get("data")
        if media_type == AWL_MEDIA_TYPES["order"]:
            findings = validate_order(data)
            if findings:
                raise AwlError("VALIDATION_FAILED", "work order part rejected", findings)
            out.orders.append(data)
        elif media_type == AWL_MEDIA_TYPES["report"]:
            findings = _schema_findings("R1", _report_shape.iter_errors(data))
            if findings:
                raise AwlError("VALIDATION_FAILED", "work report part rejected", findings)
            out.reports.append(data)
        elif media_type == AWL_MEDIA_TYPES["review"]:
            check_review(data)
            out.reviews.append(data)
    return out


def task_state(state: str) -> str:
    """The A2A task state for an AWL state (§9.2). ``blocked`` and ``submitted`` both need the manager, so
    both are ``input-required``; the status's ``metadata["awl/state"]`` tells them apart."""
    try:
        return _TASK_STATE[state]
    except KeyError:
        raise ValueError(f"unknown AWL state {state!r}") from None


def task_status(order_id: str, state: str) -> Dict[str, Any]:
    """The A2A task status for an order in ``state``, with the AWL state and order id in its metadata."""
    return {"state": task_state(state), "metadata": {"awl/state": state, "awl/order": order_id}}


def agent_card_extension(required: bool = False) -> Dict[str, Any]:
    """The entry for an Agent Card's ``capabilities.extensions``, saying which AWL versions the agent reads."""
    return {
        "uri": AWL_A2A_EXTENSION,
        "description": "Takes Work Orders and returns Work Reports with evidence (Agent Work Layer).",
        "required": required,
        "params": {"order_specs": list(ORDER_SPECS), "report_specs": list(REPORT_SPECS)},
    }


@dataclass(frozen=True)
class TaskAction:
    """One worker action a task asks of the desk: ``accept``; ``decline``, with the status text as
    ``reason``; or ``submit``, with the ``report`` as sent (check it with :func:`validate_report`)."""

    kind: Literal["accept", "decline", "submit"]
    reason: Optional[str] = None
    report: Optional[Dict[str, Any]] = None


def task_actions(order: Any, state: str, attempts: int, task: Mapping[str, Any], worker: str) -> List[TaskAction]:
    """The worker actions a worker's A2A task asks of the manager's desk (§9.2), in the order to apply them.

    ``state`` is the order's AWL state on the desk, and ``attempts`` the number of reports the desk holds.
    A ``rejected`` task declines an offered order and any later state accepts it; then each Work Report in
    the task's artifacts that the desk does not have yet (by ``attempt``, which each report MUST carry) is
    submitted, in order. Seeing the same task twice asks for nothing new.

    The caller MUST have authenticated the A2A peer as ``worker``, the order's ``to``: the desk takes these
    actions on its word. Raises ``AwlError`` with ``FORBIDDEN`` for another agent or a report from someone
    else, and ``BAD_REQUEST`` for a report for another order, without an ``attempt`` or skipping one.
    """
    order = _plain(order)
    order_id = order["id"]
    if worker != order["to"]:
        raise AwlError("FORBIDDEN", f'"{worker}" is not the worker of order "{order_id}"')
    status = task.get("status") or {}
    task_st = status.get("state")
    actions: List[TaskAction] = []
    if state == "offered":
        if task_st == "rejected":
            return [TaskAction("decline", reason=_text_of((status.get("message") or {}).get("parts")))]
        if task_st in (None, "submitted", "unknown", "auth-required"):
            return []
        actions.append(TaskAction("accept"))

    reports = [r for a in task.get("artifacts") or () for r in read_parts(a.get("parts")).reports]
    for r in reports:
        if not isinstance(r.get("attempt"), int):
            raise AwlError("BAD_REQUEST", "a report sent over A2A must carry its attempt")
    held = attempts
    for r in sorted(reports, key=lambda r: r["attempt"]):
        if r["attempt"] <= held:
            continue
        if r["attempt"] != held + 1:
            raise AwlError("BAD_REQUEST", f"the task's next report is attempt {r['attempt']}; the desk expects {held + 1}")
        if r["order_id"] != order_id:
            raise AwlError("BAD_REQUEST", f'the task carries a report for "{r["order_id"]}", not "{order_id}"')
        if r["from"] != worker:
            raise AwlError("FORBIDDEN", f'the report is from "{r["from"]}", not "{worker}"')
        actions.append(TaskAction("submit", report=r))
        held += 1
    return actions


def _text_of(parts: Any) -> Optional[str]:
    texts = [p["text"] for p in parts or () if isinstance(p, Mapping) and p.get("kind") == "text"]
    return "\n".join(texts) or None
