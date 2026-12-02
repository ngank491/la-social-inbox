"""Sổ chi phí AI: mỗi lượt viết chữ / đọc giọng / vẽ ảnh ghi một dòng vào bảng ai_usage (data/inbox.db).

Hai con số cho mỗi dòng:
- cost_usd: tiền phải trả THẬT (Gemini dùng key đã bật thanh toán — Cài đặt → Chi phí AI; ảnh Gemini luôn tính phí vì
  gói miễn phí không có ảnh). ChatGPT (tài khoản đăng nhập), Cloudflare (gói miễn phí), giọng Edge = 0.
- est_usd: NẾU dùng Gemini trả phí cho việc đó (model chữ / giọng / ảnh đang cài) — để so sánh, dự trù.
Số token: Gemini lấy đúng từ usage_metadata; ChatGPT ước tính theo số ký tự (≈ 3 ký tự / token, ảnh ≈ 800 token).
Bảng giá: aistudio.google.com/docs/pricing, đọc ngày 14/11/2026 (USD, gói Standard).

    costs.set_context(job=123, source="video")      # worker / chatbot / giao diện đặt một lần mỗi tiến trình
    costs.record("text", "gemini", model, tok_in=..., tok_out=..., key=api_key)
"""
import datetime
import hashlib
import time
from zoneinfo import ZoneInfo

from loguru import logger

VN = ZoneInfo("Asia/Ho_Chi_Minh")
AUDIO_TOK_PER_S = 25
CHARS_PER_TOKEN = 3.0
IMAGE_INPUT_TOKENS = 800
SERVICES = {"text": "Viết chữ (kịch bản, mô tả, đọc ảnh)", "tts": "Giọng đọc", "image": "Vẽ ảnh"}
PROVIDERS = {"gemini": "Gemini API", "chatgpt": "ChatGPT (tài khoản)", "cloudflare": "Cloudflare FLUX",
             "edge": "Giọng Edge", "openai": "API tương thích OpenAI"}
PRICE_DATE = "14/11/2026"

# (tiền tố model, giá vào, giá ra / 1M token, [(từ ngày, giá vào, giá ra)])  — khớp tiền tố dài nhất
TEXT = [
    ("gemini-4-carbon", 2.0, 10.0, [("2026-12-01", 4.0, 20.0)]),
    ("gemini-4-argon", 2.0, 10.0, [("2026-12-01", 4.0, 20.0)]),
    ("gemini-4-hydrogen", 1.5, 7.5, []),
    ("gemini-3.1-pro", 2.0, 12.0, []),
    ("gemini-3.8-flash", 0.75, 3.75, [("2027-01-01", 1.5, 7.5)]),
    ("gemini-3.6-flash", 0.75, 3.75, [("2027-01-01", 1.5, 7.5)]),
    ("gemini-3.5-flash-lite", 0.30, 2.50, []),
    ("gemini-3.5-flash", 0.75, 3.75, [("2027-01-01", 1.5, 7.5)]),   # không còn trên bảng giá: tính như 3.6 Flash
    ("gemini-3.1-flash-lite", 0.25, 1.50, []),
    ("gemini-3-flash", 0.50, 3.00, []),
    ("gemini", 0.75, 3.75, []),
]
TTS = [
    ("gemini-3.8-flash-lite-tts", 0.5, 6.0, [("2027-01-01", 1.0, 12.0)]),
    ("gemini-3.8-flash-tts", 0.5, 9.0, [("2027-01-01", 1.0, 18.0)]),
    ("gemini-3.1-flash-tts", 1.0, 20.0, []),
    ("gemini-2.5-pro-preview-tts", 1.0, 20.0, []),
    ("gemini-2.5-flash-preview-tts", 0.5, 10.0, []),
    ("gemini", 0.5, 10.0, []),
]
IMAGE = {   # model → {mức: USD / ảnh}
    "gemini-nano-banana-2.1": {"1K": 0.0336, "2K": 0.0504, "4K": 0.113},
    "gemini-3.1-flash-lite-image": {"1K": 0.0336, "2K": 0.0504, "4K": 0.113},
    "gemini-3.1-flash-image": {"0.5K": 0.045, "1K": 0.067, "2K": 0.101, "4K": 0.151},
    "gemini-3-pro-image": {"1K": 0.134, "2K": 0.134, "4K": 0.24},
    "gemini-2.5-flash-image": {"1K": 0.039, "2K": 0.039, "4K": 0.039},
}

_SCHEMA = """CREATE TABLE IF NOT EXISTS ai_usage (
    id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, day TEXT NOT NULL, job_id INTEGER, source TEXT,
    service TEXT NOT NULL, provider TEXT NOT NULL, model TEXT, key_fp TEXT, tok_in INTEGER DEFAULT 0,
    tok_out INTEGER DEFAULT 0, seconds REAL DEFAULT 0, images INTEGER DEFAULT 0, size TEXT, cost_usd REAL DEFAULT 0,
    est_usd REAL DEFAULT 0)"""
_CONTEXT = {"job": None, "source": "khác"}
_ready = False


def set_context(job: int | None = None, source: str | None = None) -> None:
    _CONTEXT["job"] = job
    if source:
        _CONTEXT["source"] = source


def _db():
    global _ready
    from lasi import db
    c = db.connect()
    if not _ready:
        c.execute(_SCHEMA)
        c.execute("CREATE INDEX IF NOT EXISTS ai_usage_day ON ai_usage(day)")
        c.execute("CREATE INDEX IF NOT EXISTS ai_usage_job ON ai_usage(job_id)")
        _ready = True
    return c


def fp(key: str | None) -> str | None:
    return hashlib.sha256(key.encode()).hexdigest()[:12] if key else None


def _pick(table, model: str, ts: float):
    model = (model or "").lower()
    best = max((r for r in table if model.startswith(r[0])), key=lambda r: len(r[0]), default=table[-1])
    pin, pout = best[1], best[2]
    day = datetime.datetime.fromtimestamp(ts, VN).strftime("%Y-%m-%d")
    for since, a, b in best[3]:
        if day >= since:
            pin, pout = a, b
    return pin, pout


def tier(w: int, h: int) -> str:
    m = max(w or 1024, h or 1024)
    return "0.5K" if m <= 640 else "1K" if m <= 1400 else "2K" if m <= 2600 else "4K"


def image_price(model: str, size: str = "") -> float:
    model = (model or "").lower()
    table = next((v for k, v in sorted(IMAGE.items(), key=lambda kv: -len(kv[0])) if model.startswith(k)),
                 IMAGE["gemini-3.1-flash-image"])
    try:
        w, h = (int(x) for x in size.split("x"))
    except ValueError:
        w = h = 1024
    t = tier(w, h)
    return table.get(t) or table.get("1K") or next(iter(table.values()))


def price(service: str, model: str, ts: float, tok_in: int = 0, tok_out: int = 0, seconds: float = 0.0,
          images: int = 0, size: str = "") -> float:
    if service == "image":
        return images * image_price(model, size)
    if service == "tts":
        pin, pout = _pick(TTS, model, ts)
        return (tok_in * pin + (tok_out or seconds * AUDIO_TOK_PER_S) * pout) / 1e6
    pin, pout = _pick(TEXT, model, ts)
    return (tok_in * pin + tok_out * pout) / 1e6


def paid_keys() -> set[str]:
    from lasi import settings
    return set(settings.load().get("gemini_paid_keys") or [])


def record(service: str, provider: str, model: str = "", *, tok_in: int = 0, tok_out: int = 0, seconds: float = 0.0,
           images: int = 0, size: str = "", key: str | None = None) -> None:
    """Ghi một lượt dùng AI. Không bao giờ ném lỗi (sổ chi phí là phần phụ)."""
    try:
        from lasi import settings
        s = settings.load()
        now = time.time()
        k = fp(key)
        if provider == "gemini":
            cost = price(service, model, now, tok_in, tok_out, seconds, images, size)
            est = cost
            if service != "image" and k not in paid_keys():
                cost = 0.0                       # key gói miễn phí
        else:
            cost = 0.0
            est_model = {"text": s.get("gemini_model_name"), "tts": s.get("tts_model"),
                         "image": s.get("gemini_image_model_name")}[service] or ""
            if service == "tts" and not tok_in:
                tok_in = int(seconds * 3.5 * 1.6)     # ≈ số token chữ của lời đọc
            est = price(service, est_model, now, tok_in, tok_out, seconds, images, size)
        with _db() as c:
            c.execute("INSERT INTO ai_usage (ts, day, job_id, source, service, provider, model, key_fp, tok_in, tok_out, "
                      "seconds, images, size, cost_usd, est_usd) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                      (int(now), datetime.datetime.fromtimestamp(now, VN).strftime("%Y-%m-%d"), _CONTEXT["job"],
                       _CONTEXT["source"], service, provider, model, k, int(tok_in), int(tok_out), round(seconds, 2),
                       int(images), size, round(cost, 6), round(est, 6)))
    except Exception as e:  # noqa: BLE001
        logger.debug(f"sổ chi phí: {e}")


def est_tokens(text: str, n_images: int = 0) -> int:
    return int(len(text or "") / CHARS_PER_TOKEN) + n_images * IMAGE_INPUT_TOKENS


# ---------------------------------------------------------------- báo cáo

def vnd_rate() -> float:
    from lasi import settings
    try:
        return float(settings.load().get("cost_vnd_per_usd") or 26500)
    except (TypeError, ValueError):
        return 26500.0


def vnd(usd: float) -> str:
    v = usd * vnd_rate()
    return f"{v:,.0f}đ".replace(",", ".")


def period(name: str) -> tuple[str, str]:
    """(ngày đầu, ngày cuối) dạng YYYY-MM-DD, giờ Việt Nam."""
    today = datetime.datetime.now(VN).date()
    if name == "today":
        a = b = today
    elif name == "7d":
        a, b = today - datetime.timedelta(days=6), today
    elif name == "30d":
        a, b = today - datetime.timedelta(days=29), today
    elif name == "last_month":
        b = today.replace(day=1) - datetime.timedelta(days=1)
        a = b.replace(day=1)
    else:                                   # month
        a, b = today.replace(day=1), today
    return a.isoformat(), b.isoformat()


def summary(day_from: str, day_to: str) -> dict:
    with _db() as c:
        args = (day_from, day_to)
        tot = dict(c.execute("SELECT COUNT(*) n, COALESCE(SUM(cost_usd),0) cost, COALESCE(SUM(est_usd),0) est, "
                             "COALESCE(SUM(seconds),0) secs, COALESCE(SUM(images),0) imgs, "
                             "COALESCE(SUM(tok_in+tok_out),0) toks FROM ai_usage WHERE day BETWEEN ? AND ?",
                             args).fetchone())
        groups = [dict(r) for r in c.execute(
            "SELECT service, provider, COUNT(*) n, SUM(tok_in) tin, SUM(tok_out) tout, SUM(seconds) secs, "
            "SUM(images) imgs, SUM(cost_usd) cost, SUM(est_usd) est FROM ai_usage WHERE day BETWEEN ? AND ? "
            "GROUP BY service, provider ORDER BY service, est DESC", args)]
        days = [dict(r) for r in c.execute(
            "SELECT day, SUM(cost_usd) cost, SUM(est_usd) est FROM ai_usage WHERE day BETWEEN ? AND ? "
            "GROUP BY day ORDER BY day", args)]
        jobs = []                        # LA Social Inbox không có hàng đợi video (bảng topics)
        sources = [dict(r) for r in c.execute(
            "SELECT source, SUM(cost_usd) cost, SUM(est_usd) est, COUNT(*) n FROM ai_usage "
            "WHERE day BETWEEN ? AND ? GROUP BY source ORDER BY est DESC", args)]
    return {"total": tot, "groups": groups, "days": days, "jobs": jobs, "sources": sources}


def job_cost(job_id: int) -> dict:
    with _db() as c:
        r = dict(c.execute("SELECT COUNT(*) n, COALESCE(SUM(cost_usd),0) cost, COALESCE(SUM(est_usd),0) est, "
                           "COALESCE(SUM(images),0) imgs, COALESCE(SUM(seconds),0) secs FROM ai_usage WHERE job_id = ?",
                           (job_id,)).fetchone())
        r["by"] = {row["service"]: (row["cost"], row["est"]) for row in c.execute(
            "SELECT service, SUM(cost_usd) cost, SUM(est_usd) est FROM ai_usage WHERE job_id = ? GROUP BY service",
            (job_id,))}
    return r


def text_report(name: str = "today") -> str:
    """Tóm tắt chữ thường cho chat bot."""
    labels = {"today": "Hôm nay", "7d": "7 ngày qua", "month": "Tháng này", "30d": "30 ngày qua",
              "last_month": "Tháng trước"}
    a, b = period(name)
    s = summary(a, b)
    t = s["total"]
    lines = [f"💰 Chi phí AI — {labels.get(name, name)} ({a} → {b})",
             f"- Đã tốn thật: {vnd(t['cost'])} (${t['cost']:.2f})",
             f"- Nếu trả phí Gemini cho tất cả: {vnd(t['est'])} (${t['est']:.2f})",
             f"- {t['n']} lượt AI · {int(t['imgs'])} ảnh · {t['secs'] / 60:.0f} phút giọng đọc"]
    for g in s["groups"]:
        lines.append(f"  · {SERVICES.get(g['service'], g['service'])} — {PROVIDERS.get(g['provider'], g['provider'])}: "
                     f"{g['n']} lượt, thật {vnd(g['cost'])}, nếu trả phí {vnd(g['est'])}")
    return "\n".join(lines)
