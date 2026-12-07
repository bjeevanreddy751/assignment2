"""
Unit tests for LangGraph State Machine, CrewAI Agents, and Routing.
"""
import pytest
from core.workflow import execute_enquiry_workflow, apply_staff_approval

def test_workflow_unambiguous_resolution():
    state = execute_enquiry_workflow(
        question="What is the overdue fee per day for books borrowed from the central library?"
    )
    assert state["workflow_status"] == "RESOLVED"
    assert state["requires_staff_approval"] is False
    assert state["has_conflict"] is False
    assert len(state["citations"]) > 0
    assert state["reviewer_verdict"].get("crewai_executed") is True
    assert len(state["enquiry_notes"]) > 0
    assert "LIB/MAN/2024/04" in state["final_response"] or "library" in state["final_response"].lower()

def test_workflow_conflicting_circular_escalation():
    state = execute_enquiry_workflow(
        question="Can I pay INR 500 for attendance condonation if my attendance is 68%?"
    )
    assert state["workflow_status"] == "AWAITING_STAFF_APPROVAL"
    assert state["requires_staff_approval"] is True
    assert state["has_conflict"] is True
    assert len(state["conflicting_circulars"]) >= 2

def test_workflow_missing_evidence_escalation():
    state = execute_enquiry_workflow(
        question="What is the refund policy for mid-semester voluntary course drop?"
    )
    assert state["workflow_status"] == "AWAITING_STAFF_APPROVAL"
    assert state["requires_staff_approval"] is True
    assert state["missing_evidence"] is True

def test_workflow_staff_approval_transition():
    # 1. Trigger escalated state
    state = execute_enquiry_workflow(
        question="Can I pay INR 500 for attendance condonation if my attendance is 68%?"
    )
    assert state["workflow_status"] == "AWAITING_STAFF_APPROVAL"

    # 2. Staff approves
    updated = apply_staff_approval(
        state=state,
        staff_officer_name="Dean of Academics",
        staff_decision_notes="Approved provisionally under transitional waiver."
    )
    assert updated["workflow_status"] == "APPROVED_BY_STAFF"
    assert updated["requires_staff_approval"] is False
    assert "Dean of Academics" in updated["final_response"]
