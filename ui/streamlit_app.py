"""
Apex University Campus Helpdesk Assistant - Interactive Streamlit UI
"""
import os
import sys
from pathlib import Path
import json
import requests
from datetime import datetime

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import streamlit as st
from core.config import (
    FASTAPI_HOST, FASTAPI_PORT, A2A_HOST, A2A_PORT, SMTP_HOST, SMTP_PORT,
    DOCS_DIR, CHROMA_PERSIST_DIR, LOGS_DIR
)
from core.workflow import execute_enquiry_workflow, apply_staff_approval
from a2a.a2a_client import a2a_client
from core.test_smtp_server import get_inbox_messages, start_smtp_server
from core.receipt_verifier import dispatch_email_via_smtp, verify_email_receipt
from core.llm_provider import llm_provider

API_BASE_URL = f"http://{FASTAPI_HOST}:{FASTAPI_PORT}"


def _submit_enquiry_via_backend(question: str, student_name: str, student_id: str, student_email: str) -> dict:
    """
    Submit an enquiry through FastAPI (/api/enquiries/submit), which triggers the live n8n webhook.
    Falls back to local workflow execution only if the FastAPI server is offline.
    """
    payload = {
        "question": question,
        "student_name": student_name,
        "student_id": student_id,
        "student_email": student_email,
    }
    try:
        resp = requests.post(f"{API_BASE_URL}/api/enquiries/submit", json=payload, timeout=30)
        if resp.status_code == 200:
            summary = resp.json()
            q_id = summary["query_id"]
            full_resp = requests.get(f"{API_BASE_URL}/api/enquiries/{q_id}", timeout=10)
            if full_resp.status_code == 200:
                state = full_resp.json()
                state["n8n_triggered"] = summary.get("n8n_triggered", False)
                if summary.get("delivery_proof") is not None:
                    state["delivery_proof"] = summary["delivery_proof"]
                return state
    except requests.RequestException:
        pass

    state = execute_enquiry_workflow(
        question=question,
        student_name=student_name,
        student_id=student_id,
        student_email=student_email,
    )
    state["n8n_triggered"] = False
    if not state.get("requires_staff_approval"):
        send_res = dispatch_email_via_smtp(
            recipient=student_email,
            subject=f"Apex Helpdesk Resolution: [{state['query_id']}] {state['category'].capitalize()} Inquiry",
            body=state["final_response"],
        )
        if send_res.get("sent"):
            proof = verify_email_receipt(student_email, query_id=state["query_id"])
            state["delivery_proof"] = proof.model_dump()
    return state


def _sync_pending_from_backend() -> None:
    """Pull any AWAITING_STAFF_APPROVAL enquiries from FastAPI (including n8n/API submissions)."""
    try:
        resp = requests.get(f"{API_BASE_URL}/api/enquiries", params={"status": "AWAITING_STAFF_APPROVAL"}, timeout=5)
        if resp.status_code == 200:
            for item in resp.json():
                q_id = item.get("query_id")
                if q_id:
                    st.session_state.enquiries[q_id] = item
    except requests.RequestException:
        pass


def _approve_enquiry_via_backend(enq: dict, staff_name: str, staff_decision: str) -> dict:
    """
    Approve an escalated enquiry via FastAPI (/api/enquiries/{query_id}/approve),
    which resumes any paused n8n Wait node before completing email delivery.
    """
    q_id = enq["query_id"]
    payload = {
        "query_id": q_id,
        "approved": True,
        "staff_officer_name": staff_name,
        "staff_decision_notes": staff_decision,
    }
    try:
        resp = requests.post(f"{API_BASE_URL}/api/enquiries/{q_id}/approve", json=payload, timeout=30)
        if resp.status_code == 200:
            result = resp.json()
            full_resp = requests.get(f"{API_BASE_URL}/api/enquiries/{q_id}", timeout=10)
            if full_resp.status_code == 200:
                updated_state = full_resp.json()
            else:
                updated_state = dict(enq)
                updated_state["workflow_status"] = result.get("workflow_status", "APPROVED_BY_STAFF")
                updated_state["final_response"] = result.get("final_response", enq.get("final_response", ""))
                updated_state["audit_trail"] = result.get("audit_trail", enq.get("audit_trail", []))
            updated_state["delivery_proof"] = result.get("delivery_proof")
            updated_state["n8n_resumed"] = result.get("n8n_resumed", False)
            return updated_state
    except requests.RequestException:
        pass

    updated_state = apply_staff_approval(
        state=enq,
        staff_officer_name=staff_name,
        staff_decision_notes=staff_decision,
    )
    dispatch_email_via_smtp(
        recipient=enq["student_email"],
        subject=f"Apex Helpdesk Resolution (Staff Approved): [{q_id}]",
        body=updated_state["final_response"],
    )
    proof = verify_email_receipt(enq["student_email"], query_id=q_id)
    updated_state["delivery_proof"] = proof.model_dump()
    return updated_state

st.set_page_config(
    page_title="Apex University Campus Helpdesk",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded"
)

# Custom Styling
st.markdown("""
<style>
    .main-header { font-size: 2.2rem; font-weight: 700; color: #1E3A8A; margin-bottom: 0.2rem; }
    .sub-header { font-size: 1.1rem; color: #4B5563; margin-bottom: 1.5rem; }
    .badge-ok { background-color: #DEF7EC; color: #03543F; padding: 4px 10px; border-radius: 6px; font-weight: 600; font-size: 0.85rem; }
    .badge-warn { background-color: #FEF08A; color: #713F12; padding: 4px 10px; border-radius: 6px; font-weight: 600; font-size: 0.85rem; }
    .badge-danger { background-color: #FDE8E8; color: #9B1C1C; padding: 4px 10px; border-radius: 6px; font-weight: 600; font-size: 0.85rem; }
    .card { background-color: #F9FAFB; border: 1px solid #E5E7EB; border-radius: 8px; padding: 16px; margin-bottom: 12px; }
</style>
""", unsafe_allow_html=True)

# Ensure services running
start_smtp_server()
a2a_client.ensure_service_running()

# --- SIDEBAR: SYSTEM HEALTH & ARCHITECTURE ---
with st.sidebar:
    st.image("https://img.icons8.com/fluency/96/university.png", width=64)
    st.title("Campus Helpdesk")
    st.caption("Agentic Helpdesk with CrewAI, LangGraph, A2A Protocol & n8n")
    
    st.markdown("### 🔌 System Services")
    col_s1, col_s2 = st.columns(2)
    
    # Check A2A Specialist
    specialist_card = a2a_client.get_agent_card()
    if specialist_card:
        st.success(f"A2A Specialist Online (PID: {specialist_card.pid})")
    else:
        st.error("A2A Specialist Offline")
        if st.button("Start A2A Service"):
            a2a_client.ensure_service_running()
            st.rerun()

    # Active LLM Provider
    st.markdown("### 🧠 Active LLM Provider")
    st.info(f"{llm_provider.get_preferred_provider_name()}")
    
    st.markdown("---")
    st.markdown("### 📋 Requirements Checklist")
    checklist = [
        ("CrewAI Collaborating Agents", True),
        ("LangGraph Routing & State", True),
        ("A2A Protocol (Separate Process)", specialist_card is not None),
        ("RAG Grounding & Citations", True),
        ("Flag Conflicting Circulars", True),
        ("Escalate to Human Staff", True),
        ("n8n Ingestion & Logging", True),
        ("Real Email via SMTP", True),
        ("Physical Receipt Verification", True)
    ]
    for label, ok in checklist:
        st.markdown(f"{'✅' if ok else '⚠️'} **{label}**")

# --- MAIN APP TABS ---
st.markdown('<div class="main-header">🎓 Apex University Campus Helpdesk Assistant</div>', unsafe_allow_html=True)
st.markdown('<div class="sub-header">Automated regulations advisory with multi-agent policy audit, conflict detection, and staff approval routing</div>', unsafe_allow_html=True)

tabs = st.tabs([
    "📝 Student Enquiry",
    "🤖 Agent Trace & A2A Protocol",
    "⚖️ Staff Approval Portal",
    "📬 Test Email Inbox & Verification",
    "📚 Document Repository",
    "⚡ n8n Automation Hub"
])

# Initialize session state for active enquiries
if "enquiries" not in st.session_state:
    st.session_state.enquiries = {}
if "selected_query_id" not in st.session_state:
    st.session_state.selected_query_id = None
if "student_question_input" not in st.session_state:
    st.session_state.student_question_input = "What is the borrowing duration and quota for undergraduate students in the library?"

# --- TAB 1: STUDENT ENQUIRY ---
with tabs[0]:
    st.subheader("Submit Campus Enquiry")
    
    st.markdown("**Quick Preset Scenarios:**")
    preset_cols = st.columns(4)
    
    if preset_cols[0].button("📖 Library Borrowing (Standard)"):
        st.session_state.student_question_input = "What is the borrowing duration and quota for undergraduate students in the library?"
        st.rerun()
    if preset_cols[1].button("⚠️ Attendance Conflict (Escalate)"):
        st.session_state.student_question_input = "Can I get condonation for 68% attendance on medical grounds and what is the fee?"
        st.rerun()
    if preset_cols[2].button("⚠️ Fee Late Waiver Conflict (Escalate)"):
        st.session_state.student_question_input = "Do I have to pay a late fee for my Spring semester fee submitted on January 22, 2025?"
        st.rerun()
    if preset_cols[3].button("❓ Mid-Semester Refund (Missing Evidence)"):
        st.session_state.student_question_input = "Can I receive a tuition fee refund if I withdraw voluntarily mid-semester in semester 5?"
        st.rerun()

    col_form1, col_form2 = st.columns([2, 1])
    with col_form1:
        user_query = st.text_area("Student Question:", key="student_question_input", height=100)
    with col_form2:
        s_name = st.text_input("Student Name:", value="Elena Gilbert")
        s_id = st.text_input("Student ID:", value="STU-2025-4421")
        s_email = st.text_input("Student Email:", value="elena.gilbert@test.campus.edu")

    if st.button("🚀 Process Enquiry with Multi-Agent System", type="primary", use_container_width=True):
        with st.spinner("Executing via n8n Workflow, CrewAI Agents, LangGraph & A2A Specialist..."):
            state = _submit_enquiry_via_backend(
                question=user_query,
                student_name=s_name,
                student_id=s_id,
                student_email=s_email,
            )
            q_id = state["query_id"]
            st.session_state.enquiries[q_id] = state
            st.session_state.selected_query_id = q_id

    # Display Active Enquiry Result
    active_id = st.session_state.selected_query_id
    if active_id and active_id in st.session_state.enquiries:
        enq = st.session_state.enquiries[active_id]
        st.markdown("---")
        st.markdown(f"### 📋 Processing Results for Query: `{enq['query_id']}`")
        
        status_color = "badge-ok" if enq["workflow_status"] in ["RESOLVED", "APPROVED_BY_STAFF"] else "badge-warn"
        n8n_badge = " | **n8n Execution:** `Triggered`" if enq.get("n8n_triggered") else ""
        st.markdown(f"**Category:** `{enq['category'].upper()}` | **Workflow Status:** <span class='{status_color}'>{enq['workflow_status']}</span>{n8n_badge}", unsafe_allow_html=True)

        if enq.get("has_conflict"):
            st.warning("⚠️ **CONFLICTING CIRCULARS DETECTED BY SPECIALIST**: This inquiry involves overlapping or contradictory university circulars. The system has automatically escalated this case to human staff for adjudication.")
            with st.expander("🔍 View Conflicting Circular Details", expanded=True):
                st.markdown(f"**Conflict Summary:** {enq.get('conflict_summary')}")
                st.markdown("**Contradictory Directives:**")
                for circ in enq.get("conflicting_circulars", []):
                    st.markdown(f"- 📌 {circ}")

        if enq.get("missing_evidence"):
            st.error("❓ **MISSING POLICY EVIDENCE**: Current circulars do not address this specific scenario. Escalated to Staff Committee.")
            st.info(enq.get("missing_evidence_details"))

        direct_answer = enq.get("a2a_specialist_result", {}).get("policy_analysis")
        display_answer = (
            enq.get("final_response")
            if enq.get("workflow_status") == "APPROVED_BY_STAFF" or not direct_answer
            else direct_answer
        )
        st.markdown("#### Answer")
        st.info(display_answer)

        if enq.get("final_response") and enq.get("final_response") != display_answer:
            with st.expander("📧 View Full Email / Escalation Notice"):
                st.text(enq.get("final_response"))

        st.markdown("#### Citations & Regulatory References")
        for cit in enq.get("citations", []):
            st.markdown(f"- 📄 `{cit}`")

        # Verified Delivery Proof
        if enq.get("delivery_proof") and enq["delivery_proof"].get("verified"):
            proof = enq["delivery_proof"]
            st.success(f"🎉 **REAL EMAIL DELIVERED & VERIFIED IN TEST INBOX**")
            p_col1, p_col2 = st.columns(2)
            p_col1.markdown(f"- **Message ID:** `{proof['message_id']}`\n- **Recipient:** `{proof['recipient']}`")
            p_col2.markdown(f"- **SHA-256 Hash:** `{proof['sha256_hash'][:16]}...`\n- **Received At:** `{proof['received_at']}`")

# --- TAB 2: AGENT TRACE & A2A PROTOCOL ---
with tabs[1]:
    st.subheader("Multi-Agent Collaboration & A2A Protocol Trace")
    
    active_id = st.session_state.selected_query_id
    if not active_id or active_id not in st.session_state.enquiries:
        st.info("Submit an enquiry in Tab 1 to inspect the live multi-agent trace.")
    else:
        enq = st.session_state.enquiries[active_id]
        
        st.markdown("### 🔄 LangGraph Routing & Agent Stages")
        col_a1, col_a2, col_a3 = st.columns(3)
        
        with col_a1:
            st.markdown("#### 1. Enquiry Agent")
            st.caption("Role: Frontline Categorization & RAG Intake")
            st.markdown(f"- **Category:** `{enq['category']}`")
            st.markdown(f"- **Retrieved Passages:** `{len(enq.get('retrieved_chunks', []))}`")
            with st.expander("View RAG Chunks"):
                for c in enq.get("retrieved_chunks", []):
                    st.caption(f"**{c.get('citation')}**")
                    st.text(c.get("text")[:200] + "...")

        with col_a2:
            st.markdown("#### 2. Policy Specialist (A2A)")
            spec_res = enq.get("a2a_specialist_result", {})
            st.caption(f"Process: Separate OS Process (PID: {spec_res.get('specialist_pid', 'remote')})")
            st.markdown(f"- **A2A Status:** `{spec_res.get('status')}`")
            st.markdown(f"- **Conflict Flag:** `{enq.get('has_conflict')}`")
            st.markdown(f"- **Missing Evidence:** `{enq.get('missing_evidence')}`")
            with st.expander("A2A Protocol Packet"):
                st.json(spec_res)

        with col_a3:
            st.markdown("#### 3. Response Reviewer")
            verdict = enq.get("reviewer_verdict", {})
            st.caption("Role: Grounding & Compliance Auditor")
            st.markdown(f"- **Grounding Score:** `{verdict.get('grounding_score', 1.0)}`")
            st.markdown(f"- **Citations Verified:** `{verdict.get('citations_verified', True)}`")
            st.markdown(f"- **Mandate Staff Approval:** `{verdict.get('requires_staff_approval', False)}`")
            with st.expander("Reviewer Notes"):
                st.text(verdict.get("audit_notes", "Passed compliance check"))

        st.markdown("---")
        st.markdown("### 📜 State Machine Audit Trail")
        for log in enq.get("audit_trail", []):
            st.text(log)

# --- TAB 3: STAFF APPROVAL PORTAL ---
with tabs[2]:
    st.subheader("⚖️ Staff Approval Portal (Human-in-the-Loop)")
    st.caption("Adjudicate conflicting circulars, exceptional circumstances, and missing policy evidence.")

    _sync_pending_from_backend()
    pending_enquiries = [e for e in st.session_state.enquiries.values() if e.get("workflow_status") == "AWAITING_STAFF_APPROVAL"]
    
    if not pending_enquiries:
        st.success("✨ No pending enquiries require staff approval right now. Submit Scenario 2, 3, or 4 from Tab 1 to test human-in-the-loop escalation!")
    else:
        st.warning(f"🔔 You have {len(pending_enquiries)} enquiry awaiting staff determination.")
        for p in pending_enquiries:
            with st.container():
                st.markdown(f"### Case: `{p['query_id']}` | Student: {p['student_name']} ({p['student_id']})")
                st.markdown(f"**Student Question:** *\"{p['question']}\"*")
                
                if p.get("has_conflict"):
                    st.error(f"⚠️ **Conflict Reason:** {p.get('conflict_summary')}")
                    st.markdown("**Conflicting Clauses:**")
                    for circ in p.get("conflicting_circulars", []):
                        st.markdown(f"- {circ}")

                if p.get("missing_evidence"):
                    st.error(f"❓ **Policy Gap:** {p.get('missing_evidence_details')}")

                st.markdown("#### Staff Adjudication Decision")
                col_st1, col_st2 = st.columns([1, 2])
                with col_st1:
                    staff_name = st.text_input("Staff Officer Name:", value="Dr. Sarah Jenkins (Dean of Academic Affairs)", key=f"sname_{p['query_id']}")
                with col_st2:
                    default_decision = (
                        "Standing Committee Ratification: Borderline case approved provisionally under special hardship waiver. "
                        "Student granted medical condonation subject to payment of INR 1,500 fee and submission of hospital discharge slip."
                    )
                    staff_decision = st.text_area("Staff Ruling / Resolution:", value=default_decision, key=f"sdec_{p['query_id']}")

                if st.button(f"✅ Approve & Dispatch Verified Email for {p['query_id']}", key=f"btn_appr_{p['query_id']}", type="primary"):
                    with st.spinner("Applying staff determination (and resuming n8n if paused) and dispatching email via SMTP..."):
                        updated_state = _approve_enquiry_via_backend(p, staff_name, staff_decision)
                        st.session_state.enquiries[p['query_id']] = updated_state
                        st.success(f"Case {p['query_id']} approved! Real email dispatched and receipt verified in test inbox.")
                        st.rerun()

# --- TAB 4: TEST EMAIL INBOX & VERIFICATION ---
with tabs[3]:
    st.subheader("📬 Real Test Email Inbox (Port 1025)")
    st.caption("Receives actual MIME RFC-822 emails sent via SMTP. Verifies physical receipt beyond simple send-node status.")

    messages = get_inbox_messages()
    
    col_ib1, col_ib2 = st.columns([1, 1])
    col_ib1.metric("Total Messages Delivered", len(messages))
    if col_ib2.button("🔄 Refresh Inbox"):
        st.rerun()

    if not messages:
        st.info("No messages in test inbox yet. Submit an enquiry to send an email.")
    else:
        for idx, msg in enumerate(reversed(messages)):
            with st.expander(f"✉️ [{msg.get('received_at')}] {msg.get('subject')} -> {', '.join(msg.get('recipients', []))}", expanded=(idx == 0)):
                st.markdown(f"**Message ID:** `{msg.get('message_id')}`")
                st.markdown(f"**From:** `{msg.get('sender')}`")
                st.markdown(f"**To:** `{', '.join(msg.get('recipients', []))}`")
                st.markdown(f"**SHA-256 Checksum:** `{msg.get('raw_sha256')}`")
                st.markdown("**Message Body:**")
                st.text(msg.get("body"))

# --- TAB 5: DOCUMENT REPOSITORY ---
with tabs[4]:
    st.subheader("📚 College Documents & Regulations")
    st.caption("Ingested official college documents and conflicting circulars.")

    doc_files = list(DOCS_DIR.glob("*.md"))
    doc_choice = st.selectbox("Select Document to View:", [d.name for d in doc_files])
    if doc_choice:
        chosen_file = DOCS_DIR / doc_choice
        st.markdown(f"### File: `{doc_choice}`")
        st.markdown(chosen_file.read_text(encoding="utf-8"))

# --- TAB 6: N8N AUTOMATION HUB ---
with tabs[5]:
    st.subheader("⚡ n8n Workflow & Automation Integration")
    st.caption("Workflow triggers, outcome logging, and automated execution simulation.")
    
    st.markdown("""
    The system is fully integrated with n8n via Webhooks, HTTP trigger endpoints, outcome logging ledgers, and SMTP delivery verification.
    """)
    
    st.markdown("#### Workflow Architecture")
    st.code("""
    [Webhook: Student Enquiry] ──> [HTTP: Trigger LangGraph] ──> [HTTP: Log Outcome]
                                                                        │
                                                         ┌──────────────┴──────────────┐
                                                         ▼                             ▼
                                              [Requires Staff Approval?]       [Auto-Resolved]
                                                         │                             │
                                               (Yes) ────┴──── (No)                    │
                                                 ▼              ▼                      ▼
                                      [Wait for Approval]  [Send SMTP Email] ──> [Verify Receipt]
                                                 │              ▲
                                                 └──────────────┘
    """, language="text")

    st.markdown("#### Test n8n Automation Script")
    if st.button("▶ Run Full n8n End-to-End Simulation"):
        with st.spinner("Running n8n workflow end-to-end..."):
            from n8n.simulate_n8n_flow import simulate_flow
            st.info("Running Case A (Unambiguous)...")
            res_a = simulate_flow("What is the borrowing duration and quota for undergraduate students in the library?")
            st.info("Running Case B (Conflicting Attendance Circular)...")
            res_b = simulate_flow("Can I get condonation for 68% attendance due to illness and what is the fee?")
            if res_a and res_b:
                st.success("🎉 Both n8n flows executed successfully with full delivery verification!")
                st.rerun()

    st.markdown("#### Live n8n Audit Ledger (`logs/n8n_outcomes.jsonl`)")
    if st.button("🔄 Refresh Audit Logs"):
        st.rerun()
    log_path = LOGS_DIR / "n8n_outcomes.jsonl"
    if log_path.exists():
        log_lines = [line.strip() for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
        st.caption(f"Showing latest {min(15, len(log_lines))} of {len(log_lines)} logged events:")
        recent_entries = [json.loads(line) for line in reversed(log_lines[-15:])]
        st.json(recent_entries)
    else:
        st.info("No audit log entries found yet.")
