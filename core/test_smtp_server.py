"""
Test SMTP Inbox Server using aiosmtpd
Listens on localhost:1025 to receive real RFC-822 emails.
Stores messages in test_inbox/ for physical delivery receipt verification.
"""
import os
import sys
import json
import email
import hashlib
from email.policy import default
from datetime import datetime
from pathlib import Path
from typing import List, Dict, Any, Optional
import threading
import asyncio

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from aiosmtpd.controller import Controller
from core.config import SMTP_HOST, SMTP_PORT, TEST_INBOX_DIR

class TestInboxHandler:
    def __init__(self, inbox_dir: Path = TEST_INBOX_DIR):
        self.inbox_dir = inbox_dir
        self.inbox_dir.mkdir(parents=True, exist_ok=True)
        self.messages: List[Dict[str, Any]] = []
        self._load_existing()

    def _load_existing(self):
        self.messages.clear()
        for json_file in sorted(self.inbox_dir.glob("*.json"), key=os.path.getmtime):
            try:
                data = json.loads(json_file.read_text(encoding="utf-8"))
                self.messages.append(data)
            except Exception:
                pass

    async def handle_DATA(self, server, session, envelope):
        peer = session.peer
        mail_from = envelope.mail_from
        rcpt_tos = envelope.rcpt_tos
        data = envelope.content

        # Parse MIME message
        msg = email.message_from_bytes(data, policy=default)
        subject = msg.get("Subject", "(No Subject)")
        date_str = msg.get("Date", datetime.now().isoformat())
        
        # Extract body text
        body = ""
        if msg.is_multipart():
            for part in msg.walk():
                content_type = part.get_content_type()
                content_disposition = str(part.get("Content-Disposition"))
                if content_type == "text/plain" and "attachment" not in content_disposition:
                    payload = part.get_payload(decode=True)
                    if payload:
                        body += payload.decode("utf-8", errors="replace")
        else:
            payload = msg.get_payload(decode=True)
            if payload:
                body = payload.decode("utf-8", errors="replace")
            else:
                body = str(msg.get_payload())

        # Generate sha256 checksum of raw content
        raw_hash = hashlib.sha256(data).hexdigest()
        msg_id = f"MSG-{datetime.now().strftime('%Y%m%d%H%M%S')}-{raw_hash[:8]}"

        record = {
            "message_id": msg_id,
            "sender": mail_from,
            "recipients": rcpt_tos,
            "subject": subject,
            "received_at": datetime.now().isoformat(),
            "peer": f"{peer[0]}:{peer[1]}",
            "body": body,
            "raw_sha256": raw_hash,
            "headers": {k: str(v) for k, v in msg.items()}
        }

        # Save record and raw eml to test_inbox/
        json_path = self.inbox_dir / f"{msg_id}.json"
        eml_path = self.inbox_dir / f"{msg_id}.eml"

        json_path.write_text(json.dumps(record, indent=2), encoding="utf-8")
        eml_path.write_bytes(data)

        self.messages.append(record)
        print(f"[SMTP Test Server] Delivered real email to '{rcpt_tos}' | Subject: '{subject}' | Saved: {msg_id}")
        return "250 Message accepted for delivery to test inbox"

_controller: Optional[Controller] = None
_handler = TestInboxHandler()

def start_smtp_server(host: str = SMTP_HOST, port: int = SMTP_PORT) -> Optional[Controller]:
    """Start the test SMTP server in background thread if not already active."""
    global _controller
    if _controller is not None:
        return _controller

    try:
        handler = _handler
        ctrl = Controller(handler, hostname=host, port=port)
        ctrl.start()
        _controller = ctrl
        print(f"[SMTP Test Server] Running and listening on {host}:{port}")
        return _controller
    except Exception as e:
        print(f"[SMTP Test Server] Note: Port {port} already bound or listening: {e}")
        return None

def stop_smtp_server():
    global _controller
    if _controller is not None:
        _controller.stop()
        _controller = None

def get_inbox_messages() -> List[Dict[str, Any]]:
    # Synchronize from disk to reflect cross-process deliveries
    _handler._load_existing()
    return _handler.messages

if __name__ == "__main__":
    print(f"Launching standalone Test SMTP Server on {SMTP_HOST}:{SMTP_PORT}...")
    controller = start_smtp_server()
    try:
        import time
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        stop_smtp_server()
        print("Test SMTP Server stopped.")
