# plc_config.py
import os
from dotenv import load_dotenv

load_dotenv()

# ============================
# PLC CONFIGURATION
# ============================
PLC_CONFIG = {
    "ip": os.getenv("PLC_IP", "127.0.0.1"),
    "rack": int(os.getenv("RACK", 0)),
    "slot": int(os.getenv("SLOT", 2)),
}

# ============================
# API PORT
# ============================
API_PORT = int(os.getenv("PORT", 8000))

# ============================
# PAYLOAD FORMAT
# ============================
JSON_TYPE = os.getenv("JSON_TYPE", "NESTED").upper()

# ============================
# TAG PARSER
# ============================
_raw_tags = os.getenv("TAGS", "")
TAG_MAP = {}

if _raw_tags.strip():
    for entry in _raw_tags.split(","):
        try:
            name, dtype, db, byte, bit = entry.split(":")
            TAG_MAP[name] = {
                "type": dtype,
                "db": int(db),
                "byte": int(byte),
                "bit": int(bit)
            }
        except:
            raise ValueError(f"Invalid TAG format: {entry}")
else:
    raise ValueError("TAGS is empty in .env file")

# ============================
# SECURITY
# ============================
SECURITY = {
    "api_key": os.getenv("API_KEY", ""),
    "allow_ips": os.getenv("ALLOW_IPS", "").split(","),
    "rate_limit_rps": int(os.getenv("RATE_LIMIT_RPS", 50)),
    "rate_limit_burst": int(os.getenv("RATE_LIMIT_BURST", 100)),
}

# ============================
# LOGGING
# ============================
LOGGING = {
    "file": os.getenv("LOG_FILE", "plc_write_log.txt"),
    "max_mb": int(os.getenv("LOG_MAX_MB", 10)),
    "backups": int(os.getenv("LOG_BACKUPS", 5)),
    "level": os.getenv("LOG_LEVEL", "INFO"),
}

# ============================
# QUEUE SETTINGS
# ============================
QUEUE_MAX = int(os.getenv("QUEUE_MAX", 2000))

__all__ = [
    "PLC_CONFIG",
    "TAG_MAP",
    "SECURITY",
    "LOGGING",
    "QUEUE_MAX",
    "API_PORT",
    "JSON_TYPE"
]
