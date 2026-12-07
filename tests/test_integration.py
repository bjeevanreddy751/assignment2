"""
Integration tests: FastAPI backend, n8n triggers, SMTP dispatch, and receipt verification.
"""
import json
from pathlib import Path
import pytest
import requests
from fastapi.testclient import TestClient

from api.server import app
from core.test_smtp_server import start_smtp_server
from core.receipt_verifier import dispatch_email_via_smtp, verify_email_receipt

API_URL = "http://127.0.0.1:8000"


def _post(path: str, json_payload: dict):
    try:
        return requests.post(f"{API_URL}{path}", json=json_payload, timeout=20)
    except requests.RequestException:
        with TestClient(app) as client:
            return client.post(path, json=json_payload)


def _get(path: str):
    try:
        return requests.get(f"{API_URL}{path}", timeout=10)
    except requests.RequestException:
        with TestClient(app) as client:
            return client.get(path)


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
    resp = _post("/api/n8n/trigger", payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["success"] is True
    assert data["state"]["category"] == "examinations"
    assert data["state"]["workflow_status"] == "RESOLVED"
    assert data["delivery_proof"] is not None
    assert data["delivery_proof"]["verified"] is True


def test_n8n_deferred_email_requires_real_inbox_receipt():
    start_smtp_server()
    payload = {
        "query_id": "ENQ-N8NDEFER1",
        "question": "What is the borrowing duration and quota for undergraduate students in the library?",
        "student_name": "Bonnie Bennett",
        "student_id": "STU-1002",
        "student_email": "bonnie.bennett@test.campus.edu",
    }
    resp = _post("/api/n8n/trigger?defer_email=true", payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["delivery_proof"] is None

    # Before SMTP delivery, verification must return verified=False
    pre_verify = _get("/api/inbox/verify/ENQ-N8NDEFER1").json()
    assert pre_verify["verified"] is False

    # Simulate n8n SMTP Email Send node delivering to 127.0.0.1:1025
    send_res = dispatch_email_via_smtp(
        recipient=data["student_email"],
        subject=data["email_subject"],
        body=data["final_response"],
    )
    assert send_res["sent"] is True

    # After SMTP delivery, physical verification must succeed
    post_verify = _get("/api/inbox/verify/ENQ-N8NDEFER1").json()
    assert post_verify["verified"] is True
    assert len(post_verify["sha256_hash"]) == 64


def test_n8n_workflow_contains_smtp_send_and_receipt_gate():
    wf_path = Path(__file__).resolve().parent.parent / "n8n" / "campus_helpdesk_workflow.json"
    wf = json.loads(wf_path.read_text(encoding="utf-8"))
    node_types = {node["name"]: node["type"] for node in wf["nodes"]}
    assert node_types.get("Send Email via SMTP") == "n8n-nodes-base.emailSend"
    assert node_types.get("Verify Inbox Physical Receipt") == "n8n-nodes-base.httpRequest"
    assert node_types.get("Confirm Receipt Verified") == "n8n-nodes-base.if"
