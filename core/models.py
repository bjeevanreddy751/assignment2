"""
Core Data Models and Schemas
"""
from typing import List, Optional, Dict, Any
from pydantic import BaseModel, Field
from datetime import datetime
import uuid

class DocumentChunk(BaseModel):
    chunk_id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    text: str
    doc_name: str
    doc_title: str
    doc_ref: str
    category: str
    section: str
    effective_date: str = ""

    def citation_str(self) -> str:
        return f"[{self.doc_name} | {self.doc_ref} | {self.section}]"

class RetrievalResult(BaseModel):
    query: str
    chunks: List[DocumentChunk]
    category_detected: str

class A2ATaskRequest(BaseModel):
    task_id: str = Field(default_factory=lambda: f"task-{uuid.uuid4().hex[:8]}")
    sender: str = "Enquiry-Agent"
    recipient: str = "Policy-Specialist-Agent"
    query: str
    category: str
    retrieved_evidence: List[Dict[str, Any]]
    context_notes: str = ""

class A2ATaskResponse(BaseModel):
    task_id: str
    status: str = "COMPLETED"
    specialist_name: str = "Apex University Policy Specialist"
    policy_analysis: str
    applicable_rules: List[str] = Field(default_factory=list)
    has_conflict: bool = False
    conflicting_circulars: List[str] = Field(default_factory=list)
    conflict_summary: str = ""
    missing_evidence: bool = False
    missing_evidence_details: str = ""
    recommendation: str = ""
    citations: List[str] = Field(default_factory=list)
    timestamp: str = Field(default_factory=lambda: datetime.now().isoformat())

class ReviewerAuditVerdict(BaseModel):
    is_grounded: bool = True
    grounding_score: float = 1.0
    citations_verified: bool = True
    missing_citations: List[str] = Field(default_factory=list)
    has_conflict_flag: bool = False
    missing_evidence_flag: bool = False
    requires_staff_approval: bool = False
    escalation_reason: Optional[str] = None
    audit_notes: str = ""
    crewai_executed: bool = True

class StudentEnquiry(BaseModel):
    query_id: str = Field(default_factory=lambda: f"ENQ-{uuid.uuid4().hex[:6].upper()}")
    student_id: str = "STU-2024-9812"
    student_name: str = "Alex Mercer"
    student_email: str = "alex.mercer@test.campus.edu"
    question: str
    category: Optional[str] = None
    submitted_at: str = Field(default_factory=lambda: datetime.now().isoformat())

class StaffApprovalAction(BaseModel):
    query_id: str
    approved: bool
    staff_officer_name: str
    staff_decision_notes: str
    overridden_response: Optional[str] = None
    approved_at: str = Field(default_factory=lambda: datetime.now().isoformat())

class EmailDeliveryProof(BaseModel):
    verified: bool
    message_id: str
    recipient: str
    subject: str
    received_at: str
    sender: str
    body_snippet: str
    citations_verified: List[str] = Field(default_factory=list)
    sha256_hash: str
