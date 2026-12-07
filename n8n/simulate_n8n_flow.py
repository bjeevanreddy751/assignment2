"""
Automated n8n Integration Simulator
Simulates:
1. n8n receiving a student enquiry via webhook
2. Triggering the LangGraph application via HTTP POST /api/n8n/trigger
3. Logging outcome via POST /api/n8n/log
4. Handling Staff Approval escalation for conflicting circulars
5. Sending real email to the test inbox over SMTP
6. Running the Email Receipt Verifier to guarantee physical delivery (verifying send-only status is insufficient)
"""
import sys
import time
import requests
import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

API_URL = "http://127.0.0.1:8000"

def simulate_flow(
    question: str,
    student_name: str = "Elena Gilbert",
    student_email: str = "elena.gilbert@test.campus.edu",
    student_id: str = "STU-2025-4421"
):
    print("=" * 70)
    print(f"▶ [n8n Webhook Trigger] Receiving student enquiry from {student_name}...")
    print(f"  Inquiry: '{question}'")
    print("=" * 70)

    # 1. Trigger Application (routes through live n8n webhook when n8n is online)
    trigger_payload = {
        "question": question,
        "student_name": student_name,
        "student_id": student_id,
        "student_email": student_email
    }
    
    resp = requests.post(f"{API_URL}/api/enquiries/submit", json=trigger_payload, timeout=30)
    if resp.status_code != 200:
        print(f"❌ Failed to trigger application: {resp.text}")
        return False

    data = resp.json()
    n8n_triggered = data.get("n8n_triggered", False)
    query_id = data["query_id"]
    category = data["category"]
    status = data["workflow_status"]
    needs_approval = data["requires_staff_approval"]
    has_conflict = data["has_conflict"]
    missing_evidence = data["missing_evidence"]

    mode_label = "Live n8n Webhook" if n8n_triggered else "Direct Backend Fallback"
    print(f"\n✔ [n8n Step 2 - App Triggered ({mode_label})] Query ID: {query_id}")
    print(f"  Category: {category}")
    print(f"  Initial Workflow Status: {status}")
    print(f"  Conflicting Circulars Detected: {has_conflict}")
    print(f"  Missing Evidence Flag: {missing_evidence}")
    print(f"  Requires Staff Approval: {needs_approval}")

    if has_conflict:
        print("\n⚠️ [n8n Step 2.1 - Conflict Flagged in Circulars]:")
        for circ in data.get("conflicting_circulars", []):
            print(f"    • {circ}")

    # 2. Log initial outcome (when running without live n8n node logging)
    if not n8n_triggered:
        log_payload = {
            "event": "ENQUIRY_EVALUATED",
            "query_id": query_id,
            "status": status,
            "requires_staff_approval": needs_approval
        }
        requests.post(f"{API_URL}/api/n8n/log", json=log_payload)
    print(f"\n✔ [n8n Step 3 - Outcome Logged] Outcome written to audit ledger.")

    # 3. Handle Staff Approval if required
    if needs_approval:
        print(f"\n⏳ [n8n Step 4 - Human in the Loop] Workflow paused at Approval Gateway...")
        print("  Simulating Staff Officer review on Staff Portal...")
        time.sleep(1)

        approval_payload = {
            "query_id": query_id,
            "approved": True,
            "staff_officer_name": "Dr. Sarah Jenkins (Dean of Academic Affairs)",
            "staff_decision_notes": (
                "Staff Standing Committee Review: Given the transitional period between Regulation REG/ACAD/2024/01 "
                "and Circular REG/2025/ATT-04, student's 68% medical condonation is provisionally approved under "
                "exceptional hardship waiver at revised fee of INR 1,500."
            )
        }
        
        approve_resp = requests.post(
            f"{API_URL}/api/enquiries/{query_id}/approve",
            json=approval_payload
        )
        print("✔ [n8n Step 5 - Staff Approval Received]:")
        print(f"  Approved by: {approval_payload['staff_officer_name']}")
        print(f"  Status updated to: {approve_resp.json().get('workflow_status')}")

    # 4. Verify Physical Email Receipt
    print("\n🔍 [n8n Step 6 - Verifying Email Receipt in Physical Test Inbox]...")
    print("  *Checking that email actually landed in test inbox (send-node status alone is insufficient)*")
    
    verify_resp = requests.get(f"{API_URL}/api/inbox/verify/{query_id}")
    proof = verify_resp.json()

    if proof.get("verified"):
        print("🎉 [DELIVERY VERIFIED]")
        print(f"  • Message ID: {proof.get('message_id')}")
        print(f"  • Recipient: {proof.get('recipient')}")
        print(f"  • Received Timestamp: {proof.get('received_at')}")
        print(f"  • SHA256 Integrity Hash: {proof.get('sha256_hash')}")
        print(f"  • Regulatory Citations Verified ({len(proof.get('citations_verified', []))}):")
        for cit in proof.get("citations_verified", []):
            print(f"      - {cit}")
    else:
        print(f"❌ [DELIVERY FAILED]: Email was not found in physical inbox: {proof}")
        return False

    # 5. Log final delivery proof (when running without live n8n node logging)
    if not n8n_triggered:
        final_log = {
            "event": "EMAIL_DELIVERY_CONFIRMED",
            "query_id": query_id,
            "message_id": proof.get("message_id"),
            "sha256": proof.get("sha256_hash")
        }
        requests.post(f"{API_URL}/api/n8n/log", json=final_log)
    else:
        time.sleep(0.5)
    print("\n✔ [n8n Step 7 - Ledger Updated] Final delivery confirmation archived.")
    print("=" * 70)
    return True

if __name__ == "__main__":
    from core.workflow import execute_enquiry_workflow
    from a2a.a2a_client import a2a_client
    from core.test_smtp_server import start_smtp_server

    print("Checking backend service availability...")
    start_smtp_server()
    a2a_client.ensure_service_running()

    print("\n--- TEST CASE A: Unambiguous Library Rule Query ---")
    simulate_flow("What is the borrowing duration and quota for undergraduate students in the library?")

    print("\n--- TEST CASE B: Conflicting Circular Attendance Query (Requires Staff Approval) ---")
    simulate_flow("Can I get condonation for 68% attendance due to illness and what is the fee?")
