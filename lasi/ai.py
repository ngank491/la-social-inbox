"""Hỏi AI, trả JSON: thử lần lượt theo Cài đặt ai_order (ChatGPT đăng nhập → Gemini API key), mỗi AI 2 lần.
Key AI trả phí (lasi.paid_llm) được lasi.llm dùng kèm theo paid_llm_mode (trước / dự phòng / chỉ trả phí)."""
from loguru import logger

from lasi import llm, settings

NAMES = {"chatgpt": "ChatGPT (tài khoản đăng nhập)", "gemini": "Gemini (API key)"}
ASKERS = {"chatgpt": lambda p: llm.ask_chatgpt(p, timeout=120), "gemini": lambda p: llm.ask_gemini(p, json_mode=True)}


def order() -> list[str]:
    raw = settings.load().get("ai_order") or ["chatgpt", "gemini"]
    if isinstance(raw, str):
        raw = [x.strip() for x in raw.split(",")]
    return [x for x in raw if x in ASKERS] or ["chatgpt", "gemini"]


def ask(prompt: str) -> tuple[dict, str]:
    """→ (dữ liệu JSON, tên AI đã trả lời)."""
    last = None
    for name in order():
        for _attempt in range(2):
            try:
                return llm.parse_json(ASKERS[name](prompt)), name
            except Exception as e:  # noqa: BLE001 - JSON hỏng / hết lượt → thử lại / sang AI sau
                last = f"{name}: {str(e)[:200]}"
                logger.warning(f"ai: {last}")
    raise RuntimeError(f"Không AI nào trả lời được ({last})")
