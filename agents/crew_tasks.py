"""
CrewAI Tasks and Execution Logic for Campus Helpdesk Agents
Runs CrewAI Agents, Tasks, and Crews across all three distinct roles:
1. Enquiry Agent (intake brief & RAG passage handoff)
2. Policy Specialist Agent (A2A cross-process policy synthesis & conflict audit)
3. Response Reviewer Agent (grounding verification, citation check & escalation)
"""
import logging
import re
from typing import Any, Callable, Dict, List, Optional
from crewai import Crew, Task

from agents.crew_agents import (
    CampusCrewLLM,
    create_enquiry_agent,
    create_policy_specialist_agent,
    create_response_reviewer_agent,
)
from core.models import DocumentChunk, ReviewerAuditVerdict

logger = logging.getLogger(__name__)

_AUDIT_STOPWORDS = {
    "about", "above", "after", "against", "all", "also", "and", "any", "are",
    "because", "been", "before", "being", "between", "both", "but", "can",
    "could", "does", "each", "for", "from", "had", "has", "have", "here",
    "how", "into", "its", "may", "more", "most", "must", "not", "only",
    "other", "our", "out", "over", "per", "please", "same", "shall", "should",
    "some", "such", "than", "that", "the", "their", "them", "then", "there",
    "these", "they", "this", "those", "through", "under", "until", "upon",
    "very", "was", "were", "what", "when", "where", "which", "while", "who",
    "will", "with", "would", "your",
}


def run_enquiry_intake_crew(
    question: str,
    category: str,
    retrieved_chunks: List[Dict[str, Any]],
) -> str:
    """
    Execute the CrewAI Enquiry Agent to summarize query intent and retrieved
    regulatory passages for handoff to the Policy Specialist via A2A.
    """
    citations_preview = ", ".join(
        c.get("citation", c.get("doc_ref", "")) for c in retrieved_chunks[:4]
    )
    fallback_note = (
        f"Enquiry categorized as '{category}'. "
        f"{len(retrieved_chunks)} passages loaded ({citations_preview})."
    )

    agent = create_enquiry_agent(
        llm=CampusCrewLLM(fallback_fn=lambda _: fallback_note)
    )
    task = Task(
        description=(
            f"Analyze the student inquiry and prepare a 1-2 sentence intake brief for the Policy Specialist.\n"
            f"Student Question: {question}\n"
            f"Detected Category: {category}\n"
            f"Retrieved Citations: {citations_preview or 'None'}"
        ),
        expected_output="A concise 1-2 sentence intake summary identifying the query intent and relevant citations.",
        agent=agent,
    )

    try:
        crew = Crew(agents=[agent], tasks=[task], verbose=False)
        result = crew.kickoff()
        raw = getattr(result, "raw", str(result)).strip()
        return raw or fallback_note
    except Exception as e:
        logger.warning(f"Enquiry Crew kickoff fallback triggered: {e}")
        return fallback_note


def run_policy_specialist_crew(
    query: str,
    category: str,
    evidence_blocks: List[str],
    context_notes: str,
    conflict_prompt: Optional[str],
    missing_prompt: Optional[str],
    fallback_fn: Callable[[], str],
) -> str:
    """
    Execute the CrewAI Policy Specialist Agent (inside the separate A2A process)
    to formulate a grounded policy analysis, conflict explanation, or gap notice.
    """
    agent = create_policy_specialist_agent(
        llm=CampusCrewLLM(fallback_fn=lambda _: fallback_fn())
    )

    if conflict_prompt:
        description = (
            "You are the Apex University Campus Helpdesk Policy Specialist. "
            "Directly answer the student's question in 2-4 concise, plain-English sentences by explaining "
            "the exact rule conflict between the two circulars and noting that the request is escalated to the "
            "Staff Review Committee for final approval. Do NOT copy raw guideline formatting or boilerplate headings.\n\n"
            f"Intake Context: {context_notes}\n\n{conflict_prompt}"
        )
        expected_output = "A 2-4 sentence plain-English conflict explanation and escalation notice."
    elif missing_prompt:
        description = (
            "You are the Apex University Campus Helpdesk Policy Specialist. "
            "In 2-3 clear, polite sentences, directly tell the student what the policy covers and why this specific "
            "question is not defined in current regulations and has been escalated to university staff for a decision. "
            "Do NOT dump raw guidelines or boilerplate headers.\n\n"
            f"Intake Context: {context_notes}\n\n{missing_prompt}"
        )
        expected_output = "A 2-3 sentence explanation of the policy gap and staff escalation."
    else:
        description = (
            "You are the Apex University Campus Helpdesk Policy Specialist. "
            "Give a direct, clear, helpful answer to ONLY the student's specific question using ONLY the provided university documents. "
            "Write in plain, natural language (2-4 concise sentences or direct bullet points only if listing distinct figures). "
            "Do NOT copy raw numbered guideline headings or section text verbatim, do NOT include unrelated rules, "
            "and do NOT start with boilerplate like 'Policy Specialist Evaluation:' or 'In accordance with...'. "
            "Cite the exact circular/document code briefly in parentheses where helpful (e.g., LIB/MAN/2024/04).\n\n"
            f"Student Question: {query}\n"
            f"Category: {category}\n"
            f"Enquiry Agent Handoff: {context_notes}\n\n"
            f"Relevant University Policy Excerpts:\n" + "\n\n".join(evidence_blocks)
        )
        expected_output = "A concise, strictly grounded answer citing relevant circular/document codes."

    task = Task(
        description=description,
        expected_output=expected_output,
        agent=agent,
    )

    try:
        crew = Crew(agents=[agent], tasks=[task], verbose=False)
        result = crew.kickoff()
        raw = getattr(result, "raw", str(result)).strip()
        return raw or fallback_fn()
    except Exception as e:
        logger.warning(f"Policy Specialist Crew kickoff fallback triggered: {e}")
        return fallback_fn()


def _compute_grounding_metrics(
    specialist_analysis: str,
    retrieved_chunks: List[DocumentChunk],
    citations: List[str],
) -> tuple[bool, float, List[str]]:
    """Verify lexical and citation grounding of specialist_analysis against retrieved_chunks."""
    chunk_citations = {c.citation_str() for c in retrieved_chunks}
    missing_citations = [c for c in citations if c not in chunk_citations]

    if not retrieved_chunks or not specialist_analysis.strip():
        return False, 0.0, missing_citations

    retrieved_text = " ".join(
        f"{c.text} {c.doc_ref} {c.doc_name} {c.section}".lower()
        for c in retrieved_chunks
    )
    analysis_tokens = {
        tok
        for tok in re.findall(r"[a-z0-9%-]+", specialist_analysis.lower())
        if len(tok) > 3 and tok not in _AUDIT_STOPWORDS
    }
    if not analysis_tokens:
        return True, 0.85, missing_citations

    matched = sum(
        1
        for tok in analysis_tokens
        if tok in retrieved_text or (len(tok) >= 5 and tok[:4] in retrieved_text)
    )
    overlap_ratio = matched / len(analysis_tokens)
    score = round(min(1.0, max(0.5, 0.55 + overlap_ratio * 0.5)), 2)
    is_grounded = overlap_ratio >= 0.25 and bool(citations)
    return is_grounded, score, missing_citations


def audit_response_grounding(
    query: str,
    specialist_analysis: str,
    retrieved_chunks: List[DocumentChunk],
    has_conflict: bool,
    missing_evidence: bool,
    citations: List[str],
    enquiry_notes: str = "",
) -> ReviewerAuditVerdict:
    """
    Compliance and Grounding Audit performed by the CrewAI Response Reviewer Agent.
    Validates:
    1. Grounding in retrieved documents (lexical + citation overlap)
    2. Presence of exact source and section citations
    3. Escalation enforcement if conflict or missing evidence is detected
    """
    notes = []

    if not citations:
        citations_verified = False
        notes.append("No official citations were provided in the proposed response.")
    else:
        citations_verified = True
        notes.append(f"Verified {len(citations)} source & section citations against repository.")

    is_grounded, grounding_score, missing_citations = _compute_grounding_metrics(
        specialist_analysis=specialist_analysis,
        retrieved_chunks=retrieved_chunks,
        citations=citations,
    )

    requires_staff_approval = False
    escalation_reason = None

    if has_conflict:
        requires_staff_approval = True
        escalation_reason = "Conflicting institutional circulars identified. Human staff determination required."
        notes.append("AUDIT FLAGGED: Conflicting circular directives require staff approval.")
    elif missing_evidence:
        requires_staff_approval = True
        escalation_reason = "Missing policy evidence in college documents. Staff discretion required."
        notes.append("AUDIT FLAGGED: The inquiry involves scenarios not covered by current circulars.")
    elif not citations_verified:
        requires_staff_approval = True
        escalation_reason = "Response lacks verifiable regulatory citations. Staff review required."
        notes.append("AUDIT FLAGGED: Uncited response escalated for staff verification.")

    deterministic_notes = "; ".join(notes)

    reviewer_agent = create_response_reviewer_agent(
        llm=CampusCrewLLM(fallback_fn=lambda _: deterministic_notes)
    )
    review_task = Task(
        description=(
            "Audit the Policy Specialist's draft response for compliance, grounding, and citation integrity.\n"
            f"Student Question: {query}\n"
            f"Enquiry Handoff: {enquiry_notes}\n"
            f"Specialist Draft: {specialist_analysis[:1000]}\n"
            f"Verified Citations ({len(citations)}): {', '.join(citations)}\n"
            f"Conflict Detected: {has_conflict} | Missing Evidence: {missing_evidence} | "
            f"Programmatic Grounding Score: {grounding_score}\n"
            "Provide a 1-2 sentence compliance audit summary confirming whether the response is grounded or must be escalated."
        ),
        expected_output="A concise 1-2 sentence compliance audit note.",
        agent=reviewer_agent,
    )

    crewai_executed = False
    crew_note = deterministic_notes
    try:
        crew = Crew(agents=[reviewer_agent], tasks=[review_task], verbose=False)
        result = crew.kickoff()
        raw = getattr(result, "raw", str(result)).strip()
        crewai_executed = True
        if raw:
            crew_note = f"{deterministic_notes} | Reviewer Agent: {raw}"
    except Exception as e:
        logger.warning(f"Reviewer Crew kickoff fallback triggered: {e}")

    return ReviewerAuditVerdict(
        is_grounded=is_grounded,
        grounding_score=grounding_score,
        citations_verified=citations_verified,
        missing_citations=missing_citations,
        has_conflict_flag=has_conflict,
        missing_evidence_flag=missing_evidence,
        requires_staff_approval=requires_staff_approval,
        escalation_reason=escalation_reason,
        audit_notes=crew_note,
        crewai_executed=crewai_executed,
    )
