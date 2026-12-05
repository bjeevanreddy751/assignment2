"""
Master Service Launcher for Apex Campus Helpdesk
Launches:
1. A2A Policy Specialist Microservice on Port 8001
2. FastAPI Helpdesk Backend & SMTP Test Server on Port 8000 & 1025
3. Streamlit GUI on Port 8501
"""
import subprocess
import sys
import time
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

def run():
    print("=" * 70)
    print("Starting Apex Campus Helpdesk Assistant Ecosystem...")
    print("=" * 70)

    python_exe = sys.executable

    # 1. Start A2A Specialist Service (Port 8001)
    print("▶ Launching A2A Policy Specialist Microservice (Port 8001)...")
    p_a2a = subprocess.Popen(
        [python_exe, "a2a/specialist_service.py"],
        cwd=str(BASE_DIR)
    )

    time.sleep(2)

    # 2. Start FastAPI Backend & Test SMTP Server (Port 8000 & 1025)
    print("▶ Launching FastAPI API Server & SMTP Inbox (Port 8000 / 1025)...")
    p_api = subprocess.Popen(
        [python_exe, "api/server.py"],
        cwd=str(BASE_DIR)
    )

    time.sleep(2)

    # 3. Launch Streamlit GUI (Port 8501)
    print("▶ Launching Streamlit Interactive GUI (Port 8501)...")
    print("\nAccess the Web GUI at: http://localhost:8501")
    print("API Documentation at:  http://localhost:8000/docs")
    print("A2A Specialist at:     http://localhost:8001/a2a/v1/agent-info")
    print("Press CTRL+C to terminate all services.\n")
    
    p_gui = subprocess.Popen(
        [python_exe, "-m", "streamlit", "run", "ui/streamlit_app.py", "--server.port", "8501", "--server.headless", "true"],
        cwd=str(BASE_DIR)
    )

    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        print("\nTerminating services...")
        p_gui.terminate()
        p_api.terminate()
        p_a2a.terminate()
        print("All services stopped.")

if __name__ == "__main__":
    run()
