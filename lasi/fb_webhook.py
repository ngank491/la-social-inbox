"""Webhook Messenger / Fanpage cho tự trả lời (lasi.fb_inbox). Chạy: python -m lasi.fb_webhook (127.0.0.1:8100, service
la-social-fbhook).

Webhook chỉ báo "có việc mới": ghi data/state/fbinbox_trigger để la-social-fbinbox.path chạy ngay một lượt fb_inbox (đọc +
trả lời qua Graph API); timer 2 phút vẫn chạy dự phòng, nên KHÔNG có webhook phần mềm vẫn trả lời được (chậm tối đa 2 phút).
Cần webhook khi: hội thoại bấm từ quảng cáo có lời chào tự động bị Hộp thư Meta giữ (lỗi #10) — phải chọn app trong
Business Suite → Hộp thư → "Định tuyến cuộc trò chuyện", mà app chỉ hiện ở đó khi đã đăng ký webhook.

Mỗi app Facebook chỉ trỏ webhook về MỘT địa chỉ, nên phần mềm này cần app Facebook riêng. Địa chỉ Internet (Cài đặt
fb_webhook_url) phải được mở qua reverse proxy (HTTPS) → 127.0.0.1:8100, chỉ đường dẫn /fb/webhook.

    GET  /fb/webhook?hub.mode=subscribe&hub.verify_token=…&hub.challenge=…  → challenge
    POST /fb/webhook   (X-Hub-Signature-256 = HMAC-SHA256 bằng App Secret)  → 200 "ok"
"""
import hashlib
import hmac
import json
import secrets
import sys
import time

from loguru import logger
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import PlainTextResponse
from starlette.routing import Route

from lasi import paths, settings, social

PORT = 8100
TRIGGER = paths.FBINBOX_TRIGGER
MAX_BODY = 1024 * 1024
_last = {"t": 0.0}


def public_url() -> str:
    return (settings.load().get("fb_webhook_url") or "").strip()


def verify_token() -> str:
    tok = settings.load().get("fb_webhook_verify") or ""
    if not tok:
        tok = "lasi-" + secrets.token_urlsafe(18)
        settings.save({"fb_webhook_verify": tok})
    return tok


def subscribe(acc_id: str) -> dict:
    """Đăng ký page nhận webhook của app (cần để app hiện trong "Định tuyến cuộc trò chuyện")."""
    acc = social.account(acc_id)
    tok = social._token(acc)
    return social._req("POST", f"https://graph.facebook.com/{social.GRAPH}/{acc['remote_id']}/subscribed_apps",
                       data={"subscribed_fields": "messages,messaging_postbacks,feed", "access_token": tok})


def _signed(body: bytes, header: str) -> bool:
    secret = (social.app("facebook") or {}).get("client_secret") or ""
    if not secret or not header.startswith("sha256="):
        return False
    want = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, header[7:])


def _kick() -> None:
    """Báo la-social-fbinbox.path chạy ngay (gộp các sự kiện dồn trong 3 giây)."""
    now = time.time()
    if now - _last["t"] < 3:
        return
    _last["t"] = now
    TRIGGER.parent.mkdir(parents=True, exist_ok=True)
    TRIGGER.write_text(str(int(now)), encoding="utf-8")


async def hook(req: Request):
    if req.method == "GET":
        q = req.query_params
        if q.get("hub.mode") == "subscribe" and hmac.compare_digest(q.get("hub.verify_token", ""), verify_token()):
            logger.info("fb_webhook: Meta xác minh webhook thành công")
            return PlainTextResponse(q.get("hub.challenge", ""))
        return PlainTextResponse("forbidden", status_code=403)
    body = await req.body()
    if len(body) > MAX_BODY:
        return PlainTextResponse("too large", status_code=413)
    if not _signed(body, req.headers.get("x-hub-signature-256", "")):
        logger.warning("fb_webhook: sai chữ ký, bỏ qua")
        return PlainTextResponse("bad signature", status_code=403)
    try:
        data = json.loads(body or b"{}")
    except ValueError:
        return PlainTextResponse("bad json", status_code=400)
    kinds = set()
    for e in data.get("entry") or []:
        if e.get("messaging"):
            kinds.add("messaging")
        if e.get("standby"):
            kinds.add("standby")
        for ch in e.get("changes") or []:
            kinds.add(str(ch.get("field")))
    logger.info(f"fb_webhook: nhận sự kiện {data.get('object')} {sorted(kinds)} ({len(data.get('entry') or [])} mục)")
    if data.get("object") == "page" and kinds & {"messaging", "standby", "feed"}:
        _kick()
    return PlainTextResponse("ok")


app = Starlette(routes=[Route("/fb/webhook", hook, methods=["GET", "POST"])])


if __name__ == "__main__":
    if "--token" in sys.argv:
        print(verify_token())
        sys.exit(0)
    if "--subscribe" in sys.argv:
        from lasi import fb_inbox
        for acc_id, cfg in fb_inbox.load()["pages"].items():
            if cfg.get("enabled"):
                print(acc_id, subscribe(acc_id))
        sys.exit(0)
    import uvicorn
    verify_token()
    uvicorn.run(app, host="127.0.0.1", port=PORT, log_level="info", proxy_headers=False, access_log=False)
