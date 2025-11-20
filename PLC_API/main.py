# main.py
import json, time, threading, logging, platform, subprocess
from logging.handlers import RotatingFileHandler
from queue import Queue, Full
from datetime import datetime, timezone
from typing import Dict

import snap7
from fastapi import FastAPI, Request, Header, HTTPException
from netaddr import IPAddress, IPNetwork
from pydantic import BaseModel

from plc_config import PLC_CONFIG, TAG_MAP, SECURITY, LOGGING, QUEUE_MAX

# ============================================================
# LOGGING
# ============================================================
logger = logging.getLogger("plc_api")
logger.setLevel(getattr(logging, LOGGING["level"], logging.INFO))

fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")

fh = RotatingFileHandler(LOGGING["file"], maxBytes=LOGGING["max_mb"] * 1024 * 1024,
                         backupCount=LOGGING["backups"])
fh.setFormatter(fmt)
logger.addHandler(fh)

sh = logging.StreamHandler()
sh.setFormatter(fmt)
logger.addHandler(sh)

# ============================================================
# PLC CLIENT INIT
# ============================================================
plc = snap7.client.Client()
plc_lock = threading.Lock()

# ============================================================
# PING TEST
# ============================================================
def ping_plc(ip):
    param = "-n" if platform.system().lower() == "windows" else "-c"
    try:
        result = subprocess.run(
            ["ping", param, "1", ip],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        return result.returncode == 0
    except:
        return False

# ============================================================
# SAFE CONNECT
# ============================================================
def plc_connect():
    try:
        with plc_lock:
            if plc.get_connected():
                return True
            plc.connect(PLC_CONFIG["ip"], PLC_CONFIG["rack"], PLC_CONFIG["slot"])
            logger.info(f"[PLC] Connected to {PLC_CONFIG['ip']}")
            return True
    except Exception as e:
        logger.error(f"[PLC] Connect failed: {e}")
        return False

# ============================================================
# SNAP7 TEST
# ============================================================
def plc_snap7_ok():
    try:
        if not plc.get_connected():
            return False
        with plc_lock:
            test_db = next(iter(TAG_MAP.values()))["db"]
            plc.db_read(test_db, 0, 1)
        return True
    except:
        return False

# ============================================================
# WATCHDOG THREAD
# ============================================================
def watchdog():
    while True:
        time.sleep(5)
        try:
            if not plc_snap7_ok():
                logger.warning("[WATCHDOG] PLC offline, reconnecting...")
                plc_connect()
        except Exception as e:
            logger.error(f"[WATCHDOG] {e}")

threading.Thread(target=watchdog, daemon=True).start()

# ============================================================
# WRITE OPERATION
# ============================================================
def write_and_verify(tag, value):
    cfg = TAG_MAP[tag]
    db, byte, bit = cfg["db"], cfg["byte"], cfg["bit"]

    start = time.perf_counter()

    try:
        plc_connect()
        if not plc_snap7_ok():
            raise RuntimeError("PLC offline")

        with plc_lock:
            byte_val = bytearray(plc.db_read(db, byte, 1))

            if value:
                byte_val[0] |= (1 << bit)
            else:
                byte_val[0] &= ~(1 << bit)

            plc.db_write(db, byte, byte_val)

            rb = bytearray(plc.db_read(db, byte, 1))[0]
            actual = bool(rb & (1 << bit))
            verified = (actual == value)

    except Exception as e:
        dt = round((time.perf_counter() - start) * 1000, 2)
        return {
            "tag": tag,
            "sent_flag": value,
            "verified": False,
            "plc_connected": False,
            "error": str(e),
            "time_ms": dt
        }

    dt = round((time.perf_counter() - start) * 1000, 2)
    return {
        "tag": tag,
        "sent_flag": value,
        "written_bit": actual,
        "verified": verified,
        "plc_connected": True,
        "time_ms": dt
    }

# ============================================================
# QUEUE WORKER
# ============================================================
write_queue = Queue(maxsize=QUEUE_MAX)

def worker():
    while True:
        tag, flag, result_list = write_queue.get()
        try:
            result_list.append(write_and_verify(tag, flag))
        except Exception as e:
            result_list.append({"tag": tag, "error": str(e)})
        finally:
            write_queue.task_done()

threading.Thread(target=worker, daemon=True).start()

# ============================================================
# API MODELS
# ============================================================
class TagEntry(BaseModel):
    timestamp: datetime
    flag: bool

class PLCRequest(BaseModel):
    tags: Dict[str, TagEntry]

# ============================================================
# SECURITY HELPERS
# ============================================================
def ip_allowed(ip):
    for allowed in SECURITY["allow_ips"]:
        if "/" in allowed and IPAddress(ip) in IPNetwork(allowed):
            return True
        if ip == allowed:
            return True
    return False

# ============================================================
# FASTAPI
# ============================================================
app = FastAPI(title="Robust S7-300 PLC API")

@app.on_event("startup")
def start_up():
    logger.info("API starting...")
    plc_connect()

@app.get("/health")
def health():
    ping_ok = ping_plc(PLC_CONFIG["ip"])
    snap_ok = plc_snap7_ok() if ping_ok else False

    if ping_ok and snap_ok:
        return {"status": "healthy", "details": "PLC OK"}
    if ping_ok:
        return {"status": "warning", "details": "Ping OK, Snap7 FAIL"}
    return {"status": "unhealthy", "details": "PLC unreachable"}

@app.post("/receive")
async def receive(request: Request, x_api_key: str = Header(None)):
    if x_api_key != SECURITY["api_key"]:
        raise HTTPException(401, "Invalid API Key")

    ip = request.client.host
    if not ip_allowed(ip):
        raise HTTPException(403, "IP blocked")

    req = PLCRequest.parse_raw(await request.body())
    results = []

    for tag, entry in req.tags.items():
        if tag not in TAG_MAP:
            results.append({"tag": tag, "skipped": True})
            continue
        write_queue.put((tag, entry.flag, results))

    while len(results) < len(req.tags):
        time.sleep(0.001)

    return {
        "status": "success" if all(r.get("verified") for r in results) else "partial/fail",
        "results": results,
        "received_at": datetime.now(timezone.utc).isoformat(),
    }
