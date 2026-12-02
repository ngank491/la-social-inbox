"""Sổ theo dõi lượt dùng từng Gemini API key trong ngày (Google không có API báo hạn mức còn lại).

Ngày tính theo giờ Thái Bình Dương (hạn mức Gemini đặt lại 0:00 PT = 15:00 giờ Việt Nam).
Lưu ở data/state/gemini.json: {fingerprint: {day, ok: {loại: n}, limited: {loại: n}, last_limited, last_error}}.
"""
import datetime
import hashlib
import json
import os
import re
import time
from zoneinfo import ZoneInfo

from filelock import FileLock

from lasi import paths, settings

STATE = paths.DATA / "state" / "gemini.json"
PT = ZoneInfo("America/Los_Angeles")
KINDS = {"tts": "giọng đọc", "text": "viết kịch bản", "image": "vẽ ảnh"}


def fingerprint(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()[:12]


def mask(key: str) -> str:
    return f"{key[:4]}…{key[-4:]}" if len(key) > 10 else "***"


def _day() -> str:
    return datetime.datetime.now(PT).strftime("%Y-%m-%d")


def next_reset() -> float:
    now = datetime.datetime.now(PT)
    return (now.replace(hour=0, minute=0, second=0, microsecond=0) + datetime.timedelta(days=1)).timestamp()


def _load() -> dict:
    try:
        return json.loads(STATE.read_text())
    except (OSError, ValueError):
        return {}


def record(key: str, kind: str, ok: bool, error: str = "") -> None:
    try:
        os.makedirs(STATE.parent, exist_ok=True)
        with FileLock(str(STATE) + ".lock", timeout=10):
            data = _load()
            st = data.setdefault(fingerprint(key), {})
            if st.get("day") != _day():
                st.clear()
                st["day"] = _day()
            bucket = st.setdefault("ok" if ok else "limited", {})
            bucket[kind] = bucket.get(kind, 0) + 1
            if not ok:
                st["last_limited"] = time.time()
                st["last_error"] = error[:200]
                limit = _limit_of(error)
                if limit:
                    st.setdefault("limits", {})[kind] = limit
            tmp = STATE.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False))
            os.replace(tmp, STATE)
    except Exception:  # noqa: BLE001 - bookkeeping only
        pass


def today(key: str) -> dict:
    st = _load().get(fingerprint(key), {})
    return st if st.get("day") == _day() else {}


def _limit_of(error: str) -> dict | None:
    """Mức giới hạn Google ghi trong lỗi 429 (QuotaFailure: quotaValue, quotaId)."""
    value = re.search(r"quotaValue['\"]?\s*:\s*['\"]?(\d+)", error) or re.search(r"limit:\s*(\d+)", error)
    qid = re.search(r"quotaId['\"]?\s*:\s*['\"]?([\w-]+)", error)
    if not value and not qid:
        return None
    out = {}
    if value:
        out["value"] = int(value.group(1))
    if qid:
        q = qid.group(1)
        out["per"] = "ngày" if "PerDay" in q else ("phút" if "PerMinute" in q else q)
    return out


# ---------- tên gợi nhớ cho từng key (Google không cho biết key thuộc tài khoản / project nào) ----------

def label(key: str) -> str:
    return (settings.load().get("gemini_key_labels") or {}).get(fingerprint(key), "")


def set_label(key: str, text: str) -> None:
    labels = dict(settings.load().get("gemini_key_labels") or {})
    text = re.sub(r"\s+", " ", text or "").strip()[:60]
    if text:
        labels[fingerprint(key)] = text
    else:
        labels.pop(fingerprint(key), None)
    settings.save({"gemini_key_labels": labels})


# ---------- kết quả kiểm tra định kỳ  ----------

def set_check(key: str, ok: bool, detail: str = "") -> None:
    try:
        os.makedirs(STATE.parent, exist_ok=True)
        with FileLock(str(STATE) + ".lock", timeout=10):
            data = _load()
            data.setdefault("_checks", {})[fingerprint(key)] = {"at": time.time(), "ok": ok, "detail": detail[:200]}
            tmp = STATE.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False))
            os.replace(tmp, STATE)
    except Exception:  # noqa: BLE001
        pass


def check(key: str) -> dict:
    return _load().get("_checks", {}).get(fingerprint(key), {})
