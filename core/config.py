"""
Global Configuration for Campus Helpdesk Assistant
"""
from pathlib import Path
import os
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / ".env")
load_dotenv(BASE_DIR / ".env.example", override=False)

def _clean_env_key(name: str, default: str = "") -> str:
    val = os.getenv(name, default).strip()
    if val.startswith("your_") and val.endswith("_here"):
        return ""
    return val

DOCS_DIR = BASE_DIR / "college_docs"
CHROMA_PERSIST_DIR = BASE_DIR / ".chroma_db"
TEST_INBOX_DIR = BASE_DIR / "test_inbox"
LOGS_DIR = BASE_DIR / "logs"

# Ensure runtime directories exist
CHROMA_PERSIST_DIR.mkdir(parents=True, exist_ok=True)
TEST_INBOX_DIR.mkdir(parents=True, exist_ok=True)
LOGS_DIR.mkdir(parents=True, exist_ok=True)

# Service URLs & Ports
FASTAPI_HOST = "127.0.0.1"
FASTAPI_PORT = 8000
A2A_HOST = "127.0.0.1"
A2A_PORT = 8001
STREAMLIT_PORT = 8501
SMTP_HOST = "127.0.0.1"
SMTP_PORT = 1025
N8N_WEBHOOK_URL = os.getenv("N8N_WEBHOOK_URL", "http://localhost:5678/webhook/helpdesk-enquiry")

# A2A Protocol Endpoints
A2A_BASE_URL = f"http://{A2A_HOST}:{A2A_PORT}"
A2A_AGENT_INFO_URL = f"{A2A_BASE_URL}/a2a/v1/agent-info"
A2A_TASK_URL = f"{A2A_BASE_URL}/a2a/v1/tasks/send"

# API & LLM Keys
OPENAI_API_KEY = _clean_env_key("OPENAI_API_KEY")
GEMINI_API_KEY = _clean_env_key("GEMINI_API_KEY") or _clean_env_key("GOOGLE_API_KEY")
GROQ_API_KEY = _clean_env_key("GROQ_API_KEY")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "llama3.2")

# Chroma Collection
COLLECTION_NAME = "campus_regulations"

# Categories
CATEGORIES = ["attendance", "examinations", "fees", "library"]
