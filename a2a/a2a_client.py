"""
A2A (Agent-to-Agent) Client
Handles cross-process communication between Enquiry Agent (Parent Process)
and Policy Specialist (Separate Process on Port 8001) over the A2A Protocol.
"""
import subprocess
import sys
import time
import requests
import logging
from typing import Dict, Any, List, Optional
from core.config import A2A_AGENT_INFO_URL, A2A_TASK_URL, A2A_HOST, A2A_PORT, BASE_DIR
from a2a.protocol_schema import A2AMessageEnvelope, A2APolicyConsultationResponse, A2AAgentCard

logger = logging.getLogger(__name__)

class A2AClient:
    def __init__(self, base_url: str = f"http://{A2A_HOST}:{A2A_PORT}"):
        self.base_url = base_url
        self.info_url = f"{base_url}/a2a/v1/agent-info"
        self.task_url = f"{base_url}/a2a/v1/tasks/send"
        self._subprocess_handle: Optional[subprocess.Popen] = None

    def is_alive(self) -> bool:
        """Check if Policy Specialist service is reachable."""
        try:
            resp = requests.get(self.info_url, timeout=2.0)
            return resp.status_code == 200
        except Exception:
            return False

    def get_agent_card(self) -> Optional[A2AAgentCard]:
        """Fetch remote Specialist Agent Card."""
        try:
            resp = requests.get(self.info_url, timeout=3.0)
            if resp.status_code == 200:
                return A2AAgentCard(**resp.json())
        except Exception as e:
            logger.warning(f"Could not retrieve A2A agent card: {e}")
        return None

    def ensure_service_running(self, wait_seconds: int = 6) -> bool:
        """Ensure the Specialist microservice is active in a separate OS process."""
        if self.is_alive():
            return True

        logger.info("Spawning A2A Policy Specialist microservice in separate process...")
        specialist_script = BASE_DIR / "a2a" / "specialist_service.py"
        
        # Launch independent subprocess
        self._subprocess_handle = subprocess.Popen(
            [sys.executable, str(specialist_script)],
            cwd=str(BASE_DIR),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE
        )

        start_time = time.time()
        while time.time() - start_time < wait_seconds:
            if self.is_alive():
                logger.info(f"A2A Specialist verified running on port {A2A_PORT}")
                return True
            time.sleep(0.5)

        return self.is_alive()

    def consult_specialist(
        self,
        query: str,
        category: str,
        retrieved_evidence: List[Dict[str, Any]],
        context_notes: str = ""
    ) -> A2APolicyConsultationResponse:
        """
        Transmit consultation task over A2A protocol to the Policy Specialist in separate process.
        """
        self.ensure_service_running()

        envelope = A2AMessageEnvelope(
            sender="Enquiry-Agent",
            recipient="apex-policy-specialist",
            action="consult_policy",
            payload={
                "query": query,
                "category": category,
                "retrieved_evidence": retrieved_evidence,
                "context_notes": context_notes
            }
        )

        try:
            resp = requests.post(
                self.task_url,
                json=envelope.model_dump(),
                timeout=10.0
            )
            resp.raise_for_status()
            return A2APolicyConsultationResponse(**resp.json())

        except Exception as e:
            logger.error(f"A2A communication error: {e}. Generating graceful failover.")
            # Fallback envelope
            from a2a.protocol_schema import A2AConflictReport
            return A2APolicyConsultationResponse(
                message_id=f"fallback-{envelope.message_id}",
                in_response_to=envelope.message_id,
                status="FAILED_FALLBACK",
                specialist_pid=-1,
                policy_analysis=f"A2A communication timeout: {e}. Escalation recommended.",
                applicable_rules=["Fallback System Protocol"],
                conflict_report=A2AConflictReport(has_conflict=True, conflict_summary="A2A Service Unavailable"),
                missing_evidence=True,
                missing_evidence_details="Policy Specialist process unreachable.",
                recommendation="Escalate to staff due to microservice disconnect.",
                citations=[]
            )

# Global singleton
a2a_client = A2AClient()
