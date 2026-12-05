"""
FastAPI Backend Server: Integration Hub for n8n, LangGraph Workflow, and GUI
Runs on http://127.0.0.1:8000
"""
import os
import sys
import json
from pathlib import Path
from typing import Dict, Any, List, Optional
from datetime import datetime
from fastapi import FastAPI, HTTPException, Query, BackgroundTasks
from fastapi.middleware.cors import CORSMiddleware
import uvicorn

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from core.config import FASTAPI_HOST, FASTAPI_PORT, LOGS_DIR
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
OUTCOMES_LOG_FILE = LOGS_DIR / "n8n_outcomes.jsonl"

def log_n8n_outcome(record: Dict[str, Any]):
    """Append outcome event to JSONL audit log."""
    record["logged_at"] = datetime.now().isoformat()
    with open(OUTCOMES_LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(record) + "\n")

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
    Submit a student enquiry and execute the LangGraph workflow.
    """
    state = execute_enquiry_workflow(
        question=enquiry.question,
        student_name=enquiry.student_name,
        student_id=enquiry.student_id,
        student_email=enquiry.student_email,
        query_id=enquiry.query_id
    )
    ENQUIRIES_REGISTRY[state["query_id"]] = state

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
        "audit_trail": state["audit_trail"]
    }

@app.get("/api/enquiries")
def list_enquiries(status: Optional[str] = None):
    results = list(ENQUIRIES_REGISTRY.values())
    if status:
        results = [r for r in results if r.get("workflow_status") == status]
    return results

@app.get("/api/enquiries/{query_id}")
def get_enquiry(query_id: str):
    if query_id not in ENQUIRIES_REGISTRY:
        raise HTTPException(status_code=404, detail="Enquiry not found")
    return ENQUIRIES_REGISTRY[query_id]

@app.post("/api/enquiries/{query_id}/approve")
def approve_enquiry(query_id: str, action: StaffApprovalAction):
    """
    Staff officer approves or overrides an escalated enquiry.
    Transitions status to APPROVED_BY_STAFF and automatically dispatches email with receipt verification.
    """
    if query_id not in ENQUIRIES_REGISTRY:
        raise HTTPException(status_code=404, detail="Enquiry not found")

    state = ENQUIRIES_REGISTRY[query_id]
    updated_state = apply_staff_approval(
        state=state,
        staff_officer_name=action.staff_officer_name,
        staff_decision_notes=action.staff_decision_notes,
        overridden_response=action.overridden_response
    )
    ENQUIRIES_REGISTRY[query_id] = updated_state

    # Send approved email to test inbox and verify receipt
    send_res = dispatch_email_via_smtp(
        recipient=updated_state["student_email"],
        subject=f"Apex Helpdesk Resolution (Staff Approved): [{query_id}]",
        body=updated_state["final_response"]
    )
    
    proof = verify_email_receipt(updated_state["student_email"], query_id=query_id)
    
    log_n8n_outcome({
        "query_id": query_id,
        "student_email": updated_state["student_email"],
        "status": "APPROVED_BY_STAFF",
        "staff_officer": action.staff_officer_name,
        "email_receipt_verified": proof.verified,
        "message_id": proof.message_id,
        "receipt_sha256": proof.sha256_hash
    })

    return {
        "query_id": query_id,
        "workflow_status": updated_state["workflow_status"],
        "approved_by": action.staff_officer_name,
        "email_sent": send_res.get("sent", False),
        "delivery_proof": proof.model_dump(),
        "final_response": updated_state["final_response"],
        "audit_trail": updated_state["audit_trail"]
    }

@app.post("/api/n8n/trigger")
def n8n_trigger_endpoint(payload: Dict[str, Any]):
    """
    Direct endpoint for n8n webhook / HTTP node to trigger the helpdesk system.
    """
    question = payload.get("question", "")
    student_name = payload.get("student_name", "Student User")
    student_id = payload.get("student_id", "STU-UNKNOWN")
    student_email = payload.get("student_email", "student.inbox@test.campus.edu")
    
    state = execute_enquiry_workflow(
        question=question,
        student_name=student_name,
        student_id=student_id,
        student_email=student_email
    )
    ENQUIRIES_REGISTRY[state["query_id"]] = state

    # Record outcome in audit log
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

    log_record = {
        "source": "n8n_webhook",
        "query_id": state["query_id"],
        "category": state["category"],
        "question": question,
        "requires_staff_approval": state["requires_staff_approval"],
        "has_conflict": state["has_conflict"],
        "missing_evidence": state["missing_evidence"],
        "status": state["workflow_status"],
        "delivery_proof": delivery_proof
    }
    log_n8n_outcome(log_record)

    return {
        "success": True,
        "state": state,
        "delivery_proof": delivery_proof
    }

@app.post("/api/n8n/log")
def n8n_log_outcome(record: Dict[str, Any]):
    """Dedicated endpoint for n8n to log execution results."""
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
    return proof.model_dump()

if __name__ == "__main__":
    print(f"Starting Apex Helpdesk API Server on http://{FASTAPI_HOST}:{FASTAPI_PORT}...")
    uvicorn.run(app, host=FASTAPI_HOST, port=FASTAPI_PORT, log_level="info")
