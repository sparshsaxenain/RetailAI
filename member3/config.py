import os
from pathlib import Path
from dotenv import load_dotenv

# Locate the project root
BASE_DIR = Path(__file__).resolve().parent.parent

# Load environment variables
load_dotenv(BASE_DIR / ".env")

# Ollama configuration
OLLAMA_MODEL = os.getenv(
    "OLLAMA_MODEL",
    "qwen2.5:7b-instruct"
)

OLLAMA_BASE_URL = os.getenv(
    "OLLAMA_BASE_URL",
    "http://localhost:11434"
)

# LLM configuration
TEMPERATURE = float(
    os.getenv("LLM_TEMPERATURE", "0")
)

LLM_TIMEOUT = int(
    os.getenv("LLM_TIMEOUT", "60")
)

# Agent configuration
MAX_AGENT_STEPS = int(
    os.getenv("MAX_AGENT_STEPS", "6")
)

MAX_RETRIES = int(
    os.getenv("MAX_RETRIES", "2")
)

# Testing configuration
MOCK_LLM = (
    os.getenv("MOCK_LLM", "false").lower() == "true"
)
