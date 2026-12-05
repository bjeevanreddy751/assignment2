"""
Integration tests: FastAPI backend, n8n triggers, SMTP dispatch, and receipt verification.
"""
import pytest
import requests
from core.test_smtp_server import start_smtp_server
from core.receipt_verifier import dispatch_email_via_smtp, verify_email_receipt

API_URL = "http://127.0.0.1:8000"

def test_smtp_send_and_receipt_verification():
    start_smtp_server()
    res = dispatch_email_via_smtp(
        recipient="tester@campus.edu",
        subject="Integration Test Query ENQ-INT99 Resolution",
        body="Resolution content for ENQ-INT99 with [attendance_rules_2024.md | REG/ACAD/2024/01 | Section 1]"
    )
    assert res["sent"] is True

    # Verify physical receipt in inbox
    proof = verify_email_receipt("tester@campus.edu", query_id="ENQ-INT99")
    assert proof.verified is True
    assert proof.recipient == "tester@campus.edu"
    assert len(proof.sha256_hash) == 64
    assert len(proof.citations_verified) > 0

def test_n8n_trigger_and_logging_endpoints():
    payload = {
        "question": "What are the rules regarding examination hall tickets?",
        "student_name": "John Doe",
        "student_id": "STU-1001",
        "student_email": "john.doe@test.campus.edu"
    }
    resp = requests.post(f"{API_URL}/api/n8n/trigger", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["state"]["category"] == "examinations"
    assert data["state"]["workflow_status"] == "RESOLVED"
    assert data["delivery_proof"] is not None
    assert data["delivery_proof"]["verified"] is True
