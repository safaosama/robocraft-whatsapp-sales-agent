import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

TOKEN = os.getenv("WHATSAPP_TOKEN", "")
PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")
VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "sales-agent-verify-token")
APP_SECRET = os.getenv("WHATSAPP_APP_SECRET", "")
OWNER_PHONE = os.getenv("OWNER_PHONE", "").lstrip("+")
API_VERSION = os.getenv("GRAPH_API_VERSION", "v21.0")
DB_PATH = os.getenv("AGENT_DB", str(BASE_DIR / "agent.db"))

# No token or phone id -> nothing is sent to Meta; messages are printed and kept in an outbox.
MOCK_MODE = not (TOKEN and PHONE_NUMBER_ID)
