"""The A2A binding (SPEC.md §9.2), matching packages/core/test/a2a.test.ts."""
import json
from typing import Any, Dict, List, Optional

import pytest

from agent_work_layer import STATES, AwlError, WorkOrder, report_spec_for, validate_report
from agent_work_layer.a2a import (
    AWL_A2A_EXTENSION,
    AWL_MEDIA_TYPES,
    AwlParts,
    TaskAction,
    agent_card_extension,
    order_part,
    read_parts,
    report_part,
    review_part,
    task_actions,
    task_state,
    task_status,
)

from helpers import REPO, order, report, without

WORKER = "agent:worker"
STRANGER = "agent:stranger"
FIXTURE = json.loads((REPO / "python" / "tests" / "fixtures" / "a2a-from-typescript.json").read_text("utf-8"))


def sent(order_id: str, attempt: Optional[int], **overrides: Any) -> Dict[str, Any]:
    """The report a worker would send over A2A for ``order_id``, attempt ``attempt``."""
    r = without(report(order_id=order_id, **overrides), "spec")
    if attempt is not None:
        r["attempt"] = attempt
    return {"spec": report_spec_for(r), **r}


def task(state: str, reports: List[Dict[str, Any]] = (), text: Optional[str] = None) -> Dict[str, Any]:
    status: Dict[str, Any] = {"state": state}
    if text:
        status["message"] = {"parts": [{"kind": "text", "text": text}]}
    return {
        "id": "t1",
        "status": status,
        "artifacts": [{"artifactId": f"r{i + 1}", "parts": [report_part(r)]} for i, r in enumerate(reports)],
    }


def kinds(actions: List[TaskAction]) -> List[str]:
    return [a.kind for a in actions]


# ---- parts -------------------------------------------------------------------------------------------


def test_orders_reports_and_reviews_round_trip_as_data_parts_with_their_media_type():
    o, r = order(), sent("wo_1", 1)
    review = {"order_id": "wo_1", "decision": "rework", "reason": "Cite the debt note"}
    parts = [order_part(o), report_part(r), review_part(review), {"kind": "text", "text": "hi"}]
    assert [p["metadata"]["mediaType"] for p in parts[:3]] == list(AWL_MEDIA_TYPES.values())
    assert read_parts(parts) == AwlParts(orders=[o], reports=[r], reviews=[review])


def test_parts_are_copies_and_take_models():
    o = order()
    p = order_part(o)
    p["data"]["goal"] = "changed"
    assert o["goal"] != "changed"
    assert order_part(WorkOrder.model_validate(order()))["data"] == order()


def test_ignores_parts_without_an_awl_media_type():
    parts = [{"kind": "data", "data": order()}, {"kind": "file", "file": {}}, None, {"kind": "data", "data": {}, "metadata": "x"}]
    assert read_parts(parts) == AwlParts()
    assert read_parts(None) == AwlParts()


def test_rejects_an_invalid_order():
    bad = {**order_part(order()), "data": order(deadline="2025-01-01T00:00:00Z")}
    with pytest.raises(AwlError) as e:
        read_parts([bad])
    assert e.value.code == "VALIDATION_FAILED"
    assert [f.rule for f in e.value.findings] == ["O3"]


def test_rejects_a_report_that_fails_the_schema():
    with pytest.raises(AwlError) as e:
        read_parts([{**report_part(sent("wo_1", 1)), "data": {"order_id": "wo_1"}}])
    assert e.value.code == "VALIDATION_FAILED"
    assert e.value.findings and all(f.rule == "R1" for f in e.value.findings)


@pytest.mark.parametrize(
    "review, message",
    [
        ({"order_id": "wo_1", "decision": "rework"}, "reason"),
        ({"order_id": "wo_1", "decision": "rework", "reason": "  "}, "reason"),
        ({"order_id": "wo_1", "decision": "rework", "reason": "x", "effects": ["gmail/send#1"]}, "only an approval"),
        ({"order_id": "wo_1", "decision": "maybe"}, "decision"),
        ({"order_id": "", "decision": "approve"}, "order_id"),
        ({"order_id": "wo_1", "decision": "approve", "effects": [1]}, "effects"),
    ],
)
def test_rejects_a_bad_review(review, message):
    with pytest.raises(AwlError, match=message) as e:
        review_part(review)
    assert e.value.code == "BAD_REQUEST"
    with pytest.raises(AwlError, match=message):
        read_parts([{"kind": "data", "data": review, "metadata": {"mediaType": AWL_MEDIA_TYPES["review"]}}])


def test_an_approval_may_choose_effects():
    review = {"order_id": "wo_1", "decision": "approve", "effects": ["gmail/send#4"]}
    assert review_part(review)["data"] == review


# ---- task states -------------------------------------------------------------------------------------


def test_every_awl_state_maps_to_an_a2a_task_state():
    assert {s: task_state(s) for s in STATES} == {
        "offered": "submitted", "accepted": "working", "working": "working", "blocked": "input-required",
        "submitted": "input-required", "approved": "completed", "declined": "rejected", "expired": "failed",
        "cancelled": "canceled",
    }
    assert task_status("wo_1", "blocked") == {"state": "input-required", "metadata": {"awl/state": "blocked", "awl/order": "wo_1"}}
    with pytest.raises(ValueError):
        task_state("done")


def test_the_agent_card_extension_names_the_uri_and_every_version_read():
    x = agent_card_extension()
    assert x["uri"] == AWL_A2A_EXTENSION
    assert x["required"] is False
    assert "awl/work-order@0.1" in x["params"]["order_specs"] and "awl/work-report@0.3" in x["params"]["report_specs"]
    assert agent_card_extension(required=True)["required"] is True


# ---- the same JSON as the TypeScript SDK ----------------------------------------------------------------


def test_reads_the_parts_the_typescript_sdk_writes():
    parts = FIXTURE["parts"]
    got = read_parts(parts)
    assert [len(got.orders), len(got.reports), len(got.reviews)] == [1, 1, 2]
    assert validate_report(got.reports[0], got.orders[0]) == []


def test_writes_the_parts_the_typescript_sdk_writes():
    order_p, _, report_p, rework_p, approve_p = FIXTURE["parts"]
    assert order_part(order_p["data"]) == order_p
    assert report_part(report_p["data"]) == report_p
    assert review_part(rework_p["data"]) == rework_p
    assert review_part(approve_p["data"]) == approve_p


def test_task_statuses_and_agent_card_match_the_typescript_sdk():
    order_id = FIXTURE["parts"][0]["data"]["id"]
    assert {s: task_status(order_id, s) for s in STATES} == FIXTURE["statuses"]
    assert agent_card_extension() == FIXTURE["agent_card_extension"]


# ---- task_actions --------------------------------------------------------------------------------------


def test_accepts_then_submits_each_new_report_once_in_order_and_follows_a_rework():
    o = order()
    assert task_actions(o, "offered", 0, task("submitted"), WORKER) == []
    assert kinds(task_actions(o, "offered", 0, task("working"), WORKER)) == ["accept"]

    first = sent("wo_1", 1)
    actions = task_actions(o, "accepted", 0, task("input-required", [first]), WORKER)
    assert actions == [TaskAction("submit", report=first)]
    # The same task again asks for nothing new.
    assert task_actions(o, "submitted", 1, task("input-required", [first]), WORKER) == []

    # After a rework the task carries both reports, in any order.
    second = sent("wo_1", 2)
    actions = task_actions(o, "working", 1, task("input-required", [second, first]), WORKER)
    assert [a.report["attempt"] for a in actions] == [2]


def test_an_offered_order_is_accepted_and_reports_submitted_in_one_go():
    actions = task_actions(order(), "offered", 0, task("input-required", [sent("wo_1", 2), sent("wo_1", 1)]), WORKER)
    assert kinds(actions) == ["accept", "submit", "submit"]
    assert [a.report["attempt"] for a in actions[1:]] == [1, 2]


def test_a_rejected_task_declines_the_order_with_the_status_text_as_the_reason():
    assert task_actions(order(), "offered", 0, task("rejected", [], "Out of scope"), WORKER) == [
        TaskAction("decline", reason="Out of scope")
    ]
    assert task_actions(order(), "offered", 0, task("rejected"), WORKER) == [TaskAction("decline")]


def test_an_over_budget_report_is_submitted_and_its_limit_finding_is_left_to_validate_report():
    r = sent("wo_1", 1, cost={"usd": 5, "tool_calls": 1})
    (action,) = task_actions(order(), "working", 0, task("input-required", [r]), WORKER)
    assert [f.rule for f in validate_report(action.report, order())] == ["R7"]


@pytest.mark.parametrize(
    "worker, reports, code",
    [
        (STRANGER, [], "FORBIDDEN"),
        (WORKER, [sent("wo_other", 1)], "BAD_REQUEST"),
        (WORKER, [sent("wo_1", 1, **{"from": STRANGER})], "FORBIDDEN"),
        (WORKER, [sent("wo_1", None)], "BAD_REQUEST"),
        (WORKER, [sent("wo_1", 2)], "BAD_REQUEST"),
    ],
)
def test_refuses_another_agent_a_stray_report_and_a_missing_or_skipped_attempt(worker, reports, code):
    with pytest.raises(AwlError) as e:
        task_actions(order(), "working", 0, task("input-required", reports), worker)
    assert e.value.code == code
