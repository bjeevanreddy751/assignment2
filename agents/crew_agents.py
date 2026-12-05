"""
CrewAI Agents for Campus Helpdesk
Defines:
1. Enquiry Agent (Frontline categorization & RAG query formulation)
2. Policy Specialist Agent (Institutional policy analysis & conflict detection)
3. Response Reviewer Agent (Grounding audit, citation verification & approval escalation)
"""
from typing import Dict, Any, List
from crewai import Agent
from core.llm_provider import llm_provider

def create_enquiry_agent() -> Agent:
    return Agent(
        role="Frontline Campus Enquiry Specialist",
        goal="Understand incoming student queries regarding attendance, exams, fees, and library rules, categorize intent, and extract key entities for RAG retrieval.",
        backstory=(
            "You are the primary point of contact at the Apex University Helpdesk. "
            "You excel at analyzing student questions, identifying the regulatory category, "
            "and coordinating with retrieval systems to fetch exact clauses."
        ),
        verbose=False,
        llm=None
    )

def create_policy_specialist_agent() -> Agent:
    return Agent(
        role="Apex University Policy Specialist",
        goal="Audit retrieved college regulations and circulars, detect contradictory circulars, identify policy gaps, and formulate grounded interpretations.",
        backstory=(
            "You are a senior institutional policy advisor at Apex University. "
            "You have encyclopedic knowledge of university circulars and notices. "
            "You actively cross-reference older regulations with newly issued circulars, "
            "flagging discrepancies and escalating ambiguous matters to human administration."
        ),
        verbose=False,
        llm=None
    )

def create_response_reviewer_agent() -> Agent:
    return Agent(
        role="Helpdesk Compliance & Response Reviewer",
        goal="Audit draft responses against retrieved passages for strict grounding, verify citations (source and section/page), ensure flagged conflicts are escalated, and make approval decisions.",
        backstory=(
            "You are the University Quality and Legal Compliance Reviewer. "
            "You guarantee that no student receives ungrounded advice. "
            "You verify that every factual statement cites official document reference and section. "
            "If conflicting circulars or missing evidence exist, you strictly mandate human staff approval."
        ),
        verbose=False,
        llm=None
    )
