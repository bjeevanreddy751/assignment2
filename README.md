# Campus Helpdesk Assistant 🎓
> An intelligent multi-agent campus advisory system built with **CrewAI**, **LangGraph**, the **A2A (Agent-to-Agent) Protocol**, and **n8n** workflow automation. Answers student queries on attendance, examinations, fees, and library regulations using official college documents with strict citation grounding, conflicting circular detection, human-in-the-loop staff escalation, and real email receipt verification.

**Repository URL**: [https://github.com/Harshavardhan0507/AGENTIC_2.git](https://github.com/Harshavardhan0507/AGENTIC_2.git)

---

## 📑 Table of Contents
1. [The Problem](#1-the-problem)
2. [Agent Roles & Collaborations (CrewAI)](#2-agent-roles--collaborations-crewai)
3. [Architecture & Workflow State Machine (LangGraph)](#3-architecture--workflow-state-machine-langgraph)
4. [A2A Protocol & Cross-Process Communication](#4-a2a-protocol--cross-process-communication)
5. [Sample Documents & Knowledge Base](#5-sample-documents--knowledge-base)
6. [Exported n8n Automation Workflow](#6-exported-n8n-automation-workflow)
7. [Evidence Showcase](#7-evidence-showcase)
   - [7.1 Evidence of RAG Citations](#71-evidence-of-rag-citations)
   - [7.2 Evidence of Real A2A Exchange (Across OS Processes)](#72-evidence-of-real-a2a-exchange-across-os-processes)
   - [7.3 Evidence of Conflicting Circular Handling](#73-evidence-of-conflicting-circular-handling)
   - [7.4 Evidence of Human-in-the-Loop Staff Approval](#74-evidence-of-human-in-the-loop-staff-approval)
   - [7.5 Evidence of Received Real Email & Cryptographic Verification](#75-evidence-of-received-real-email--cryptographic-verification)
8. [Setup, Dependencies & Run Instructions](#8-setup-dependencies--run-instructions)
9. [Automated Verification & Test Suite](#9-automated-verification--test-suite)

---

## 1. The Problem

University students frequently seek clarity on crucial administrative topics:
- **Attendance**: Minimum thresholds, condonation criteria, medical certificates, debarment.
- **Examinations**: Hall ticket issuance eligibility, supplementary exam rules, re-evaluation timelines, and fees.
- **Fees**: Semester payment deadlines, late fine tiers, installment eligibility, and course withdrawal refunds.
- **Library Rules**: Borrowing quotas, loan periods, overdue fines, and e-resource access.

In practical university operations:
1. **Conflicting Circulars**: Universities frequently issue administrative circulars, temporary notices, or emergency waivers (e.g. revised condonation thresholds or late payment grace periods) that directly contradict standing base regulations. Traditional RAG systems often hallucinate or blend contradictory statements.
2. **Missing Evidence & Regulatory Gaps**: Students sometimes ask about scenarios that existing documents do not address (e.g., mid-semester withdrawal fee refunds). Automated bots typically speculate instead of admitting policy gaps.
3. **Accountability & Email Verification**: Automated advice delivered to students requires human sign-off for borderline cases, and delivery cannot rely on a naive "send-node success" flag—actual message delivery into the student's inbox must be physically verified.

The **Campus Helpdesk Assistant** solves this through a tri-agent architecture, cross-process A2A audit, LangGraph routing, human-in-the-loop staff escalation, n8n integration, and cryptographic inbox receipt verification.

---

## 2. Agent Roles & Collaborations (CrewAI)

The system deploys three distinct, specialized agents:

| Agent Name | CrewAI Role | Goal | Key Responsibilities |
| :--- | :--- | :--- | :--- |
| **Enquiry Agent** | Frontline Campus Enquiry Specialist | Categorize inquiry, formulate semantic queries, and gather official passages using hybrid RAG. | • Natural language understanding<br>• Domain classification (attendance, exams, fees, library)<br>• Entity extraction & ChromaDB hybrid retrieval |
| **Policy Specialist Agent** | Apex University Policy Specialist | Rigorously audit regulations, evaluate amendments, detect conflicting circular directives, and identify policy gaps. | • Runs in an **isolated OS process** (Port 8001)<br>• Reached via **A2A Protocol**<br>• Cross-circular conflict analysis<br>• Policy gap identification |
| **Response Reviewer Agent** | Helpdesk Compliance & Grounding Reviewer | Audit proposed responses against retrieved passages for strict grounding, verify citations, and enforce staff approval. | • Grounding verification score<br>• Format citation verification `[doc \| ref \| section]`<br>• Mandates human approval for conflicts or gaps |

---

## 3. Architecture & Workflow State Machine (LangGraph)

The system is coordinated via a compiled **LangGraph StateGraph** managing a shared `CampusHelpdeskState`:

```mermaid
flowchart TD
    Start([Student Enquiry]) --> EnquiryNode["1. Enquiry Intake Node\n(CrewAI Enquiry Agent + ChromaDB RAG)"]
    EnquiryNode --> A2ANode["2. A2A Protocol Consultation Node\n(HTTP to Policy Specialist in Separate Process :8001)"]
    A2ANode --> ReviewerNode["3. Response Reviewer Node\n(CrewAI Reviewer Agent: Grounding & Citation Audit)"]
    
    ReviewerNode --> RouterDecision{Router: Requires Staff Approval?\n(Conflict Flag OR Missing Evidence?)}
    
    RouterDecision -->|YES: Conflict / Gap Detected| StaffNode["4A. Escalate to Staff Node\n(Status: AWAITING_STAFF_APPROVAL)"]
    RouterDecision -->|NO: Unambiguous| FinalizeNode["4B. Finalize Grounded Response\n(Status: RESOLVED)"]
    
    StaffNode --> StaffPortal["Human Staff Adjudication Portal\n(Dean / Registrar Review & Override)"]
    StaffPortal -->|Staff Approval Applied| ApprovedStatus["Status: APPROVED_BY_STAFF"]
    ApprovedStatus --> Dispatcher
    
    FinalizeNode --> Dispatcher["Real SMTP Dispatcher (:1025)"]
    Dispatcher --> TestInbox[("Physical Test Inbox\n(test_inbox/*.json, *.eml)")]
    TestInbox --> Verifier["Receipt Verifier\n(SHA-256 Hash + Citation Extraction)"]
    Verifier --> Ledger[("n8n Audit Ledger\nlogs/n8n_outcomes.jsonl")]
```

---

## 4. A2A Protocol & Cross-Process Communication

To guarantee architectural separation of concerns, the **Policy Specialist** runs in a completely separate operating system process listening on `http://127.0.0.1:8001`:

- **Agent Discovery Endpoint (`GET /a2a/v1/agent-info`)**:
  Exposes the formal `A2AAgentCard` declaring protocol version (`a2a-v1`), role, capabilities (`policy_interpretation`, `conflict_detection`, `gap_identification`, `circular_cross_reference`), and runtime OS Process ID (`pid`).
- **Task Execution Endpoint (`POST /a2a/v1/tasks/send`)**:
  Receives an `A2AMessageEnvelope` with the query, domain, and retrieved chunks from the Enquiry Agent; returns an `A2APolicyConsultationResponse` with conflict analysis and citations.

---

## 5. Sample Documents & Knowledge Base

Official documents in `college_docs/`:

| Document Name | Reference Number | Effective Date | Category | Key Provisions & Deliberate Scenarios |
| :--- | :--- | :--- | :--- | :--- |
| `attendance_rules_2024.md` | `REG/ACAD/2024/01` | July 1, 2024 | Attendance | 75% minimum attendance; 65%-74% condonable on medical grounds at **INR 500** fee. |
| `attendance_circular_revision_2025.md` | `CIRCULAR NO. REG/2025/ATT-04` | Feb 10, 2025 | Attendance (Special Revision) | **Conflicting Circular**: Supersedes 2024 rules; raises minimum condonation threshold to **70%**; fee increased to **INR 1,500**; government hospital certificate required within 3 days. |
| `examination_regulations.md` | `EXAM/REG/2024/02` | August 1, 2024 | Examinations | Digital hall ticket eligibility (fee clearance + 75% attendance); supplementary exams (INR 800/course); re-evaluation window (10 days, INR 750). |
| `fee_structure_and_payment_policy.md` | `FIN/POL/2024/03` | June 15, 2024 | Fees & Financial | Deadlines: Aug 15 (Fall) / Jan 15 (Spring); late fine schedule (INR 500 / INR 1,500); installments for income < INR 3 LPA. **Policy Gap**: Mid-semester voluntary withdrawal refund is unaddressed. |
| `fee_circular_late_waiver_conflicting.md` | `CIRCULAR NO. FIN/2025/EX-02` | Jan 16, 2025 | Fees (Special Exemption) | **Conflicting Circular**: Emergency waiver of all late fees up to Jan 31, 2025 due to banking portal upgrades. |
| `library_rules_and_regulations.md` | `LIB/MAN/2024/04` | August 1, 2024 | Library | Borrowing quotas (UG: 4 books / 14 days; PG: 6 books / 28 days); overdue fine (INR 5/day then INR 10/day); OPAC renewal. |

---

## 6. Exported n8n Automation Workflow

The complete, ready-to-import n8n workflow file is located at `n8n/campus_helpdesk_workflow.json`.

```
[Webhook: Student Enquiry] ──> [HTTP: Trigger LangGraph] ──> [HTTP: Log Initial Outcome]
                                                                        │
                                                         ┌──────────────┴──────────────┐
                                                         ▼                             ▼
                                              [Requires Staff Approval?]       [Auto-Resolved]
                                                         │                             │
                                               (Yes) ────┴──── (No)                    │
                                                 ▼              ▼                      ▼
                                      [Wait for Approval]  [Send SMTP Email] ──> [Verify Receipt]
                                                 │              ▲                      │
                                      [Apply Staff Ruling]──────┘                      ▼
                                                                             [Log Final Proof]
```

### Key n8n Workflow Nodes:
1. **Receive Student Enquiry** (`n8n-nodes-base.webhook`): Listens at `http://localhost:5678/webhook/helpdesk-enquiry`.
2. **Trigger Helpdesk Workflow** (`n8n-nodes-base.httpRequest`): POSTs payload to `http://127.0.0.1:8000/api/n8n/trigger`.
3. **Log Initial Outcome** (`n8n-nodes-base.httpRequest`): Archives run status to `http://127.0.0.1:8000/api/n8n/log`.
4. **Check Staff Approval Required** (`n8n-nodes-base.if`): Evaluates `{{ $json.requires_staff_approval }} == true`.
5. **Wait For Staff Approval** (`n8n-nodes-base.webhook`): Pauses for human adjudication at `http://localhost:5678/webhook/staff-approval-callback`.
6. **Apply Staff Decision** (`n8n-nodes-base.httpRequest`): POSTs ruling to `/api/enquiries/{query_id}/approve`.
7. **Verify Inbox Physical Receipt** (`n8n-nodes-base.httpRequest`): Calls `/api/inbox/verify/{query_id}` to confirm arrival.
8. **Log Final Verified Delivery** (`n8n-nodes-base.httpRequest`): Archives SHA-256 proof token into audit ledger.

---

## 7. Evidence Showcase

### 7.1 Evidence of RAG Citations
Every response cites the exact document filename, reference number, and section name:

```text
Official Policy Citations & Regulatory References:
  • [attendance_rules_2024.md | REG/ACAD/2024/01 | Section 2: Shortage of Attendance and Condonation Criteria]
  • [attendance_circular_revision_2025.md | CIRCULAR NO. REG/2025/ATT-04 | Section 1: Supersession of Previous Condonation Norms]
  • [attendance_circular_revision_2025.md | CIRCULAR NO. REG/2025/ATT-04 | Section 2: Revised Condonation Application Fee and Documentation]
  • [attendance_rules_2024.md | REG/ACAD/2024/01 | Section 3: Debarment and Detention]
```

---

### 7.2 Evidence of Real A2A Exchange (Across OS Processes)

**1. Discovery Handshake (`GET /a2a/v1/agent-info`)**:
```json
{
  "name": "apex-policy-specialist",
  "role": "Policy Specialist Agent",
  "version": "1.0.0",
  "protocol_version": "a2a-v1",
  "description": "Dedicated microservice agent for college policy interpretation and conflicting circular auditing.",
  "capabilities": [
    "policy_interpretation",
    "conflict_detection",
    "gap_identification",
    "circular_cross_reference",
    "escalation_recommendation"
  ],
  "endpoint": "http://127.0.0.1:8001/a2a/v1/tasks/send",
  "status": "ACTIVE",
  "pid": 22980
}
```

**2. A2A Task Request Envelope (`POST /a2a/v1/tasks/send`)**:
```json
{
  "message_id": "msg-7d84a3b190",
  "timestamp": "2026-11-30T18:57:01.120",
  "sender": "Enquiry-Agent",
  "recipient": "apex-policy-specialist",
  "action": "consult_policy",
  "payload": {
    "query": "Can I get condonation for 68% attendance on medical grounds and what is the fee?",
    "category": "attendance",
    "retrieved_evidence": [
      {
        "doc_name": "attendance_rules_2024.md",
        "doc_ref": "REG/ACAD/2024/01",
        "section": "Section 2: Shortage of Attendance and Condonation Criteria"
      },
      {
        "doc_name": "attendance_circular_revision_2025.md",
        "doc_ref": "CIRCULAR NO. REG/2025/ATT-04",
        "section": "Section 1: Supersession of Previous Condonation Norms"
      }
    ]
  }
}
```

**3. A2A Task Response Envelope**:
```json
{
  "message_id": "resp-msg-7d84a3b190",
  "in_response_to": "msg-7d84a3b190",
  "status": "SUCCESS",
  "specialist_pid": 22980,
  "policy_analysis": "ALERT: Conflicting circulars detected in official records...",
  "conflict_report": {
    "has_conflict": true,
    "conflicting_circulars": [
      "REG/ACAD/2024/01 (Section 2: Condonation between 65%-74% allowed with INR 500 fee)",
      "CIRCULAR NO. REG/2025/ATT-04 (Section 1 & 2: Stricter threshold of minimum 70%, INR 1,500 fee, 3-day filing window)"
    ],
    "conflict_summary": "Regulatory Conflict Detected: Regulation REG/ACAD/2024/01 permits condonation down to 65% with a fee of INR 500. However, subsequent Circular REG/2025/ATT-04 supersedes this by imposing a strict 70% floor and increasing the fee to INR 1,500."
  },
  "recommendation": "Escalate to University Staff Review Committee for authoritative adjudication."
}
```

---

### 7.3 Evidence of Conflicting Circular Handling

Terminal audit log from live execution:
```text
================================================================================
 SCENARIO 2: CONFLICTING CIRCULARS (ATTENDANCE CONDONATION 2024 VS 2025)
================================================================================
Student: Stefan Salvatore | Query: "Can I get condonation for 68% attendance on medical grounds and what is the fee?"

✔ Enquiry Category: ATTENDANCE
⚠️ A2A Specialist Conflict Flag: True
  Conflict Summary: Regulatory Conflict Detected: Regulation REG/ACAD/2024/01 permits condonation down to 65% with a fee of INR 500. However, subsequent Circular REG/2025/ATT-04 supersedes this by imposing a strict 70% floor and increasing the fee to INR 1,500.
  Conflicting Circular Clauses:
    - REG/ACAD/2024/01 (Section 2: Condonation between 65%-74% allowed with INR 500 fee)
    - CIRCULAR NO. REG/2025/ATT-04 (Section 1 & 2: Stricter threshold of minimum 70%, INR 1,500 fee, 3-day filing window)

✔ LangGraph Routing: Status = AWAITING_STAFF_APPROVAL (Requires Staff Approval: True)
  Notice: Workflow safely held at Approval Gateway to prevent student misinformation.
```

---

### 7.4 Evidence of Human-in-the-Loop Staff Approval

Staff adjudication execution log:
```text
================================================================================
 SCENARIO 2 (CONTINUED): STAFF STANDING COMMITTEE ADJUDICATION
================================================================================
Staff Officer: Dr. Sarah Jenkins (Dean of Academic Affairs)
Ruling: "Standing Committee Ratification: Borderline case approved provisionally under transitional waiver. Student granted medical condonation subject to payment of INR 1,500 fee and submission of hospital discharge slip."

✔ Workflow Status Updated: APPROVED_BY_STAFF
```

---

### 7.5 Evidence of Received Real Email & Cryptographic Verification

Stored email record in `test_inbox/` delivered over real SMTP (`127.0.0.1:1025`):
```json
{
  "message_id": "MSG-20261130185706-283a52a9",
  "sender": "helpdesk@campus.edu",
  "recipients": [
    "stefan.salvatore@test.campus.edu"
  ],
  "subject": "Apex Helpdesk Resolution (Staff Approved): [ENQ-D54139]",
  "received_at": "2026-11-30T18:57:06.418290",
  "peer": "127.0.0.1:62104",
  "raw_sha256": "283a52a9629eecbb19a86a60be6d11629853a5c1eebe143b8110b98eb6c78a05",
  "body": "Dear Stefan Salvatore,\n\nRegarding your attendance inquiry: 'Can I get condonation for 68% attendance on medical grounds and what is the fee?'\n\nOFFICIAL STAFF DETERMINATION (Approved by Dr. Sarah Jenkins (Dean of Academic Affairs)):\nStanding Committee Ratification: Borderline case approved provisionally under transitional waiver. Student granted medical condonation subject to payment of INR 1,500 fee and submission of hospital discharge slip.\n\nOfficial Regulatory Citations & Circular References:\n• [attendance_rules_2024.md | REG/ACAD/2024/01 | Section 2: Shortage of Attendance and Condonation Criteria]\n• [attendance_circular_revision_2025.md | CIRCULAR NO. REG/2025/ATT-04 | Section 1: Supersession of Previous Condonation Norms]\n• [attendance_circular_revision_2025.md | CIRCULAR NO. REG/2025/ATT-04 | Section 2: Revised Condonation Application Fee and Documentation]\n• [attendance_rules_2024.md | REG/ACAD/2024/01 | Section 3: Debarment and Detention]\n\nSincerely,\nDr. Sarah Jenkins (Dean of Academic Affairs), Office of Student Affairs & Academic Registrar"
}
```

**Delivery Receipt Proof generated by Verifier**:
```text
✔ Delivery Receipt Verified in Test Inbox: True
  Message ID: MSG-20261130185706-283a52a9
  Recipient: stefan.salvatore@test.campus.edu
  SHA256 Checksum: 283a52a9629eecbb19a86a60be6d11629853a5c1eebe143b8110b98eb6c78a05
  Regulatory Citations Confirmed in Email: 4
```

---

## 8. Setup, Dependencies & Run Instructions

### 8.1 Environment Setup
```powershell
# 1. Clone repository
git clone https://github.com/Harshavardhan0507/AGENTIC_2.git
cd AGENTIC_2

# 2. Create and activate virtual environment
python -m venv .venv
.\.venv\Scripts\activate

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment variables (optional: built-in engine works without API keys)
cp .env.example .env
```

### 8.2 Launch All Services
```powershell
python start_services.py
```
- **Streamlit Web UI**: [http://localhost:8501](http://localhost:8501)
- **FastAPI Interactive Docs**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **A2A Specialist Microservice**: [http://localhost:8001/a2a/v1/agent-info](http://localhost:8001/a2a/v1/agent-info)
- **Test SMTP Server**: `127.0.0.1:1025`

### 8.3 Run End-to-End Live Demo
```powershell
python run_demo.py
```

### 8.4 Run Automated n8n Simulation
```powershell
python n8n/simulate_n8n_flow.py
```

---

## 9. Automated Verification & Test Suite

Run all unit, A2A cross-process, workflow routing, and integration tests:

```powershell
python -m pytest tests/ -v
```

```text
tests/test_a2a.py::test_a2a_service_discovery PASSED                     [  7%]
tests/test_a2a.py::test_a2a_attendance_conflict_detection PASSED         [ 14%]
tests/test_a2a.py::test_a2a_fee_waiver_conflict_detection PASSED         [ 21%]
tests/test_a2a.py::test_a2a_missing_evidence_detection PASSED            [ 28%]
tests/test_integration.py::test_smtp_send_and_receipt_verification PASSED [ 35%]
tests/test_integration.py::test_n8n_trigger_and_logging_endpoints PASSED [ 42%]
tests/test_rag.py::test_document_ingestion_and_chunk_count PASSED        [ 50%]
tests/test_rag.py::test_chunk_citation_format PASSED                     [ 57%]
tests/test_rag.py::test_hybrid_retrieval_library PASSED                  [ 64%]
tests/test_rag.py::test_hybrid_retrieval_conflicting_attendance PASSED   [ 71%]
tests/test_workflow.py::test_workflow_unambiguous_resolution PASSED      [ 78%]
tests/test_workflow.py::test_workflow_conflicting_circular_escalation PASSED [ 85%]
tests/test_workflow.py::test_workflow_missing_evidence_escalation PASSED [ 92%]
tests/test_workflow.py::test_workflow_staff_approval_transition PASSED   [100%]
======================= 14 passed in 19.54s ========================
```
