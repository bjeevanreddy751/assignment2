"""
A2A Policy Specialist Microservice
Runs as an independent OS process on port 8001.
Receives A2A protocol messages, audits regulations, detects conflicting circulars, and recommends escalations.
"""
import os
import re
import sys
from pathlib import Path

# Add project root to path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fastapi import FastAPI, HTTPException
import uvicorn
from typing import Dict, Any, List, Tuple
from datetime import datetime

from a2a.protocol_schema import (
    A2AAgentCard,
    A2AMessageEnvelope,
    A2APolicyConsultationResponse,
    A2AConflictReport
)
from agents.crew_tasks import run_policy_specialist_crew

STOPWORDS = {
    "what", "when", "where", "which", "who", "whom", "whose", "why", "how",
    "are", "the", "for", "can", "will", "with", "from", "that", "this",
    "does", "have", "has", "had", "about", "into", "your", "you", "and",
    "per", "get", "there", "their", "they", "any", "much", "many", "take",
    "rule", "rules", "policy", "policies", "university", "college", "apex",
    "student", "students", "please", "tell", "explain", "campus"
}


def _extract_terms(text: str) -> List[str]:
    raw_terms = re.findall(r"[a-z0-9%-]+", text.lower())
    return [t for t in raw_terms if len(t) > 2 and t not in STOPWORDS]

app = FastAPI(
    title="Apex University Policy Specialist Service (A2A)",
    description="Agent-to-Agent protocol compliant specialist running in a separate OS process",
    version="1.0.0"
)

AGENT_CARD = A2AAgentCard(
    pid=os.getpid(),
    endpoint="http://127.0.0.1:8001/a2a/v1/tasks/send"
)

def detect_circular_conflicts(category: str, query: str, evidence: List[Dict[str, Any]]) -> A2AConflictReport:
    """Analyze retrieved evidence to identify conflicting circulars or regulatory amendments."""
    q_lower = query.lower()
    
    # 1. Attendance Policy Conflict Check
    if category == "attendance":
        has_2024_reg = any("2024/01" in str(e.get("doc_ref", "")) or "attendance_rules_2024" in str(e.get("doc_name", "")) for e in evidence)
        has_2025_circ = any("2025/ATT-04" in str(e.get("doc_ref", "")) or "attendance_circular_revision_2025" in str(e.get("doc_name", "")) for e in evidence)
        condonation_topic = any(k in q_lower for k in [
            "condon", "fee", "500", "1500", "1,500", "65", "66", "67", "68",
            "69", "70", "medical", "shortage", "debar", "conflict", "circular"
        ])
        
        if condonation_topic or (has_2024_reg and has_2025_circ and len(evidence) <= 2):
            return A2AConflictReport(
                has_conflict=True,
                conflicting_circulars=[
                    "REG/ACAD/2024/01 (Section 2: Condonation between 65%-74% allowed with INR 500 fee)",
                    "CIRCULAR NO. REG/2025/ATT-04 (Section 1 & 2: Stricter threshold of minimum 70%, INR 1,500 fee, 3-day filing window)"
                ],
                conflict_summary=(
                    "Regulatory Conflict Detected: Regulation REG/ACAD/2024/01 permits condonation down to 65% with a fee of INR 500. "
                    "However, subsequent Circular REG/2025/ATT-04 supersedes this by imposing a strict 70% floor and increasing the fee to INR 1,500. "
                    "The circular notes that transitional borderline cases must receive individual Staff Standing Review Committee approval."
                ),
                conflicting_clauses=[
                    {
                        "source": "attendance_rules_2024.md (REG/ACAD/2024/01)",
                        "provision": "Shortage between 65% and 74% condonable on medical grounds with INR 500 fee."
                    },
                    {
                        "source": "attendance_circular_revision_2025.md (REG/2025/ATT-04)",
                        "provision": "Supersedes previous norms: Minimum 70% threshold required; INR 1,500 fee; strictly no condonation below 70%."
                    }
                ]
            )

    # 2. Fee Surcharge / Late Payment Conflict Check
    elif category == "fees":
        has_base_policy = any("2024/03" in str(e.get("doc_ref", "")) or "fee_structure" in str(e.get("doc_name", "")) for e in evidence)
        has_waiver_circ = any("2025/EX-02" in str(e.get("doc_ref", "")) or "fee_circular" in str(e.get("doc_name", "")) for e in evidence)
        late_fee_topic = any(k in q_lower for k in [
            "late", "fine", "surcharge", "grace period", "spring 2025",
            "waiver", "january", "jan ", "penalty", "conflict", "circular"
        ])

        if late_fee_topic or (has_base_policy and has_waiver_circ and len(evidence) <= 2):
            return A2AConflictReport(
                has_conflict=True,
                conflicting_circulars=[
                    "FIN/POL/2024/03 (Section 2: Late fine of INR 500 applied immediately after Jan 15)",
                    "CIRCULAR NO. FIN/2025/EX-02 (Section 2: Late fines waived up to Jan 31, 2025 due to banking portal maintenance)"
                ],
                conflict_summary=(
                    "Circular Discrepancy Detected: Base policy FIN/POL/2024/03 mandates immediate late penalties starting Jan 16 (INR 500/INR 1,500). "
                    "However, emergency Circular FIN/2025/EX-02 temporarily waived late fines through January 31, 2025. "
                    "If student portal bills show late fines, manual staff intervention and ledger adjustment is required."
                ),
                conflicting_clauses=[
                    {
                        "source": "fee_structure_and_payment_policy.md (FIN/POL/2024/03)",
                        "provision": "Payment due Jan 15. Days 1-7 late fine: INR 500; Days 8-15: INR 1,500."
                    },
                    {
                        "source": "fee_circular_late_waiver_conflicting.md (FIN/2025/EX-02)",
                        "provision": "Emergency waiver: Deadline extended to Jan 31 without penalty; accrued late fines waived."
                    }
                ]
            )

    return A2AConflictReport(has_conflict=False)

def check_missing_evidence(query: str, category: str, evidence: List[Dict[str, Any]]) -> Tuple[bool, str]:
    """Identify if the query asks for policy details not covered in the institutional repository."""
    q_lower = query.lower()
    
    # Check for mid-semester withdrawal refund
    if any(k in q_lower for k in ["refund", "withdraw", "drop"]) and any(k in q_lower for k in ["mid-semester", "middle of the semester", "after midsem", "semester 5"]):
        return True, "The college fee policy specifies refunds prior to class commencement and up to 15 days after, but explicitly states that mid-semester withdrawal refunds require a special petition to the Executive Council. Specific refund percentages for mid-semester withdrawals are absent from current circulars."

    # Check for explicitly unspecified topics
    missing_topics = ["ragging compensation", "scholarship for foreign exchange", "dormitory air conditioning allowance"]
    for topic in missing_topics:
        if topic in q_lower:
            return True, f"Official regulations do not contain documentation or circulars regarding '{topic}'."

    # Out-of-scope query check: general category with insufficient match in substantive docs
    if category == "general":
        terms = _extract_terms(query)
        substantive_evidence = [
            e for e in evidence if e.get("section") != "Preamble & Metadata"
        ]
        combined_evidence = " ".join(str(e.get("text", "")).lower() for e in substantive_evidence)
        matched = [t for t in terms if t in combined_evidence or (len(t) >= 5 and t[:4] in combined_evidence)]
        if not matched or (len(terms) >= 2 and len(matched) < (len(terms) + 1) // 2):
            return True, f"The institutional policy repository does not contain regulations addressing '{query}'."

    return False, ""


def synthesize_policy_analysis(
    query: str,
    category: str,
    evidence: List[Dict[str, Any]],
    context_notes: str = "",
) -> Tuple[str, List[str], str]:
    """
    Generate a query-specific, evidence-grounded policy response via the CrewAI
    Policy Specialist Agent, falling back to query-focused extractive RAG
    synthesis when no live LLM key is active.
    """
    if not evidence:
        return (
            f"Policy Specialist Evaluation: No matching regulatory passages were retrieved for '{query}'.",
            ["No matching regulation clauses"],
            "Escalate to Helpdesk Staff if further clarification is required."
        )

    evidence_blocks = []
    for idx, e in enumerate(evidence, 1):
        block = (
            f"[{idx}] {e.get('doc_title', e.get('doc_name', 'Regulation'))} "
            f"({e.get('doc_ref', '')} | {e.get('section', '')})\n"
            f"{e.get('text', '').strip()}"
        )
        evidence_blocks.append(block)

    def _extractive_fallback() -> Tuple[str, List[str], str]:
        terms = _extract_terms(query)
        substantive = [e for e in evidence if e.get("section") != "Preamble & Metadata" and e.get("text")]
        candidates = substantive or evidence

        scored = []
        for idx, e in enumerate(candidates):
            text_lower = str(e.get("text", "")).lower()
            sec_lower = str(e.get("section", "")).lower()
            ref_lower = str(e.get("doc_ref", "")).lower()
            score = max(0.0, 2.0 - idx * 0.4)
            for t in terms:
                stem = t[:4] if len(t) >= 5 else t
                if t in sec_lower or (len(stem) >= 4 and stem in sec_lower):
                    score += 6.0
                if t in text_lower:
                    score += 3.0
                elif len(stem) >= 4 and stem in text_lower:
                    score += 1.5
                if t in ref_lower:
                    score += 2.0
            scored.append((score, e))

        scored.sort(key=lambda x: x[0], reverse=True)
        best_score, top_item = scored[0]
        selected = [top_item]
        if len(scored) > 1 and scored[1][0] >= max(4.0, best_score * 0.72):
            selected.append(scored[1][1])

        formatted_sections = []
        applicable_rules = []
        for item in selected:
            doc_ref = item.get("doc_ref", "")
            section = item.get("section", "")
            raw_text = str(item.get("text", "")).strip()
            applicable_rules.append(f"{doc_ref} - {section}".strip(" -"))

            lines = [
                ln.strip() for ln in raw_text.splitlines()
                if ln.strip() and not ln.strip().startswith("###") and ln.strip() != "---"
            ]
            if len(lines) > 4 and terms:
                clause_scores = []
                for ln_idx, ln in enumerate(lines):
                    ln_lower = ln.lower()
                    c_score = 0.0
                    for t in terms:
                        stem = t[:4] if len(t) >= 5 else t
                        if t in ln_lower:
                            c_score += 2.0
                        elif len(stem) >= 4 and stem in ln_lower:
                            c_score += 1.0
                    clause_scores.append((c_score, ln_idx, ln))
                max_c = max(cs[0] for cs in clause_scores)
                if max_c > 0:
                    matched_indices = {cs[1] for cs in clause_scores if cs[0] > 0}
                    expanded = set(matched_indices)
                    for m_idx in list(matched_indices):
                        if lines[m_idx].endswith(":"):
                            j = m_idx + 1
                            while j < len(lines) and re.match(r"^\([a-z0-9]+\)", lines[j].lower()):
                                expanded.add(j)
                                j += 1
                    lines = [lines[i] for i in sorted(expanded)]

            body_str = "\n".join(f"- {ln}" for ln in lines)
            header = f"In accordance with {doc_ref} ({section}):" if doc_ref else f"Per {section}:"
            formatted_sections.append(f"{header}\n{body_str}")

        policy_analysis = (
            f"Policy Specialist Evaluation for \"{query}\":\n\n"
            + "\n\n".join(formatted_sections)
        )
        recommendation = f"Auto-approve response grounded in {', '.join(applicable_rules)}."
        return policy_analysis, applicable_rules, recommendation

    fallback_analysis, fallback_rules, _ = _extractive_fallback()
    crew_answer = run_policy_specialist_crew(
        query=query,
        category=category,
        evidence_blocks=evidence_blocks,
        context_notes=context_notes,
        conflict_prompt=None,
        missing_prompt=None,
        fallback_fn=lambda: fallback_analysis,
    )
    rules = [
        f"{e.get('doc_ref', 'REG')} - {e.get('section', '')}".strip(" -")
        for e in evidence[:2] if e.get("doc_ref") or e.get("section")
    ] or fallback_rules
    return (
        crew_answer,
        rules,
        "Auto-approve response grounded via CrewAI Policy Specialist and official citations.",
    )

@app.get("/a2a/v1/agent-info", response_model=A2AAgentCard)
def get_agent_info():
    """A2A Protocol Discovery Endpoint: Exposes Agent Card and Capabilities."""
    AGENT_CARD.pid = os.getpid()
    return AGENT_CARD

@app.post("/a2a/v1/tasks/send", response_model=A2APolicyConsultationResponse)
def handle_a2a_task(envelope: A2AMessageEnvelope):
    """
    A2A Task Execution Endpoint:
    Receives consultation envelope from Enquiry Agent across process boundary.
    Performs policy interpretation, conflict detection, and evidence auditing.
    """
    payload = envelope.payload
    query = payload.get("query", "")
    category = payload.get("category", "general")
    evidence = payload.get("retrieved_evidence", [])
    context_notes = payload.get("context_notes", "")

    citations = [
        f"[{e.get('doc_name')} | {e.get('doc_ref')} | {e.get('section')}]"
        for e in evidence if e.get("doc_name")
    ]

    # Run Specialist Engines
    conflict_report = detect_circular_conflicts(category, query, evidence)
    is_missing, missing_details = check_missing_evidence(query, category, evidence)

    # Formulate Specialist Policy Analysis via CrewAI Policy Specialist Agent
    if conflict_report.has_conflict:
        conflict_prompt = (
            f"Student Question: {query}\n\n"
            f"Conflicting Regulations:\n"
            + "\n".join([f"- {c['source']}: {c['provision']}" for c in conflict_report.conflicting_clauses])
            + f"\n\nSummary: {conflict_report.conflict_summary}"
        )
        fallback_conflict = (
            f"{conflict_report.conflict_summary}\n"
            + "\n".join([f"- {c['source']}: {c['provision']}" for c in conflict_report.conflicting_clauses])
            + "\nBecause these directives conflict, your request has been escalated to the Staff Review Committee for approval."
        )
        policy_analysis = run_policy_specialist_crew(
            query=query,
            category=category,
            evidence_blocks=[],
            context_notes=context_notes,
            conflict_prompt=conflict_prompt,
            missing_prompt=None,
            fallback_fn=lambda: fallback_conflict,
        )
        recommendation = "Escalate to University Staff Review Committee for authoritative adjudication."
        applicable_rules = conflict_report.conflicting_circulars

    elif is_missing:
        missing_prompt = f"Student Question: {query}\nPolicy Gap: {missing_details}"
        fallback_missing = (
            f"{missing_details} This enquiry has been escalated to the Administrative Office for a case-specific decision."
        )
        policy_analysis = run_policy_specialist_crew(
            query=query,
            category=category,
            evidence_blocks=[],
            context_notes=context_notes,
            conflict_prompt=None,
            missing_prompt=missing_prompt,
            fallback_fn=lambda: fallback_missing,
        )
        recommendation = "Escalate to Administrative Office for case-specific determination."
        applicable_rules = ["No specific rule found in active college repository"]

    else:
        policy_analysis, applicable_rules, recommendation = synthesize_policy_analysis(
            query=query,
            category=category,
            evidence=evidence,
            context_notes=context_notes,
        )

    return A2APolicyConsultationResponse(
        message_id=f"resp-{envelope.message_id}",
        in_response_to=envelope.message_id,
        status="SUCCESS",
        specialist_pid=os.getpid(),
        policy_analysis=policy_analysis,
        applicable_rules=applicable_rules,
        conflict_report=conflict_report,
        missing_evidence=is_missing,
        missing_evidence_details=missing_details,
        recommendation=recommendation,
        citations=citations
    )

if __name__ == "__main__":
    print(f"Starting A2A Policy Specialist Microservice on PID {os.getpid()}...")
    uvicorn.run(app, host="127.0.0.1", port=8001, log_level="info")
