import os
import runpy
import socket
import sys
import threading
import time
from pathlib import Path

import streamlit as st

# Load Streamlit Cloud secrets into environment variables for the FastAPI backend
for key in ("GEMINI_API_KEY", "GEMINI_MODEL", "JWT_SECRET_KEY", "JWT_EXPIRE_MINUTES"):
    if key not in os.environ and key in st.secrets:
        os.environ[key] = str(st.secrets[key])

os.environ.setdefault("GEMINI_MODEL", "gemini-3.5-flash-lite")
os.environ.setdefault("API_URL", "http://127.0.0.1:8000")

BACKEND_DIR = str((Path(__file__).parent / "backend").resolve())
if BACKEND_DIR not in sys.path:
    sys.path.insert(0, BACKEND_DIR)


def _port_open(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.5)
        return s.connect_ex((host, port)) == 0


def _start_backend():
    if _port_open("127.0.0.1", 8000):
        return

    import uvicorn

    config = uvicorn.Config("app.main:app", host="127.0.0.1", port=8000, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    for _ in range(40):
        if _port_open("127.0.0.1", 8000):
            break
        time.sleep(0.25)


_start_backend()
runpy.run_path(str(Path(__file__).parent / "frontend" / "app.py"), run_name="__main__")
