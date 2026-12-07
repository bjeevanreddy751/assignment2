# n8n Automation Workflow Guide: Campus Helpdesk Assistant

This document outlines the n8n automation integration for the **Campus Helpdesk Assistant**.

---

## Architecture & Integration Flow

The n8n workflow coordinates external enquiry ingestion, triggers the LangGraph routing agent, logs execution outcomes, pauses for human staff approval on conflicting circulars or missing evidence, sends the real email over SMTP, and verifies receipt in the test inbox.

```
+----------------------------+
| 1. Student Enquiry Webhook  |
+--------------+-------------+
               |
               v
+----------------------------+
| 2. Trigger LangGraph via   |
|    POST /api/n8n/trigger   |
+--------------+-------------+
               |
               v
+----------------------------+
| 3. Log Outcome to Ledger   |
|    POST /api/n8n/log       |
+--------------+-------------+
               |
               v
+----------------------------+
| 4. IF requires_staff_appr? |
+-------+------------+-------+
        |            |
   (Yes)|            |(No)
        v            |
+------------------+ |
| 5. Wait for Staff| |
|    Approval      | |
+-------+----------+ |
        |            |
        v            |
+------------------+ |
| 6. Apply Decision| |
|    & Send Email  | |
+-------+----------+ |
        |            |
        +----+-------+
             |
             v
+----------------------------+
| 7. Verify Inbox Receipt    |
|    GET /api/inbox/verify   |
|    (Reject send-only state)|
+--------------+-------------+
               |
               v
+----------------------------+
| 8. Archive Delivery Proof  |
|    with SHA256 & Citations |
+----------------------------+
```

---

## How to Import and Run the Workflow in n8n

1. **Start the Helpdesk Backend & A2A Services**:
   ```bash
   python start_services.py
   ```

2. **Launch n8n**:
   ```bash
   n8n start
   ```
   Open your browser to [http://localhost:5678](http://localhost:5678).

3. **Import Workflow & Configure SMTP Credential**:
   - In n8n, go to **Workflows** -> **Import from File** and select `n8n/campus_helpdesk_workflow.json`.
   - Open the **Send Email via SMTP** node and attach an **SMTP** credential pointing to the local test inbox server:
     - **Host**: `127.0.0.1`
     - **Port**: `1025`
     - **SSL/TLS**: Off (Leave username/password blank)
   - Activate (Publish) the workflow.

4. **Webhook Endpoints Configured**:
   - Enquiry Ingestion: `POST http://localhost:5678/webhook/helpdesk-enquiry`
   - Staff Approval Callback: `POST http://localhost:5678/webhook/staff-approval-callback`

5. **Run Automated Simulation**:
   To execute the exact automated n8n pipeline with live console outputs and receipt validation:
   ```bash
   python n8n/simulate_n8n_flow.py
   ```
