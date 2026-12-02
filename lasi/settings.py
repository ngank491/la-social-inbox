"""Cài đặt (config.toml, sửa ở trang Cài đặt AI).

    from lasi import settings
    settings.load()["gemini_model_name"]
    settings.save({"gemini_api_key": "..."})
"""
import os
import re
import tempfile
import threading

import toml

from lasi import paths

DEFAULTS = {
    # AI trả lời Facebook / viết mô tả: thử lần lượt theo ai_order (chatgpt = tài khoản đăng nhập, gemini = API key).
    # Key AI trả phí (lasi.paid_llm) dùng kèm theo paid_llm_mode.
    "ai_order": ["chatgpt", "gemini"],
    "openai_codex_model_name": "gpt-6-luna",
    "gemini_api_key": "",                       # một hoặc nhiều key, cách nhau dấu phẩy / xuống dòng
    "gemini_key_labels": {},                    # fingerprint → tên gợi nhớ
    "gemini_model_name": "gemini-3.5-flash",
    "gemini_fallback_model_name": "gemini-3.5-flash-lite",
    "paid_llm_mode": "off",
    # Đăng video
    "yt_synthetic": False,          # nhãn nội dung AI khi đăng YouTube / TikTok (video tải lên thường không phải AI)
    "yt_native": True,              # YouTube: tải lên trước (Riêng tư) để YouTube tự công khai đúng giờ hẹn
    "yt_upload_lead_days": 7,
    # Webhook Messenger (lasi.fb_webhook): địa chỉ Internet trỏ về 127.0.0.1:8100 (để trống = chưa mở ra Internet)
    "fb_webhook_url": "",
    "fb_webhook_verify": "",
}
_lock = threading.Lock()
_cache = {"mtime": None, "data": dict(DEFAULTS)}


def load() -> dict:
    with _lock:
        try:
            mtime = os.path.getmtime(paths.CONFIG)
        except OSError:
            return dict(DEFAULTS)
        if mtime != _cache["mtime"]:
            data = dict(DEFAULTS)
            data.update(toml.load(paths.CONFIG).get("app", {}))
            _cache.update(mtime=mtime, data=data)
        return dict(_cache["data"])


def save(changes: dict) -> None:
    with _lock:
        current = {}
        if paths.CONFIG.exists():
            current = toml.load(paths.CONFIG).get("app", {})
        current.update(changes)
        fd, tmp = tempfile.mkstemp(dir=paths.ROOT, prefix=".config-", suffix=".toml")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            toml.dump({"app": current}, f)
        os.chmod(tmp, 0o600)
        os.replace(tmp, paths.CONFIG)
        _cache["mtime"] = None


def gemini_keys(settings: dict | None = None) -> list[str]:
    raw = (settings or load()).get("gemini_api_key", "")
    items = raw if isinstance(raw, (list, tuple)) else re.split(r"[,;\s]+", str(raw or ""))
    out = []
    for item in items:
        key = str(item).strip().strip('"').strip("'")
        if key and key not in out:
            out.append(key)
    return out


class _Config:
    """config.app như MoneyPrinterTurbo, cho các module lấy từ MoneyPrinterTurbo."""

    @property
    def app(self) -> dict:
        return load()


config = _Config()
