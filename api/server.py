"""
FastAPI Backend Server: Integration Hub for n8n, LangGraph Workflow, and GUI
Runs on http://127.0.0.1:8000
"""
import os
import sys
import json
import time
import requests
from pathlib import Path
from typing import Dict, Any, List, Optional
from datetime import datetime
from fastapi import FastAPI, HTTPException, Query, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.config import FASTAPI_HOST, FASTAPI_PORT, LOGS_DIR, N8N_WEBHOOK_URL
from core.models import StudentEnquiry, StaffApprovalAction, EmailDeliveryProof
from core.workflow import execute_enquiry_workflow, apply_staff_approval, CampusHelpdeskState
from core.receipt_verifier import dispatch_email_via_smtp, verify_email_receipt
from core.test_smtp_server import get_inbox_messages, start_smtp_server

app = FastAPI(
    title="Apex University Campus Helpdesk API",
    description="Core backend orchestrating CrewAI, LangGraph, A2A Microservice, and n8n Integration",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Persistent in-memory + file store for active enquiries
ENQUIRIES_REGISTRY: Dict[str, CampusHelpdeskState] = {}
DELIVERY_PROOFS: Dict[str, Optional[Dict[str, Any]]] = {}
N8N_RESUME_URLS: Dict[str, str] = {}
OUTCOMES_LOG_FILE = LOGS_DIR / "n8n_outcomes.jsonl"

def log_n8n_outcome(record: Dict[str, Any]):
    """Append outcome event to JSONL audit log."""
    record["logged_at"] = datetime.now().isoformat()
    with open(OUTCOMES_LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")

def _format_submit_response(
    state: CampusHelpdeskState,
    delivery_proof: Optional[Dict[str, Any]],
    n8n_triggered: bool = False
) -> Dict[str, Any]:
    """Build a uniform response payload for /api/enquiries/submit."""
    return {
        "query_id": state["query_id"],
        "workflow_status": state["workflow_status"],
        "category": state["category"],
        "requires_staff_approval": state["requires_staff_approval"],
        "has_conflict": state["has_conflict"],
        "conflicting_circulars": state["conflicting_circulars"],
        "conflict_summary": state["conflict_summary"],
        "missing_evidence": state["missing_evidence"],
        "citations": state["citations"],
        "final_response": state["final_response"],
        "delivery_proof": delivery_proof,
        "audit_trail": state["audit_trail"],
        "n8n_triggered": n8n_triggered
    }

def _trigger_via_n8n(payload: Dict[str, Any], timeout_seconds: float = 20.0) -> Optional[Dict[str, Any]]:
    """
    Forward an enquiry to the live n8n webhook so every execution is recorded in n8n,
    then wait for n8n's callback to /api/n8n/trigger to populate ENQUIRIES_REGISTRY.
    Returns None if n8n is unreachable or fails so callers can fall back cleanly.
    """
    query_id = payload.get("query_id")
    if not query_id or not N8N_WEBHOOK_URL:
        return None
    try:
        resp = requests.post(N8N_WEBHOOK_URL, json=payload, timeout=5)
        if not (200 <= resp.status_code < 300):
            return None
    except requests.RequestException:
        return None

    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if query_id in ENQUIRIES_REGISTRY:
            state = ENQUIRIES_REGISTRY[query_id]
            # Wait briefly for n8n's Log Initial Outcome / Send+Verify nodes
            if state.get("requires_staff_approval"):
                resume_deadline = min(deadline, time.monotonic() + 2.5)
                while query_id not in N8N_RESUME_URLS and time.monotonic() < resume_deadline:
                    time.sleep(0.1)
            else:
                verify_deadline = min(deadline, time.monotonic() + 5.0)
                while (
                    not (DELIVERY_PROOFS.get(query_id) or {}).get("verified")
                    and time.monotonic() < verify_deadline
                ):
                    time.sleep(0.15)
            return {
                "state": state,
                "delivery_proof": DELIVERY_PROOFS.get(query_id)
            }
        time.sleep(0.2)
    return None

@app.on_event("startup")
def on_startup():
    start_smtp_server()

@app.get("/api/health")
def health_check():
    return {
        "status": "healthy",
        "timestamp": datetime.now().isoformat(),
        "registered_enquiries": len(ENQUIRIES_REGISTRY)
    }

@app.post("/api/enquiries/submit")
def submit_enquiry(enquiry: StudentEnquiry):
    """
    Submit a student enquiry. Routes through the live n8n webhook when available
    so executions appear in n8n, with automatic direct-execution fallback.
    """
    n8n_result = _trigger_via_n8n(enquiry.model_dump())
    if n8n_result is not None:
        return _format_submit_response(
            n8n_result["state"],
            n8n_result["delivery_proof"],
            n8n_triggered=True
        )

    state = execute_enquiry_workflow(
        question=enquiry.question,
        student_name=enquiry.student_name,
        student_id=enquiry.student_id,
        student_email=enquiry.student_email,
        query_id=enquiry.query_id
    )

    # If resolved without conflict, auto-send email and verify receipt
    delivery_proof = None
    if not state.get("requires_staff_approval"):
        send_res = dispatch_email_via_smtp(
            recipient=state["student_email"],
            subject=f"Apex Helpdesk Resolution: [{state['query_id']}] {state['category'].capitalize()} Inquiry",
            body=state["final_response"]
        )
        if send_res.get("sent"):
            proof = verify_email_receipt(state["student_email"], query_id=state["query_id"])
            delivery_proof = proof.model_dump()
            log_n8n_outcome({
                "query_id": state["query_id"],
                "student_email": state["student_email"],
                "status": "RESOLVED_AUTO",
                "email_receipt_verified": proof.verified,
                "message_id": proof.message_id
            })

    DELIVERY_PROOFS[state["query_id"]] = delivery_proof
    ENQUIRIES_REGISTRY[state["query_id"]] = state
    return _format_submit_response(state, delivery_proof, n8n_triggered=False)

@app.get("/api/enquiries")
def list_enquiries(status: Optional[str] = None):
    results = []
    for q_id, state in ENQUIRIES_REGISTRY.items():
        if status and state.get("workflow_status") != status:
            continue
        item = dict(state)
        if q_id in DELIVERY_PROOFS:
            item["delivery_proof"] = DELIVERY_PROOFS[q_id]
        results.append(item)
    return results

@app.get("/api/enquiries/{query_id}")
def get_enquiry(query_id: str):
    if query_id not in ENQUIRIES_REGISTRY:
        raise HTTPException(status_code=404, detail="Enquiry not found")
    item = dict(ENQUIRIES_REGISTRY[query_id])
    if query_id in DELIVERY_PROOFS:
        item["delivery_proof"] = DELIVERY_PROOFS[query_id]
    return item

@app.post("/api/enquiries/{query_id}/approve")
def approve_enquiry(query_id: str, action: StaffApprovalAction, defer_email: bool = Query(default=False)):
    """
    Staff officer approves or overrides an escalated enquiry.
    If the enquiry is paused in an n8n Wait node, resumes n8n first so n8n's
    Apply Staff Decision + Send Email via SMTP + Verify Receipt nodes complete the flow.
    """
    if query_id not in ENQUIRIES_REGISTRY:
        raise HTTPException(status_code=404, detail="Enquiry not found")

    resume_url = N8N_RESUME_URLS.pop(query_id, None) if not defer_email else None
    if resume_url:
        try:
            res = requests.post(resume_url, json=action.model_dump(), timeout=5)
            if 200 <= res.status_code < 300:
                deadline = time.monotonic() + 15.0
                while time.monotonic() < deadline:
                    cur = ENQUIRIES_REGISTRY.get(query_id, {})
                    proof = DELIVERY_PROOFS.get(query_id) or {}
                    if cur.get("workflow_status") == "APPROVED_BY_STAFF" and (
                        proof.get("verified") or time.monotonic() > deadline - 10.0
                    ):
                        if proof.get("verified"):
                            return {
                                "query_id": query_id,
                                "workflow_status": cur["workflow_status"],
                                "approved_by": action.staff_officer_name,
                                "email_sent": True,
                                "delivery_proof": proof,
                                "final_response": cur["final_response"],
                                "audit_trail": cur["audit_trail"],
                                "n8n_resumed": True
                            }
                    time.sleep(0.2)
        except requests.RequestException:
            pass

    state = ENQUIRIES_REGISTRY[query_id]
    updated_state = apply_staff_approval(
        state=state,
        staff_officer_name=action.staff_officer_name,
        staff_decision_notes=action.staff_decision_notes,
        overridden_response=action.overridden_response
    )

    email_subject = f"Apex Helpdesk Resolution (Staff Approved): [{query_id}]"
    send_res: Dict[str, Any] = {"sent": False}
    proof_dict: Optional[Dict[str, Any]] = None

    if not defer_email:
        # Send approved email to test inbox and verify receipt
        send_res = dispatch_email_via_smtp(
            recipient=updated_state["student_email"],
            subject=email_subject,
            body=updated_state["final_response"]
        )
        proof = verify_email_receipt(updated_state["student_email"], query_id=query_id)
        proof_dict = proof.model_dump()
        DELIVERY_PROOFS[query_id] = proof_dict

    ENQUIRIES_REGISTRY[query_id] = updated_state

    log_n8n_outcome({
        "query_id": query_id,
        "student_email": updated_state["student_email"],
        "status": "APPROVED_BY_STAFF",
        "staff_officer": action.staff_officer_name,
        "email_deferred_to_n8n": defer_email,
        "email_receipt_verified": proof_dict.get("verified", False) if proof_dict else None,
        "message_id": proof_dict.get("message_id") if proof_dict else None,
        "receipt_sha256": proof_dict.get("sha256_hash") if proof_dict else None,
    })

    return {
        "query_id": query_id,
        "workflow_status": updated_state["workflow_status"],
        "approved_by": action.staff_officer_name,
        "student_email": updated_state["student_email"],
        "email_subject": email_subject,
        "email_sent": send_res.get("sent", False),
        "delivery_proof": proof_dict,
        "final_response": updated_state["final_response"],
        "audit_trail": updated_state["audit_trail"]
    }

@app.post("/api/n8n/trigger")
def n8n_trigger_endpoint(payload: Dict[str, Any], defer_email: bool = Query(default=False)):
    """
    Direct endpoint for n8n webhook / HTTP node to trigger the helpdesk system.
    """
    question = payload.get("question", "")
    student_name = payload.get("student_name", "Student User")
    student_id = payload.get("student_id", "STU-UNKNOWN")
    student_email = payload.get("student_email", "student.inbox@test.campus.edu")
    query_id = payload.get("query_id") or None
    
    state = execute_enquiry_workflow(
        question=question,
        student_name=student_name,
        student_id=student_id,
        student_email=student_email,
        query_id=query_id
    )

    email_subject = f"Apex Helpdesk Resolution: [{state['query_id']}] {state['category'].capitalize()} Inquiry"
    delivery_proof = None
    if not state.get("requires_staff_approval") and not defer_email:
        send_res = dispatch_email_via_smtp(
            recipient=state["student_email"],
            subject=email_subject,
            body=state["final_response"]
        )
        if send_res.get("sent"):
            proof = verify_email_receipt(state["student_email"], query_id=state["query_id"])
            delivery_proof = proof.model_dump()

    DELIVERY_PROOFS[state["query_id"]] = delivery_proof
    ENQUIRIES_REGISTRY[state["query_id"]] = state

    log_record = {
        "source": "n8n_webhook",
        "query_id": state["query_id"],
        "category": state["category"],
        "question": question,
        "requires_staff_approval": state["requires_staff_approval"],
        "has_conflict": state["has_conflict"],
        "missing_evidence": state["missing_evidence"],
        "status": state["workflow_status"],
        "email_deferred_to_n8n": defer_email,
        "delivery_proof": delivery_proof
    }
    log_n8n_outcome(log_record)

    return {
        "success": True,
        "query_id": state["query_id"],
        "student_email": state["student_email"],
        "email_subject": email_subject,
        "final_response": state["final_response"],
        "state": state,
        "delivery_proof": delivery_proof
    }

@app.post("/api/n8n/log")
def n8n_log_outcome(record: Dict[str, Any]):
    """Dedicated endpoint for n8n to log execution results."""
    if record.get("query_id") and record.get("resume_url"):
        N8N_RESUME_URLS[record["query_id"]] = record["resume_url"]
    log_n8n_outcome(record)
    return {"status": "logged", "timestamp": datetime.now().isoformat()}

@app.get("/api/inbox/messages")
def get_all_inbox_messages():
    """Retrieve all received emails in the test inbox."""
    return get_inbox_messages()

@app.get("/api/inbox/verify/{query_id}")
def verify_inbox_receipt(query_id: str, recipient: Optional[str] = None):
    """
    Verify actual physical receipt of an email for a specific query.
    Fails if the email is not present in the inbox (satisfies 'send-node status alone is insufficient').
    """
    target_recipient = recipient
    if not target_recipient and query_id in ENQUIRIES_REGISTRY:
        target_recipient = ENQUIRIES_REGISTRY[query_id]["student_email"]
    elif not target_recipient:
        target_recipient = ""

    proof = verify_email_receipt(target_recipient, query_id=query_id)
    proof_dict = proof.model_dump()
    if proof.verified and query_id in ENQUIRIES_REGISTRY:
        DELIVERY_PROOFS[query_id] = proof_dict
    return proof_dict

if __name__ == "__main__":
    print(f"Starting Apex Helpdesk API Server on http://{FASTAPI_HOST}:{FASTAPI_PORT}...")
    uvicorn.run(app, host=FASTAPI_HOST, port=FASTAPI_PORT, log_level="info")
