"""
Global Configuration for Campus Helpdesk Assistant
"""
from pathlib import Path
import os

BASE_DIR = Path(__file__).resolve().parent.parent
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

# A2A Protocol Endpoints
A2A_BASE_URL = f"http://{A2A_HOST}:{A2A_PORT}"
A2A_AGENT_INFO_URL = f"{A2A_BASE_URL}/a2a/v1/agent-info"
A2A_TASK_URL = f"{A2A_BASE_URL}/a2a/v1/tasks/send"

# API & LLM Keys
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", os.getenv("GOOGLE_API_KEY", ""))
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434")

# Chroma Collection
COLLECTION_NAME = "campus_regulations"

# Categories
CATEGORIES = ["attendance", "examinations", "fees", "library"]
