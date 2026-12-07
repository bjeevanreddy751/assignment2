"""
LangGraph Workflow: Routing, Shared Workflow State, CrewAI Agents, and A2A Protocol Orchestration
"""
from typing import TypedDict, List, Dict, Any, Optional
from datetime import datetime
from langgraph.graph import StateGraph, END, START

from core.rag import rag_engine
from core.models import DocumentChunk, ReviewerAuditVerdict
from a2a.a2a_client import a2a_client
from agents.crew_tasks import audit_response_grounding, run_enquiry_intake_crew

class CampusHelpdeskState(TypedDict):
    query_id: str
    student_id: str
    student_name: str
    student_email: str
    question: str
    category: str
    retrieved_chunks: List[Dict[str, Any]]
    enquiry_notes: str
    a2a_specialist_result: Dict[str, Any]
    has_conflict: bool
    conflicting_circulars: List[str]
    conflict_summary: str
    missing_evidence: bool
    missing_evidence_details: str
    reviewer_verdict: Dict[str, Any]
    requires_staff_approval: bool
    escalation_reason: Optional[str]
    staff_decision: Optional[Dict[str, Any]]
    final_response: str
    citations: List[str]
    workflow_status: str
    audit_trail: List[str]

# --- Workflow Node Implementations ---

def enquiry_node(state: CampusHelpdeskState) -> Dict[str, Any]:
    """
    Step 1: Frontline Enquiry Agent intake & RAG Document Retrieval.
    """
    question = state["question"]
    category = state.get("category") or rag_engine.classify_intent(question)
    
    # Execute RAG Retrieval
    retrieval_res = rag_engine.retrieve(question, top_k=4, category_filter=category)
    chunk_dicts = [
        {
            "chunk_id": c.chunk_id,
            "text": c.text,
            "doc_name": c.doc_name,
            "doc_title": c.doc_title,
            "doc_ref": c.doc_ref,
            "category": c.category,
            "section": c.section,
            "effective_date": c.effective_date,
            "citation": c.citation_str()
        }
        for c in retrieval_res.chunks
    ]

    # Execute CrewAI Enquiry Agent intake brief for downstream collaboration
    enquiry_notes = run_enquiry_intake_crew(
        question=question,
        category=category,
        retrieved_chunks=chunk_dicts,
    )

    log_entry = (
        f"[{datetime.now().strftime('%H:%M:%S')}] [CrewAI Enquiry Agent]: "
        f"Classified category as '{category}'. Retrieved {len(chunk_dicts)} regulatory clauses via RAG."
    )

    return {
        "category": category,
        "retrieved_chunks": chunk_dicts,
        "enquiry_notes": enquiry_notes,
        "workflow_status": "ANALYZING",
        "audit_trail": state.get("audit_trail", []) + [log_entry]
    }

def a2a_specialist_node(state: CampusHelpdeskState) -> Dict[str, Any]:
    """
    Step 2: Cross-process A2A Protocol Consultation with Policy Specialist Agent.
    """
    question = state["question"]
    category = state["category"]
    evidence = state["retrieved_chunks"]

    # Consult Policy Specialist over HTTP A2A Protocol
    a2a_resp = a2a_client.consult_specialist(
        query=question,
        category=category,
        retrieved_evidence=evidence,
        context_notes=state.get("enquiry_notes", "")
    )

    conflict_rep = a2a_resp.conflict_report
    has_conflict = conflict_rep.has_conflict
    conflicting_circs = conflict_rep.conflicting_circulars
    conflict_sum = conflict_rep.conflict_summary
    is_missing = a2a_resp.missing_evidence
    missing_det = a2a_resp.missing_evidence_details

    log_entry = (
        f"[{datetime.now().strftime('%H:%M:%S')}] [A2A Protocol / Policy Specialist (PID {a2a_resp.specialist_pid})]: "
        f"Consultation completed. Conflict Flag: {has_conflict}. Missing Evidence: {is_missing}."
    )

    return {
        "a2a_specialist_result": a2a_resp.model_dump(),
        "has_conflict": has_conflict,
        "conflicting_circulars": conflicting_circs,
        "conflict_summary": conflict_sum,
        "missing_evidence": is_missing,
        "missing_evidence_details": missing_det,
        "citations": a2a_resp.citations,
        "workflow_status": "CONSULTING_A2A",
        "audit_trail": state.get("audit_trail", []) + [log_entry]
    }

def reviewer_node(state: CampusHelpdeskState) -> Dict[str, Any]:
    """
    Step 3: Response Reviewer Agent Grounding and Compliance Audit.
    """
    # Reconstruct chunks for audit
    chunks = [
        DocumentChunk(
            chunk_id=c["chunk_id"],
            text=c["text"],
            doc_name=c["doc_name"],
            doc_title=c["doc_title"],
            doc_ref=c["doc_ref"],
            category=c["category"],
            section=c["section"],
            effective_date=c.get("effective_date", "")
        )
        for c in state["retrieved_chunks"]
    ]

    verdict = audit_response_grounding(
        query=state["question"],
        specialist_analysis=state["a2a_specialist_result"].get("policy_analysis", ""),
        retrieved_chunks=chunks,
        has_conflict=state["has_conflict"],
        missing_evidence=state["missing_evidence"],
        citations=state["citations"],
        enquiry_notes=state.get("enquiry_notes", ""),
    )

    log_entry = (
        f"[{datetime.now().strftime('%H:%M:%S')}] [CrewAI Response Reviewer]: "
        f"CrewAI Executed: {verdict.crewai_executed}. Audit Grounding Score: {verdict.grounding_score}. "
        f"Citations Verified: {verdict.citations_verified}. Staff Approval Required: {verdict.requires_staff_approval}."
    )

    return {
        "reviewer_verdict": verdict.model_dump(),
        "requires_staff_approval": verdict.requires_staff_approval,
        "escalation_reason": verdict.escalation_reason,
        "workflow_status": "REVIEWING",
        "audit_trail": state.get("audit_trail", []) + [log_entry]
    }

def route_decision(state: CampusHelpdeskState) -> str:
    """
    Conditional Routing Edge:
    Routes to staff escalation if conflicts or missing evidence exist; otherwise finalizes.
    """
    if state.get("requires_staff_approval") or state.get("has_conflict") or state.get("missing_evidence"):
        return "escalate_to_staff"
    return "finalize_response"

def escalate_to_staff_node(state: CampusHelpdeskState) -> Dict[str, Any]:
    """
    Step 4A: Prepare Escalation Dossier for Human Staff Approval.
    """
    reason = state.get("escalation_reason", "Policy ambiguity requiring staff adjudication")
    citations_str = "\n".join([f"• {c}" for c in state.get("citations", [])])
    
    conflict_notes = ""
    if state.get("has_conflict"):
        conflict_notes = (
            f"\n\n⚠️ CONFLICTING CIRCULARS IDENTIFIED:\n"
            f"{state.get('conflict_summary')}\n"
            + "\n".join([f"- {c}" for c in state.get("conflicting_circulars", [])])
        )

    missing_notes = ""
    if state.get("missing_evidence"):
        missing_notes = (
            f"\n\n❓ MISSING EVIDENCE DETAILS:\n"
            f"{state.get('missing_evidence_details')}"
        )

    staff_briefing = (
        f"CASE ESCALATED FOR STAFF APPROVAL\n"
        f"Query ID: {state['query_id']} | Student: {state['student_name']} ({state['student_id']})\n"
        f"Inquiry: {state['question']}\n"
        f"Escalation Reason: {reason}"
        f"{conflict_notes}"
        f"{missing_notes}\n\n"
        f"Retrieved Regulation Citations:\n{citations_str}\n\n"
        f"Provisional Policy Guidance: {state['a2a_specialist_result'].get('recommendation', 'Pending staff determination')}"
    )

    log_entry = (
        f"[{datetime.now().strftime('%H:%M:%S')}] [Workflow Router]: "
        f"Case escalated to Staff Approval Queue. Status: AWAITING_STAFF_APPROVAL."
    )

    return {
        "final_response": staff_briefing,
        "workflow_status": "AWAITING_STAFF_APPROVAL",
        "audit_trail": state.get("audit_trail", []) + [log_entry]
    }

def finalize_response_node(state: CampusHelpdeskState) -> Dict[str, Any]:
    """
    Step 4B: Formulate Verified, Citation-Grounded Student Response.
    """
    spec_result = state["a2a_specialist_result"]
    citations_str = "\n".join([f"• {c}" for c in state.get("citations", [])])

    response_text = (
        f"Dear {state['student_name']},\n\n"
        f"Thank you for contacting the Apex University Helpdesk regarding your {state['category']} inquiry.\n\n"
        f"{spec_result.get('policy_analysis', '')}\n\n"
        f"Official Policy Citations & Regulatory References:\n"
        f"{citations_str}\n\n"
        f"If you require further assistance or clarification, please reply to this notice or visit the Helpdesk portal.\n\n"
        f"Sincerely,\n"
        f"Apex University Helpdesk & Student Advisory Services"
    )

    log_entry = (
        f"[{datetime.now().strftime('%H:%M:%S')}] [Workflow Finalizer]: "
        f"Final response grounded, cited, and approved. Status: RESOLVED."
    )

    return {
        "final_response": response_text,
        "workflow_status": "RESOLVED",
        "audit_trail": state.get("audit_trail", []) + [log_entry]
    }

def build_helpdesk_graph():
    """Build the compiled LangGraph workflow."""
    workflow = StateGraph(CampusHelpdeskState)

    workflow.add_node("enquiry", enquiry_node)
    workflow.add_node("a2a_specialist", a2a_specialist_node)
    workflow.add_node("reviewer", reviewer_node)
    workflow.add_node("escalate_to_staff", escalate_to_staff_node)
    workflow.add_node("finalize_response", finalize_response_node)

    # Wire Edges
    workflow.add_edge(START, "enquiry")
    workflow.add_edge("enquiry", "a2a_specialist")
    workflow.add_edge("a2a_specialist", "reviewer")
    workflow.add_conditional_edges(
        "reviewer",
        route_decision,
        {
            "escalate_to_staff": "escalate_to_staff",
            "finalize_response": "finalize_response"
        }
    )
    workflow.add_edge("escalate_to_staff", END)
    workflow.add_edge("finalize_response", END)

    return workflow.compile()

# Global compiled graph
helpdesk_graph = build_helpdesk_graph()

def execute_enquiry_workflow(
    question: str,
    student_name: str = "Alex Mercer",
    student_id: str = "STU-2024-9812",
    student_email: str = "alex.mercer@test.campus.edu",
    query_id: Optional[str] = None
) -> CampusHelpdeskState:
    """Execute the full LangGraph workflow for an enquiry."""
    import uuid
    initial_state: CampusHelpdeskState = {
        "query_id": query_id or f"ENQ-{uuid.uuid4().hex[:6].upper()}",
        "student_id": student_id,
        "student_name": student_name,
        "student_email": student_email,
        "question": question,
        "category": "",
        "retrieved_chunks": [],
        "enquiry_notes": "",
        "a2a_specialist_result": {},
        "has_conflict": False,
        "conflicting_circulars": [],
        "conflict_summary": "",
        "missing_evidence": False,
        "missing_evidence_details": "",
        "reviewer_verdict": {},
        "requires_staff_approval": False,
        "escalation_reason": None,
        "staff_decision": None,
        "final_response": "",
        "citations": [],
        "workflow_status": "INITIALIZED",
        "audit_trail": [f"[{datetime.now().strftime('%H:%M:%S')}] Workflow initiated for query: '{question}'"]
    }

    result = helpdesk_graph.invoke(initial_state)
    return result

def apply_staff_approval(
    state: CampusHelpdeskState,
    staff_officer_name: str,
    staff_decision_notes: str,
    overridden_response: Optional[str] = None
) -> CampusHelpdeskState:
    """
    Execute staff approval and transition state from AWAITING_STAFF_APPROVAL to APPROVED_BY_STAFF.
    """
    updated_state = dict(state)
    citations_str = "\n".join([f"• {c}" for c in updated_state.get("citations", [])])
    
    if overridden_response:
        final_text = overridden_response
    else:
        final_text = (
            f"Dear {updated_state['student_name']},\n\n"
            f"Regarding your {updated_state['category']} inquiry: '{updated_state['question']}'\n\n"
            f"OFFICIAL STAFF DETERMINATION (Approved by {staff_officer_name}):\n"
            f"{staff_decision_notes}\n\n"
            f"Official Regulatory Citations & Circular References:\n"
            f"{citations_str}\n\n"
            f"Sincerely,\n"
            f"{staff_officer_name}, Office of Student Affairs & Academic Registrar"
        )

    log_entry = (
        f"[{datetime.now().strftime('%H:%M:%S')}] [Staff Approval Portal]: "
        f"Decision approved by staff officer '{staff_officer_name}'. Status transitioned to APPROVED_BY_STAFF."
    )

    updated_state["staff_decision"] = {
        "staff_officer_name": staff_officer_name,
        "staff_decision_notes": staff_decision_notes,
        "approved_at": datetime.now().isoformat()
    }
    updated_state["final_response"] = final_text
    updated_state["workflow_status"] = "APPROVED_BY_STAFF"
    updated_state["requires_staff_approval"] = False
    updated_state["audit_trail"] = updated_state.get("audit_trail", []) + [log_entry]

    return updated_state
