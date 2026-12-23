"""Settings read from the project-root .env."""
from __future__ import annotations

import os
import re
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")

PROMPT_PATH = ROOT / "prompts" / "OTM_GTM_Descartes_Prompt.txt"
DB_PATH = Path(os.getenv("INTERVIEW_DB_PATH", ROOT / "data" / "interview.db"))
FRONTEND_DIR = ROOT / "frontend"

COMPANY_NAME = "ACSE Solutions LLC"
ROLE_TITLE = "Oracle OTM/GTM & Descartes OnDemand Consultant"

OCI_REGION = os.getenv("OCI_REGION", "us-ashburn-1")
OCI_COMPARTMENT_ID = os.getenv("OCI_COMPARTMENT_ID", "")
OCI_SERVICE_ENDPOINT = os.getenv("OCI_SERVICE_ENDPOINT") or (
    f"https://inference.generativeai.{OCI_REGION}.oci.oraclecloud.com"
)

CHAT_MODEL_ID = os.getenv("CHAT_MODEL_ID", "google.gemini-2.5-flash")
CHAT_TEMPERATURE = float(os.getenv("CHAT_TEMPERATURE", "0.3"))
CHAT_TOP_P = float(os.getenv("CHAT_TOP_P", "0.95"))
CHAT_MAX_TOKENS = int(os.getenv("CHAT_MAX_TOKENS", "8192"))
REQUEST_TIMEOUT_SECONDS = int(os.getenv("REQUEST_TIMEOUT_SECONDS", "300"))


def _normalize_pem(raw: str) -> str:
    """Accept a PEM on one line, with literal \\n escapes, or with real breaks."""
    text = raw.strip().strip('"').strip("'").replace("\\n", "\n")
    match = re.search(r"-----BEGIN ([A-Z ]+)-----(.*?)-----END \1-----", text, re.S)
    if not match:
        return text
    label, body = match.group(1), re.sub(r"\s+", "", match.group(2))
    lines = [body[i : i + 64] for i in range(0, len(body), 64)]
    return f"-----BEGIN {label}-----\n" + "\n".join(lines) + f"\n-----END {label}-----\n"


def oci_config() -> dict:
    """Build an OCI SDK config dict from .env, or fall back to ~/.oci/config."""
    user = os.getenv("OCI_USER_OCID")
    tenancy = os.getenv("OCI_TENANCY_OCID")
    fingerprint = os.getenv("OCI_FINGERPRINT")
    if not (user or tenancy or fingerprint):
        import oci

        return oci.config.from_file(profile_name=os.getenv("OCI_CONFIG_PROFILE", "DEFAULT"))

    config = {
        "user": user,
        "tenancy": tenancy,
        "fingerprint": fingerprint,
        "region": OCI_REGION,
    }
    key = os.getenv("OCI_PRIVATE_KEY")
    if key:
        config["key_content"] = _normalize_pem(key)
    else:
        config["key_file"] = os.getenv("OCI_PRIVATE_KEY_PATH", "")
    passphrase = os.getenv("OCI_PRIVATE_KEY_PASSPHRASE")
    if passphrase:
        config["pass_phrase"] = passphrase
    return config
