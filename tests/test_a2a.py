"""
Unit tests for A2A Protocol, Specialist microservice, and conflict detection.
"""
import pytest
from a2a.a2a_client import a2a_client
from a2a.protocol_schema import A2AMessageEnvelope

def test_a2a_service_discovery():
    assert a2a_client.ensure_service_running(), "Specialist microservice failed to start"
    card = a2a_client.get_agent_card()
    assert card is not None
    assert card.name == "apex-policy-specialist"
    assert card.protocol_version == "a2a-v1"
    assert card.pid > 0

def test_a2a_attendance_conflict_detection():
    evidence = [
        {"doc_name": "attendance_rules_2024.md", "doc_ref": "REG/ACAD/2024/01", "section": "Section 2"},
        {"doc_name": "attendance_circular_revision_2025.md", "doc_ref": "CIRCULAR NO. REG/2025/ATT-04", "section": "Section 1"}
    ]
    resp = a2a_client.consult_specialist(
        query="Can 67% attendance be condoned on medical grounds?",
        category="attendance",
        retrieved_evidence=evidence
    )
    assert resp.status == "SUCCESS"
    assert resp.conflict_report.has_conflict is True
    assert len(resp.conflict_report.conflicting_circulars) >= 2
    assert resp.specialist_pid > 0

def test_a2a_fee_waiver_conflict_detection():
    evidence = [
        {"doc_name": "fee_structure_and_payment_policy.md", "doc_ref": "FIN/POL/2024/03", "section": "Section 2"},
        {"doc_name": "fee_circular_late_waiver_conflicting.md", "doc_ref": "CIRCULAR NO. FIN/2025/EX-02", "section": "Section 2"}
    ]
    resp = a2a_client.consult_specialist(
        query="Is there a late fee for fees paid on January 25, 2025?",
        category="fees",
        retrieved_evidence=evidence
    )
    assert resp.status == "SUCCESS"
    assert resp.conflict_report.has_conflict is True

def test_a2a_missing_evidence_detection():
    evidence = [
        {"doc_name": "fee_structure_and_payment_policy.md", "doc_ref": "FIN/POL/2024/03", "section": "Section 4"}
    ]
    resp = a2a_client.consult_specialist(
        query="What percentage of tuition is refunded for mid-semester voluntary withdrawal in semester 5?",
        category="fees",
        retrieved_evidence=evidence
    )
    assert resp.status == "SUCCESS"
    assert resp.missing_evidence is True
    assert "mid-semester" in resp.missing_evidence_details.lower()
