"""AI viết chữ bằng API key trả phí (OpenAI, Claude, Gemini, DeepSeek, OpenRouter, xAI, API tương thích OpenAI).

Cài đặt (config.toml, trang Cài đặt → Khóa API & nguồn ảnh → "AI trả phí"):
- `paid_llm`: [{id, provider, label, key, model, base, enabled}] — thử lần lượt từ trên xuống.
- `paid_llm_mode`: off (không dùng) · fallback (ChatGPT đăng nhập / Gemini miễn phí lỗi hoặc hết lượt mới dùng) ·
  first (dùng trả phí trước, lỗi thì quay về miễn phí) · only (chỉ dùng trả phí).
Móc vào `llm.ask_chatgpt` / `llm.ask_gemini` nên mọi chỗ viết kịch bản, trợ lý chat, trả lời Facebook… đều dùng được.
"""
import base64
import time
import uuid

import requests
from loguru import logger

from lasi import settings

PROVIDERS = {
    # id: (tên hiện, địa chỉ API mặc định, model gợi ý, đọc ảnh được?)
    "openai": ("OpenAI (ChatGPT API)", "https://api.openai.com/v1", "gpt-5-mini", True),
    "anthropic": ("Anthropic Claude", "", "claude-opus-5-5", True),
    "gemini": ("Google Gemini (gói trả phí)", "", "gemini-3.5-flash", True),
    "deepseek": ("DeepSeek", "https://api.deepseek.com/v1", "deepseek-chat", False),
    "openrouter": ("OpenRouter (nhiều hãng, một key)", "https://openrouter.ai/api/v1", "openai/gpt-5-mini", True),
    "xai": ("xAI Grok", "https://api.x.ai/v1", "grok-4", True),
    "custom": ("API tương thích OpenAI khác", "", "", True),
}
KEY_PAGES = {
    "openai": "https://platform.openai.com/api-keys",
    "anthropic": "https://platform.claude.com/settings/keys",
    "gemini": "https://aistudio.google.com/apikey",
    "deepseek": "https://platform.deepseek.com/api_keys",
    "openrouter": "https://openrouter.ai/settings/keys",
    "xai": "https://console.x.ai",
}
MODES = {
    "off": "Không dùng",
    "fallback": "Dự phòng — khi ChatGPT đăng nhập / Gemini miễn phí lỗi hoặc hết lượt",
    "first": "Ưu tiên — dùng trả phí trước, lỗi thì quay về miễn phí",
    "only": "Chỉ dùng trả phí",
}
# Model Claude có tham số `fallbacks` phía server (từ chối vì an toàn → model dự phòng chạy tiếp trong cùng lượt).
_CLAUDE_FALLBACK = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}


class PaidError(RuntimeError):
    pass


def entries(s: dict | None = None) -> list[dict]:
    return [dict(e) for e in (s or settings.load()).get("paid_llm") or []]


def save_entries(items: list[dict]) -> None:
    settings.save({"paid_llm": items})


def add_entry(provider: str, key: str, model: str, base: str = "", label: str = "") -> None:
    if provider not in PROVIDERS:
        raise PaidError("Nhà cung cấp không hợp lệ.")
    if not key.strip():
        raise PaidError("Chưa nhập API key.")
    model = model.strip() or PROVIDERS[provider][2]
    base = base.strip().rstrip("/") or PROVIDERS[provider][1]
    if not model and provider not in ("anthropic", "gemini") and base:
        found = list_models(provider, key.strip(), base)      # chưa nhập model → lấy model đầu tiên của key
        model = found[0] if found else ""
    if not model:
        raise PaidError("Chưa nhập tên model.")
    if provider not in ("anthropic", "gemini") and not base:
        raise PaidError("Chưa nhập địa chỉ API (ví dụ https://…/v1).")
    items = entries()
    items.append({"id": uuid.uuid4().hex[:8], "provider": provider, "label": label.strip()[:60], "key": key.strip(),
                  "model": model, "base": base, "enabled": True})
    save_entries(items)


def list_models(provider: str, key: str, base: str = "") -> list[str]:
    """Danh sách model key dùng được (GET /models, chuẩn OpenAI; Claude / Gemini dùng API riêng)."""
    if provider == "anthropic":
        import anthropic
        try:
            return [m.id for m in anthropic.Anthropic(api_key=key, timeout=30.0).models.list(limit=100)]
        except anthropic.APIError as ex:
            raise PaidError(f"Claude: {getattr(ex, 'message', ex)}") from None
    if provider == "gemini":
        from google import genai
        with genai.Client(api_key=key) as client:
            return sorted(m.name.removeprefix("models/") for m in client.models.list()
                          if "generateContent" in (m.supported_actions or []))
    base = (base or PROVIDERS[provider][1]).rstrip("/")
    r = requests.get(f"{base}/models", headers={"Authorization": f"Bearer {key}"}, timeout=30)
    if r.status_code >= 400:
        try:
            err = r.json().get("error") or r.json().get("message")
            msg = err.get("message") if isinstance(err, dict) else err
        except ValueError:
            msg = None
        raise PaidError(f"HTTP {r.status_code}: {(msg or r.text)[:200]}")
    return sorted({m["id"] for m in r.json().get("data") or [] if m.get("id")})


def _remember_api(e: dict, api: str) -> None:
    items = entries()
    for x in items:
        if x["id"] == e["id"]:
            x["api"] = api
    save_entries(items)
    e["api"] = api


def set_model(entry_id: str, model: str) -> None:
    items = entries()
    for e in items:
        if e["id"] == entry_id:
            e["model"] = model.strip()
    save_entries(items)


def mode(s: dict | None = None) -> str:
    s = s or settings.load()
    m = s.get("paid_llm_mode") or "off"
    if m not in MODES or not any(e.get("enabled") for e in entries(s)):
        return "off"
    return m


def mask(key: str) -> str:
    key = key or ""
    return (key[:5] + "…" + key[-4:]) if len(key) > 12 else "…"


def name(e: dict) -> str:
    return e.get("label") or f"{PROVIDERS.get(e['provider'], (e['provider'],))[0]} · {e['model']}"


# ---------------------------------------------------------------- gọi từng hãng

def _jpeg_b64(path: str) -> str:
    from lasi import llm
    return llm.data_url(path).split(",", 1)[1]


def _openai_compat(e: dict, prompt: str, images: list[str], timeout: int) -> tuple[str, int, int]:
    content: list | str = prompt
    if images:
        content = [{"type": "text", "text": prompt}] + [
            {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + _jpeg_b64(p)}} for p in images]
    headers = {"Authorization": f"Bearer {e['key']}"}
    if e["provider"] == "openrouter":
        headers.update({"X-Title": "LA Social Inbox"})
    r = requests.post(f"{e['base'].rstrip('/')}/chat/completions", timeout=timeout, headers=headers,
                      json={"model": e["model"], "messages": [{"role": "user", "content": content}]})
    if r.status_code >= 400:
        msg = _err_text(r)
        if r.status_code in (400, 404, 405) and "/responses" in msg:     # cổng chỉ nhận Responses API → nhớ lại
            _remember_api(e, "responses")
            return _responses(e, prompt, images, timeout)
        raise PaidError(f"HTTP {r.status_code}: {msg}")
    data = r.json()
    text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content") or ""
    u = data.get("usage") or {}
    return text, int(u.get("prompt_tokens") or 0), int(u.get("completion_tokens") or 0)


def _responses(e: dict, prompt: str, images: list[str], timeout: int) -> tuple[str, int, int]:
    """OpenAI Responses API (POST /responses) — cho cổng đã tắt /chat/completions (Xingchi…)."""
    content = [{"type": "input_text", "text": prompt}] + [
        {"type": "input_image", "image_url": "data:image/jpeg;base64," + _jpeg_b64(p)} for p in images]
    r = requests.post(f"{e['base'].rstrip('/')}/responses", timeout=timeout,
                      headers={"Authorization": f"Bearer {e['key']}"},
                      json={"model": e["model"], "input": [{"role": "user", "content": content}]})
    if r.status_code >= 400:
        raise PaidError(f"HTTP {r.status_code}: {_err_text(r)}")
    data = r.json()
    text = data.get("output_text") or "".join(
        c.get("text") or "" for o in data.get("output") or [] if o.get("type") == "message"
        for c in o.get("content") or [] if c.get("type") == "output_text")
    u = data.get("usage") or {}
    return text, int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0)


def _err_text(r) -> str:
    try:
        j = r.json()
        err = j.get("error") or j.get("message")
        msg = err.get("message") if isinstance(err, dict) else err
    except ValueError:
        msg = None
    return str(msg or r.text)[:200]


def _anthropic(e: dict, prompt: str, images: list[str], timeout: int) -> tuple[str, int, int]:
    import anthropic
    client = anthropic.Anthropic(api_key=e["key"], timeout=float(timeout), max_retries=1)
    content: list | str = prompt
    if images:
        content = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": _jpeg_b64(p)}}
                   for p in images] + [{"type": "text", "text": prompt}]
    kw = dict(model=e["model"], max_tokens=16000, messages=[{"role": "user", "content": content}])
    try:
        if e["model"] in _CLAUDE_FALLBACK:
            msg = client.beta.messages.create(betas=["server-side-fallback-2026-07-01"], fallbacks="default", **kw)
        else:
            msg = client.messages.create(**kw)
    except anthropic.AuthenticationError:
        raise PaidError("API key Claude không hợp lệ") from None
    except anthropic.PermissionDeniedError as ex:
        raise PaidError(f"Key Claude không có quyền: {ex.message}") from None
    except anthropic.NotFoundError:
        raise PaidError(f"Không có model “{e['model']}”") from None
    except anthropic.RateLimitError:
        raise PaidError("Claude: vượt giới hạn tốc độ / hết hạn mức") from None
    except anthropic.BadRequestError as ex:
        raise PaidError(f"Claude từ chối yêu cầu: {ex.message}") from None
    except anthropic.APIStatusError as ex:
        raise PaidError(f"Claude lỗi máy chủ HTTP {ex.status_code}") from None
    except anthropic.APIConnectionError:
        raise PaidError("Không kết nối được tới Claude") from None
    if msg.stop_reason == "refusal":
        raise PaidError("Claude từ chối trả lời yêu cầu này")
    text = "".join(b.text for b in msg.content if b.type == "text")
    return text, int(msg.usage.input_tokens or 0), int(msg.usage.output_tokens or 0)


def _gemini(e: dict, prompt: str, images: list[str], timeout: int, json_mode: bool) -> tuple[str, int, int]:
    from google import genai
    from google.genai import types
    cfg = types.GenerateContentConfig(max_output_tokens=8192,
                                      response_mime_type="application/json" if json_mode else None)
    with genai.Client(api_key=e["key"], http_options=types.HttpOptions(timeout=timeout * 1000)) as client:
        contents = [prompt] + [types.Part.from_bytes(data=base64.b64decode(_jpeg_b64(p)), mime_type="image/jpeg")
                               for p in images]
        resp = client.models.generate_content(model=e["model"], contents=contents, config=cfg)
    um = getattr(resp, "usage_metadata", None)
    return (resp.text or "", getattr(um, "prompt_token_count", 0) or 0,
            (getattr(um, "candidates_token_count", 0) or 0) + (getattr(um, "thoughts_token_count", 0) or 0))


def call(e: dict, prompt: str, images: list[str] | None = None, timeout: int = 180, json_mode: bool = False) -> str:
    images = images or []
    if images and not PROVIDERS.get(e["provider"], ("", "", "", True))[3]:
        raise PaidError(f"{name(e)} không đọc được ảnh")
    t0 = time.time()
    if e["provider"] == "anthropic":
        text, tin, tout = _anthropic(e, prompt, images, timeout)
    elif e["provider"] == "gemini":
        text, tin, tout = _gemini(e, prompt, images, timeout, json_mode)
    elif e.get("api") == "responses":
        text, tin, tout = _responses(e, prompt, images, timeout)
    else:
        text, tin, tout = _openai_compat(e, prompt, images, timeout)
    if not text.strip():
        raise PaidError(f"{name(e)} trả về rỗng")
    try:
        from lasi import costs
        costs.record("text", f"paid:{e['provider']}", e["model"], tok_in=tin, tok_out=tout)
    except Exception:  # noqa: BLE001
        pass
    logger.info(f"paid_llm {name(e)}: {tin}+{tout} token, {time.time() - t0:.1f}s")
    return text


def ask(prompt: str, images: list[str] | None = None, timeout: int = 180, json_mode: bool = False) -> str:
    """Thử lần lượt các key trả phí đang bật; tất cả lỗi → PaidError."""
    errs = []
    for e in entries():
        if not e.get("enabled"):
            continue
        try:
            return call(e, prompt, images, timeout, json_mode)
        except Exception as ex:  # noqa: BLE001
            errs.append(f"{name(e)}: {str(ex)[:200]}")
            logger.warning(f"paid_llm {errs[-1]}")
    raise PaidError("AI trả phí: " + (" · ".join(errs) or "chưa có key nào đang bật"))


def test(e: dict) -> str:
    return call(e, "Trả lời đúng một từ: OK", timeout=60).strip()[:100]
