"""
CrewAI Agents for Campus Helpdesk
Defines:
1. Enquiry Agent (Frontline categorization & RAG query formulation)
2. Policy Specialist Agent (Institutional policy analysis & conflict detection)
3. Response Reviewer Agent (Grounding audit, citation verification & approval escalation)
"""
import os
from typing import Any, Callable, Dict, List, Optional

os.environ.setdefault("CREWAI_DISABLE_TELEMETRY", "true")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")

from crewai import Agent, BaseLLM
from pydantic import PrivateAttr
from core.llm_provider import llm_provider


class CampusCrewLLM(BaseLLM):
    """
    CrewAI BaseLLM adapter backed by core.llm_provider with deterministic local fallback.
    Allows CrewAI Agents, Tasks, and Crews to execute both with live LLM APIs
    (Gemini, OpenAI, Groq, Ollama) and in offline/local RAG synthesis mode.
    """

    model: str = "campus-helpdesk-llm"
    provider: str = "campus-provider"
    _fallback_fn: Optional[Callable[[str], str]] = PrivateAttr(default=None)

    def __init__(
        self,
        model: str = "campus-helpdesk-llm",
        fallback_fn: Optional[Callable[[str], str]] = None,
        **kwargs: Any,
    ):
        super().__init__(model=model, **kwargs)
        self._fallback_fn = fallback_fn

    def get_input_tokens_count(
        self,
        messages: Any,
        tools: Any = None,
        response_model: Any = None,
    ) -> int:
        if isinstance(messages, str):
            return max(1, (len(messages) + 3) // 4)
        total = sum(len(str(m.get("content", ""))) for m in messages if isinstance(m, dict))
        return max(1, (total + 3) // 4)

    def call(
        self,
        messages: str | List[Dict[str, Any]],
        tools: Optional[List[Dict[str, Any]]] = None,
        callbacks: Optional[List[Any]] = None,
        available_functions: Optional[Dict[str, Any]] = None,
        **kwargs: Any,
    ) -> str:
        if isinstance(messages, str):
            system_prompt = ""
            user_prompt = messages
        else:
            system_parts = []
            user_parts = []
            for msg in messages:
                role = str(msg.get("role", "user")).lower()
                content = str(msg.get("content", "")).strip()
                if not content:
                    continue
                if role == "system":
                    system_parts.append(content)
                else:
                    user_parts.append(content)
            system_prompt = "\n\n".join(system_parts)
            user_prompt = "\n\n".join(user_parts)

        generated = llm_provider.generate(user_prompt, system_prompt=system_prompt)
        if generated:
            return generated

        if self._fallback_fn is not None:
            return self._fallback_fn(user_prompt)

        return "Completed task using local campus policy context."


def create_enquiry_agent(llm: Optional[BaseLLM] = None) -> Agent:
    return Agent(
        role="Frontline Campus Enquiry Specialist",
        goal="Understand incoming student queries regarding attendance, exams, fees, and library rules, categorize intent, and extract key entities for RAG retrieval.",
        backstory=(
            "You are the primary point of contact at the Apex University Helpdesk. "
            "You excel at analyzing student questions, identifying the regulatory category, "
            "and coordinating with retrieval systems to fetch exact clauses."
        ),
        verbose=False,
        allow_delegation=False,
        llm=llm or CampusCrewLLM(),
    )


def create_policy_specialist_agent(llm: Optional[BaseLLM] = None) -> Agent:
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
        allow_delegation=False,
        llm=llm or CampusCrewLLM(),
    )


def create_response_reviewer_agent(llm: Optional[BaseLLM] = None) -> Agent:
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
        allow_delegation=False,
        llm=llm or CampusCrewLLM(),
    )
