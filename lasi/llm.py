"""Viết kịch bản: ChatGPT (tài khoản đăng nhập, xoay vòng nhiều tài khoản) trước, Gemini (API key) dự phòng.
Có key AI trả phí (lasi.paid_llm) thì ask_chatgpt / ask_gemini dùng theo Cài đặt paid_llm_mode."""
import json
import re
import time

from loguru import logger

from lasi import codex_oauth, gemini_usage, messages, settings


def _with_paid(free, prompt: str, images, timeout: int, json_mode: bool) -> str:
    """Cài đặt "AI trả phí" (lasi.paid_llm): first = trả phí trước, fallback = miễn phí lỗi mới dùng, only = chỉ trả phí."""
    from lasi import paid_llm
    m = paid_llm.mode()
    if m in ("first", "only"):
        try:
            return paid_llm.ask(prompt, images=images, timeout=timeout, json_mode=json_mode)
        except paid_llm.PaidError:
            if m == "only":
                raise
    try:
        return free()
    except Exception as e:  # noqa: BLE001
        if m != "fallback":
            raise
        try:
            return paid_llm.ask(prompt, images=images, timeout=timeout, json_mode=json_mode)
        except paid_llm.PaidError as pe:
            raise RuntimeError(f"{e} · {pe}") from None


def ask_chatgpt(prompt: str, timeout: int = 180, images: list[str] | None = None) -> str:
    return _with_paid(lambda: _ask_chatgpt_free(prompt, timeout, images), prompt, images, timeout, False)


def ask_gemini(prompt: str, json_mode: bool = True, images: list[str] | None = None) -> str:
    return _with_paid(lambda: _ask_gemini_free(prompt, json_mode, images), prompt, images, 180, json_mode)


def _ask_chatgpt_free(prompt: str, timeout: int = 180, images: list[str] | None = None) -> str:
    model = settings.load()["openai_codex_model_name"]
    try:
        return codex_oauth.generate_text(prompt, model, timeout, images=[data_url(p) for p in images or []]) or ""
    except codex_oauth.CodexError as e:
        raise RuntimeError(f"ChatGPT: {messages.describe(e)}") from None


def data_url(path: str, size: int = 640) -> str:
    """Ảnh thu nhỏ dạng data URL JPEG để gửi kèm câu hỏi."""
    import base64
    import io
    from PIL import Image
    im = Image.open(path).convert("RGB")
    im.thumbnail((size, size))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=80)
    return "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode()


def _ask_gemini_free(prompt: str, json_mode: bool = True, images: list[str] | None = None) -> str:
    from google import genai
    from google.genai import types
    s = settings.load()
    keys = settings.gemini_keys(s)
    if not keys:
        raise RuntimeError("Gemini: chưa nhập API key")
    cfg = types.GenerateContentConfig(temperature=0.7, max_output_tokens=8192,
                                      response_mime_type="application/json" if json_mode else None)
    last = None
    # Gói miễn phí: mỗi model có giới hạn/ngày riêng, hết model chính thì sang model dự phòng.
    for model in dict.fromkeys([s["gemini_model_name"], s["gemini_fallback_model_name"]]):
        busy = 0
        for key in keys:
            try:
                with genai.Client(api_key=key, http_options=types.HttpOptions(timeout=150_000)) as client:
                    contents = [prompt] + [types.Part.from_bytes(data=_jpeg(p), mime_type="image/jpeg") for p in images or []]
                    resp = client.models.generate_content(model=model, contents=contents, config=cfg)
                    text = resp.text or ""
                gemini_usage.record(key, "text", True)
                um = getattr(resp, "usage_metadata", None)
                from lasi import costs
                costs.record("text", "gemini", model, tok_in=getattr(um, "prompt_token_count", 0) or 0,
                             tok_out=(getattr(um, "candidates_token_count", 0) or 0)
                             + (getattr(um, "thoughts_token_count", 0) or 0), key=key)
                return text
            except Exception as e:  # noqa: BLE001
                gemini_usage.record(key, "text", False, str(e))
                last = e
                busy += getattr(e, "code", None) == 503      # Google quá tải model này: key khác cũng vậy → sang model sau
                if busy >= 2:
                    break
    raise RuntimeError(f"Gemini: {str(last)[:200]}")


def _jpeg(path: str) -> bytes:
    import base64
    return base64.b64decode(data_url(path).split(",", 1)[1])


def parse_json(raw: str) -> dict:
    raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", (raw or "").strip())
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("câu trả lời không có JSON")
    return json.loads(raw[start:end + 1], strict=False)     # AI hay để xuống dòng thật trong chuỗi


def ask_json(prompt: str, check, images: list[str] | None = None) -> tuple[dict, str]:
    """Hỏi tới khi check(data) không ném lỗi: ChatGPT 2 lần rồi Gemini 2 lần. Trả về (data, writer).
    images: đường dẫn ảnh gửi kèm (AI đọc ảnh)."""
    last = None
    for name, ask in (("chatgpt", ask_chatgpt), ("chatgpt", ask_chatgpt), ("gemini", ask_gemini), ("gemini", ask_gemini)):
        try:
            data = parse_json(ask(prompt, images=images) if images else ask(prompt))
            check(data)
            return data, name
        except Exception as e:  # noqa: BLE001 - thử lại với câu trả lời lỗi / hết lượt
            last = f"{name}: {e}"
            logger.warning(f"plan attempt failed: {last}")
            time.sleep(5 if name == "chatgpt" else 30)
    raise RuntimeError(f"Không viết được kịch bản ({last})")
