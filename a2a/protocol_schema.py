"""
A2A (Agent-to-Agent) Protocol Schema and Message Envelopes
Compliant with Agent-to-Agent Communication Specification
"""
from typing import List, Dict, Any, Optional
from pydantic import BaseModel, Field
from datetime import datetime
import uuid

class A2AAgentCard(BaseModel):
    name: str = "apex-policy-specialist"
    role: str = "Policy Specialist Agent"
    version: str = "1.0.0"
    protocol_version: str = "a2a-v1"
    description: str = "Dedicated microservice agent for college policy interpretation and conflicting circular auditing."
    capabilities: List[str] = [
        "policy_interpretation",
        "conflict_detection",
        "gap_identification",
        "circular_cross_reference",
        "escalation_recommendation"
    ]
    endpoint: str = "http://127.0.0.1:8001/a2a/v1/tasks/send"
    status: str = "ACTIVE"
    pid: int = 0

class A2AMessageEnvelope(BaseModel):
    message_id: str = Field(default_factory=lambda: f"msg-{uuid.uuid4().hex[:10]}")
    timestamp: str = Field(default_factory=lambda: datetime.now().isoformat())
    sender: str
    recipient: str
    action: str = "consult_policy"
    payload: Dict[str, Any]

class A2AConflictReport(BaseModel):
    has_conflict: bool
    conflicting_circulars: List[str] = Field(default_factory=list)
    conflict_summary: str = ""
    conflicting_clauses: List[Dict[str, str]] = Field(default_factory=list)

class A2APolicyConsultationResponse(BaseModel):
    message_id: str
    in_response_to: str
    status: str = "SUCCESS"
    specialist_pid: int
    policy_analysis: str
    applicable_rules: List[str]
    conflict_report: A2AConflictReport
    missing_evidence: bool = False
    missing_evidence_details: str = ""
    recommendation: str
    citations: List[str]
    timestamp: str = Field(default_factory=lambda: datetime.now().isoformat())
