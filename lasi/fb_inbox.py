"""Tự trả lời bình luận + tin nhắn Messenger của Fanpage bằng AI (dịch vụ la-social-fbinbox: timer 2 phút + khi webhook
báo có tin mới). Thông tin doanh nghiệp nhập riêng cho từng page; việc cần nhân viên được đánh dấu trên trang Trả lời tự động.

- Đọc bằng Graph API (token Page đã kết nối): bình luận trên bài / Reels gần đây (`/{page}/feed`, `/{page}/video_reels`,
  filter=stream) và hội thoại Messenger (`/{page}/conversations`).
- Chỉ trả lời việc MỚI sau lúc bật (`since`), mỗi bình luận / lượt tin nhắn một lần; bỏ qua nếu Page đã trả lời.
- AI (lasi.ai, thứ tự ở Cài đặt AI) viết câu trả lời theo thông tin doanh nghiệp + "kiến thức" người dùng nhập.
  AI được bỏ qua (spam, chửi bới…) và "chuyển người thật" (khiếu nại, đòi gặp nhân viên, hỏi chi tiết kiến thức không có)
  → vẫn trả lời lịch sự, đánh dấu "Cần nhân viên".
- Tự dừng khi người thật trả lời (pause_human, mặc định bật): tin nhắn / bình luận của Page mà KHÔNG phải AI gửi
  (không trùng mã, không trùng chữ với câu AI đã gửi — danh sách "sent") → AI không trả lời hội thoại / chuỗi bình
  luận đó trong pause_hours giờ kể từ lần người thật trả lời gần nhất; tin khách gửi trong khoảng đó để người thật lo
  (hết giờ AI cũng không trả lời lại tin cũ, chỉ trả lời tin mới sau đó). Không tính: tin của Page trước tin đầu tiên
  của khách (lời chào tự động của quảng cáo), tin hệ thống Meta (PAGE_SYSTEM) và tin gửi trong vòng AUTO_GAP giây sau
  tin trước đó (lời chào quảng cáo, trả lời tự động của Business Suite). Bấm "Bật lại" trên trang → bỏ qua các lần
  người thật trả lời trước lúc đó (resume).
- Quyền token: pages_read_engagement + pages_read_user_content + pages_manage_engagement (bình luận),
  pages_messaging (tin nhắn; chỉ trả lời trong 24 giờ kể từ tin của khách — messaging_type RESPONSE).
- Gửi lỗi (mạng, Facebook báo lỗi): giữ câu trả lời và thử lại theo RETRY_DELAYS; hết lượt hoặc sắp quá 24 giờ → đánh dấu
  "Cần nhân viên". Trước khi gửi lại có đối chiếu xem câu đó thật ra đã tới khách chưa (vd. mất mạng lúc chờ trả lời).
Lưu trữ: data/state/fb_inbox.json (cấu hình từng page, mã đã xử lý, nhật ký LOG_KEEP dòng gần nhất).
"""
import contextlib
import datetime
import json
import os
import re
import sys
import time
from zoneinfo import ZoneInfo

import requests
from filelock import FileLock
from loguru import logger

from lasi import paths, social

STATE = paths.STATE / "fb_inbox.json"
VN = ZoneInfo("Asia/Ho_Chi_Minh")
PER_RUN = 12                     # tối đa số câu trả lời mỗi lượt (tránh dồn quá nhanh)
DONE_KEEP = 3000
LOG_KEEP = 1000                  # đủ cho bản tổng hợp ngày (lasi.notify)
MSG_WINDOW = 24 * 3600 - 600     # Messenger chỉ cho trả lời trong 24 giờ
MSG_READ = 25                    # số tin gần nhất đọc mỗi hội thoại (để nhận ra người thật đã trả lời)
SENT_KEEP = 3000                 # mã + chữ các câu AI đã gửi (để nhận ra tin nào của Page là người thật gõ)
AUTO_GAP = 10                    # tin của Page gửi trong vòng bấy nhiêu giây sau tin trước = tự động, không phải người thật
PAUSE_HOURS = 12
RETRY_DELAYS = (120, 600, 1800, 3600)      # gửi lỗi → thử lại sau bấy nhiêu giây; hết danh sách thì chuyển nhân viên
RETRY_STALE = 6 * 3600           # quá hẹn thử lại lâu vậy mà việc không còn chờ trả lời → thôi
SYSTEM_MSG = re.compile(r"^(Bạn có thể gọi cho .+ trong 7 ngày tới|You can now call .+ for the next 7 days|.+ can now call you)\.?$",
                        re.IGNORECASE)

@contextlib.contextmanager
def _locked():
    os.makedirs(STATE.parent, exist_ok=True)
    lock = FileLock(str(STATE) + ".lock")
    lock.acquire()
    try:
        data = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
        data.setdefault("pages", {})
        data.setdefault("done", {})
        data.setdefault("log", [])
        data.setdefault("sent", {})       # acc_id → [{"id": mã đã chuẩn hóa, "t": chữ đã chuẩn hóa}]
        data.setdefault("paused", {})     # acc_id → {khóa: {kind, name, text, human_at, until}} (ảnh chụp lượt gần nhất)
        data.setdefault("resume", {})     # acc_id → {khóa: lúc bấm "Bật lại"}
        data.setdefault("retry", {})      # acc_id → {khóa: {n, next, entry}} câu gửi lỗi đang chờ thử lại
        data.setdefault("ai_fail", {})    # "acc|khóa" → việc AI chưa viết được câu trả lời (lasi.notify báo nếu kéo dài)
        yield data
        tmp = str(STATE) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.chmod(tmp, 0o600)
        os.replace(tmp, STATE)
    finally:
        lock.release()


def load() -> dict:
    with _locked() as d:
        return json.loads(json.dumps(d))


def config(acc_id: str) -> dict:
    cfg = dict(load()["pages"].get(acc_id) or {})
    cfg.setdefault("enabled", False)
    cfg.setdefault("comments", True)
    cfg.setdefault("messages", True)
    for k in ("biz_name", "tagline", "phone", "website", "knowledge"):
        cfg.setdefault(k, "")
    cfg.setdefault("pause_human", True)
    cfg.setdefault("pause_hours", PAUSE_HOURS)
    return cfg


def save_config(acc_id: str, **fields) -> None:
    with _locked() as d:
        cur = d["pages"].setdefault(acc_id, {})
        if fields.get("enabled") and not cur.get("enabled"):
            cur["since"] = int(time.time())     # bật lại: chỉ trả lời việc mới từ lúc này
        cur.update(fields)


def logs(acc_id: str | None = None, limit: int = 100) -> list[dict]:
    rows = [x for x in load()["log"] if not acc_id or x.get("acc") == acc_id]
    return rows[::-1][:limit]


def paused(acc_id: str) -> dict:
    """{khóa: {kind, name, text, human_at, until}} — hội thoại / chuỗi bình luận AI đang nhường người thật (còn hạn)."""
    now = time.time()
    return {k: v for k, v in (load()["paused"].get(acc_id) or {}).items() if v.get("until", 0) > now}


def resume(acc_id: str, key: str) -> None:
    """Bật lại AI cho một hội thoại / chuỗi bình luận: bỏ qua các lần người thật trả lời trước lúc này."""
    with _locked() as d:
        d["resume"].setdefault(acc_id, {})[key] = int(time.time())
        (d["paused"].get(acc_id) or {}).pop(key, None)


def _norm(text: str) -> str:
    return " ".join((text or "").lower().split())[:300]


def _bot_marks(d: dict, acc_id: str) -> tuple[set, set]:
    """(mã, chữ) các câu AI đã gửi — từ danh sách "sent" và nhật ký (bản ghi trước khi có "sent")."""
    ids, texts = set(), set()
    for x in d["sent"].get(acc_id) or []:
        ids.add(x.get("id"))
        texts.add(x.get("t"))
    for x in (d["retry"].get(acc_id) or {}).values():      # gửi báo lỗi nhưng có thể đã tới khách: vẫn là câu của AI
        texts.add(_norm(x["entry"].get("reply")))
    for x in d["log"]:
        if x.get("acc") == acc_id and x.get("status") == "đã trả lời":
            if x.get("remote"):
                ids.add(_mid(str(x["remote"]), x.get("kind")))
            texts.add(_norm(x.get("reply")))
    ids.discard(None)
    texts.discard("")
    return ids, texts


def _mid(remote_id: str, kind: str | None) -> str:
    return _cid(remote_id) if kind == "comment" else remote_id


def mark_seen(acc_id: str, at: int) -> None:
    """Đánh dấu đã xem một việc "Cần nhân viên" (theo thời điểm ghi nhật ký)."""
    with _locked() as d:
        for x in d["log"]:
            if x.get("acc") == acc_id and x.get("at") == at:
                x["seen"] = True


# ---------------------------------------------------------------- Graph API

def _graph(method: str, path: str, **kw) -> dict:
    """Mọi lỗi đều thành SocialError (đã che token): lỗi gốc của requests chứa cả địa chỉ gọi, có access_token."""
    try:
        r = requests.request(method, f"https://graph.facebook.com/{social.GRAPH}/{path}", timeout=40, **kw)
    except requests.RequestException as e:
        raise social.SocialError(f"Không kết nối được tới Facebook: {social.net_error(e)}") from None
    try:
        data = r.json() if r.content else {}
    except ValueError:
        raise social.SocialError(f"HTTP {r.status_code}: Facebook trả về nội dung không đọc được") from None
    if r.status_code >= 400 or "error" in data:
        raise social.SocialError(f"HTTP {r.status_code}: {(data.get('error') or {}).get('message') or r.text[:200]}")
    return data


def _g(tok: str, path: str, **q) -> dict:
    return _graph("GET", path, params=dict(q, access_token=tok))


def _p(tok: str, path: str, payload: dict) -> dict:
    return _graph("POST", path, json=dict(payload, access_token=tok))


def _ts(iso: str) -> int:
    return int(datetime.datetime.strptime(iso, "%Y-%m-%dT%H:%M:%S%z").timestamp())


def _cid(comment_id: str) -> str:
    """Cùng một bình luận có thể có mã '<bài>_<số>' hoặc '<video>_<số>' → so theo phần số."""
    return "c" + comment_id.rsplit("_", 1)[-1]


COMMENT_FIELDS = "comments.filter(stream).order(reverse_chronological).limit(50){id,from,message,attachment{type},created_time,parent{id}}"


def _threads(tok: str, page: str) -> list[dict]:
    """[{post_id, text, comments: [...]}] bài + Reels gần đây có bình luận."""
    out = []
    for path, text_key in ((f"{page}/feed", "message"), (f"{page}/video_reels", "description")):
        try:
            data = _g(tok, path, fields=f"id,{text_key},created_time,{COMMENT_FIELDS}", limit=15)
        except social.SocialError as e:
            logger.warning(f"fb_inbox {path}: {e}")
            continue
        for p in data.get("data") or []:
            cs = (p.get("comments") or {}).get("data") or []
            if cs:
                out.append({"post_id": p["id"], "text": (p.get(text_key) or "")[:600], "comments": cs})
    return out


ATTACH = {"sticker": "[nhãn dán]", "photo": "[ảnh]", "animated_image_share": "[ảnh động]", "video_inline": "[video]",
          "share": "[liên kết]"}


def _text(c: dict) -> str:
    """Chữ của bình luận; bình luận chỉ có nhãn dán / ảnh → "[nhãn dán]"… để AI cảm ơn ngắn."""
    msg = (c.get("message") or "").strip()
    att = (c.get("attachment") or {}).get("type")
    if att:
        msg = (msg + " " + ATTACH.get(att, "[" + att + "]")).strip()
    return msg


def new_comments(tok: str, page: str, since: int, done: set, bot: tuple[set, set] | None = None, pause: int = 0,
                 resumed: dict | None = None, held: list | None = None, retry: dict | None = None,
                 arrived: dict | None = None) -> list[dict]:
    """bot = (mã, chữ) câu AI đã gửi; pause > 0: bỏ qua chuỗi bình luận có người thật của Page trả lời trong pause giây
    gần đây (ghi vào held)."""
    seen, out = set(), []
    now = int(time.time())
    ids, texts = bot or (set(), set())
    resumed = resumed or {}
    for th in _threads(tok, page):
        cs = th["comments"]
        answered = {_cid(c["parent"]["id"]) for c in cs if (c.get("from") or {}).get("id") == page and c.get("parent")}
        human: dict[str, int] = {}               # gốc chuỗi bình luận → lần người thật của Page trả lời gần nhất
        if pause:
            for x in cs:
                if (x.get("from") or {}).get("id") != page or not x.get("parent"):
                    continue
                if _cid(x["id"]) in ids or _norm(x.get("message")) in texts:
                    continue                     # câu AI đã gửi
                root, t = _cid(x["parent"]["id"]), _ts(x["created_time"])
                if t > resumed.get(root, 0):
                    human[root] = max(human.get(root, 0), t)
        for c in cs:
            k = _cid(c["id"])
            if retry and k in retry and k not in done:
                hit = _arrived_comment(c, cs, page, retry[k])
                if hit:
                    arrived[k] = hit
                    continue
            if k in seen or k in done or k in answered:
                continue
            seen.add(k)
            if (c.get("from") or {}).get("id") == page:
                continue
            text = _text(c)
            if not text:
                continue
            if _ts(c["created_time"]) < since:
                continue
            root = _cid(c["parent"]["id"]) if c.get("parent") else k
            if root in human and _ts(c["created_time"]) <= human[root] + pause:
                # khách bình luận trong lúc người thật đang trực: việc của người thật — hết giờ nhường cũng không trả lời
                if held is not None and now < human[root] + pause:
                    held.append({"key": root, "kind": "comment", "name": (c.get("from") or {}).get("name") or "",
                                 "text": text[:300], "human_at": human[root], "until": human[root] + pause})
                continue
            thread = [x for x in cs if c.get("parent") and x.get("parent") and x["parent"]["id"] == c["parent"]["id"]]
            out.append({"key": k, "id": c["id"], "reply_to": (c.get("parent") or {}).get("id") or c["id"],
                        "name": (c.get("from") or {}).get("name") or "", "text": text, "post": th["text"],
                        "who": (c.get("from") or {}).get("id") or "",
                        "thread": sorted(thread, key=lambda x: x["created_time"])[-6:], "page": page})
    return out


# Tin hệ thống Meta ghi dưới tên Page (sự kiện quảng cáo, đổi giai đoạn khách tiềm năng, tác nhân AI của Meta, gọi điện)
# — không phải người thật, cũng không phải tin khách.
PAGE_SYSTEM = re.compile(r"(đã trả lời một quảng cáo|replied to an ad|^Đã đặt giai đoạn|lead stage|^Tác nhân AI|"
                         r"^Bạn đã tiếp quản|AI agent|^Bạn có thể gọi cho|can now call|"
                         # gắn nhãn tự động, khách trả lời bài viết / lời chào tự động, Page trả lời bình luận qua
                         # Messenger — đều do Meta ghi, không phải người trực gõ
                         r"^Đã thêm nhãn tự động|auto-label|đã trả lời về một bài viết|replied to (a|your) post|"
                         r"đã trả lời tin nhắn chào mừng tự động|replied to your (automated|welcome)|"
                         r"^Bạn đang phản hồi bình luận|you're replying to a comment)", re.IGNORECASE)


def _human_at(msgs: list[dict], page: str, ids: set, texts: set) -> int:
    """Lần gần nhất người thật của Page nhắn trong hội thoại (msgs mới → cũ); 0 nếu không có. Không tính: tin hệ thống
    (PAGE_SYSTEM), tin của Page trước tin đầu tiên của khách, câu AI đã gửi, tin gửi trong AUTO_GAP giây sau tin bất kỳ
    trước đó (lời chào quảng cáo ngay sau sự kiện "đã trả lời một quảng cáo", trả lời tự động của Business Suite)."""
    seen_cust, last_t, human = False, None, 0
    for m in reversed(msgs):                     # cũ → mới
        t = _ts(m["created_time"])
        prev, last_t = last_t, t
        if (m.get("from") or {}).get("id") != page:
            seen_cust = True
            continue
        text = (m.get("message") or "").strip()
        if PAGE_SYSTEM.search(text) or not seen_cust:
            continue
        if m.get("id") in ids or _norm(text) in texts:
            continue                             # câu AI đã gửi
        if prev is not None and t - prev <= AUTO_GAP:
            continue                             # tự động, gửi ngay sau tin trước
        human = max(human, t)
    return human


def _arrived_comment(c: dict, cs: list[dict], page: str, waiting: dict) -> str | None:
    """Mã câu trả lời nếu câu báo gửi lỗi thật ra đã nằm trong chuỗi bình luận, sau bình luận c."""
    root, want = _cid((c.get("parent") or c)["id"]), _norm(waiting["entry"].get("reply"))
    return next((x["id"] for x in cs if (x.get("from") or {}).get("id") == page and x.get("parent")
                 and _cid(x["parent"]["id"]) == root and x["created_time"] >= c["created_time"]
                 and _norm(x.get("message")) == want), None)


def _arrived_messages(msgs: list[dict], page: str, retry: dict, arrived: dict) -> None:
    """Như trên, cho hội thoại Messenger (msgs mới → cũ)."""
    for i, m in enumerate(msgs):
        k = "m" + m["id"]
        if k in retry:
            want = _norm(retry[k]["entry"].get("reply"))
            hit = next((x["id"] for x in msgs[:i] if (x.get("from") or {}).get("id") == page
                        and _norm(x.get("message")) == want), None)
            if hit:
                arrived[k] = hit


def new_messages(tok: str, page: str, since: int, done: set, bot: tuple[set, set] | None = None, pause: int = 0,
                 resumed: dict | None = None, held: list | None = None, retry: dict | None = None,
                 arrived: dict | None = None) -> list[dict]:
    data = _g(tok, f"{page}/conversations", platform="messenger", limit=20,
              fields=f"id,updated_time,participants,messages.limit({MSG_READ}){{id,from,message,created_time}}")
    out = []
    now = int(time.time())
    for conv in data.get("data") or []:
        if _ts(conv["updated_time"]) < since:
            continue
        msgs = (conv.get("messages") or {}).get("data") or []      # mới nhất trước
        if retry:
            _arrived_messages(msgs, page, retry, arrived)
        if not msgs or (msgs[0].get("from") or {}).get("id") == page:
            continue
        last = msgs[0]
        if SYSTEM_MSG.match((last.get("message") or "").strip()):
            continue                     # thông báo hệ thống của Messenger ("Bạn có thể gọi cho … trong 7 ngày tới")
        k = "m" + last["id"]
        t = _ts(last["created_time"])
        if k in done or t < since or now - t > MSG_WINDOW:
            continue
        if pause:
            ids, texts = bot or (set(), set())
            ck = "conv:" + conv["id"]
            h = _human_at(msgs, page, ids, texts)
            if h and t <= h + pause and h > (resumed or {}).get(ck, 0):
                # khách nhắn trong lúc người thật đang trực: việc của người thật — hết giờ nhường cũng không trả lời
                if held is not None and now < h + pause:
                    held.append({"key": ck, "kind": "message", "name": (last.get("from") or {}).get("name") or "",
                                 "text": (last.get("message") or "")[:300], "human_at": h, "until": h + pause})
                continue
        cust = last.get("from") or {}
        if not cust.get("id"):
            cust = next((p for p in (conv.get("participants") or {}).get("data") or [] if p.get("id") != page), {})
        if not cust.get("id"):
            continue
        hist = [{"who": "page" if (m.get("from") or {}).get("id") == page else "khach", "text": m.get("message") or ""}
                for m in reversed(msgs)]
        out.append({"key": k, "psid": cust["id"], "name": cust.get("name") or "", "text": last.get("message") or "",
                    "history": hist, "page": page, "expires": t + MSG_WINDOW})
    return out


# ---------------------------------------------------------------- AI

PROMPT = """Bạn là nhân viên trực Fanpage "{brand}"{tagline}, đang trả lời {where} của khách.
{contact}
Kiến thức về dịch vụ (chỉ dùng thông tin này, KHÔNG bịa thêm):
{knowledge}

Cách nói — như một nhân viên thật đang nhắn tin, không phải bot:
- Trả lời thẳng vào đúng điều khách hỏi. Câu hỏi đơn giản (địa chỉ ở đâu, có làm cái này không, mấy giờ mở cửa,
  khách cảm ơn / chào / khen) → 1 câu ngắn là đủ, KHÔNG kèm lời mời gọi điện, nhắn Zalo hay để lại số.
  Vd. "Địa chỉ ở đâu vậy?" → "Bên em ở <địa chỉ trong kiến thức> ạ." — chỉ vậy, không thêm gì.
- Chỉ đưa số điện thoại / xin số / mời nhắn Zalo khi thật sự cần: khách hỏi giá, muốn báo giá, khảo sát, tư vấn chi
  tiết, hẹn gặp, hoặc hỏi cách liên hệ. Trong hội thoại đã đưa số / đã xin số rồi thì không nhắc lại.
- {length} Viết như nhắn tin: câu ngắn, giọng tự nhiên, thân thiện; không gạch đầu dòng, không in đậm, không hashtag,
  tối đa 1 emoji (thường không cần). Không lặp lại câu hỏi của khách.
- Tránh văn mẫu: không mở đầu bằng "Cảm ơn anh/chị đã quan tâm…", không câu nào cũng bắt đầu bằng "Dạ" hay kết thúc
  bằng "nhé", không nhắc tên thương hiệu khi không cần, đổi cách diễn đạt theo từng khách và từng câu hỏi.
- Xưng "em", gọi khách "anh" / "chị" theo tên hoặc cách khách xưng (không rõ thì "anh/chị", chỉ một lần trong câu trả lời).
  Trả lời bằng ngôn ngữ khách dùng.
- Khách hỏi nhiều ý → trả lời đủ các ý, gọn. Cần thêm thông tin để tư vấn → hỏi 1 câu (tối đa 2), đúng điều còn thiếu.
- KHÔNG bịa giá, thời gian hoàn thành, khuyến mãi, cam kết hay số liệu không có trong kiến thức. Hỏi giá mà kiến thức
  không có con số → nói ngắn giá tùy điều gì, hỏi thêm thông tin cần để báo giá (hoặc xin số để nhân viên báo).
- {privacy}
- Nếu khách hỏi có phải máy / AI trả lời không thì nói thật là trợ lý tự động và nhân viên sẽ hỗ trợ thêm.
- skip=true (không trả lời) khi: spam, quảng cáo của người khác, chỉ tag tên người khác, chửi bới / xúc phạm, nội dung
  không liên quan và không cần phản hồi. Bình luận chỉ có emoji / khen ngắn / [nhãn dán] / [ảnh] → cảm ơn ngắn
  gọn (không skip).
- handover=true khi: khiếu nại / phàn nàn, đòi gặp người thật, vấn đề hợp đồng / thanh toán / hoàn tiền, câu hỏi chi tiết
  mà kiến thức không có. Khi đó vẫn viết câu trả lời lịch sự rằng nhân viên sẽ liên hệ / phản hồi sớm.

{context}

Trả về đúng JSON: {{"reply": "câu trả lời", "skip": false, "handover": false, "reason": "lý do ngắn"}}"""


def draft(kind: str, item: dict, cfg: dict, page_name: str) -> dict:
    from lasi import ai
    if kind == "comment":
        ctx = (f'Bài đăng: """{item["post"][:500]}"""\n'
               + ("Các bình luận trước trong chuỗi:\n" + "\n".join(
                   f'- {(x.get("from") or {}).get("name") or "?"}: {_text(x)[:300]}' for x in item["thread"])
                  + "\n" if len(item["thread"]) > 1 else "")
               + f'Bình luận cần trả lời (của {item["name"] or "khách"}): """{item["text"][:800]}"""')
        where, length = "bình luận", "Bình luận: 1 câu, nhiều nhất 2 câu (~35 từ)."
        privacy = ("Bình luận là công khai: không hỏi / nhắc thông tin cá nhân. Chỉ khi khách hỏi giá / cần tư vấn chi "
                   "tiết mới mời nhắn tin cho Page (nói tự nhiên, mỗi lần một kiểu).")
    else:
        ctx = ("Hội thoại Messenger (cũ → mới):\n" + "\n".join(
            f'{"Page" if h["who"] == "page" else "Khách"}: {h["text"][:500]}' for h in item["history"][-12:])
               + f'\nTrả lời tin nhắn mới nhất của {item["name"] or "khách"}.')
        where, length = "tin nhắn Messenger", "Tin nhắn: thường 1–3 câu; câu hỏi đơn giản 1 câu; tối đa 5 câu khi cần giải thích."
        privacy = ("Khi khách cần báo giá / tư vấn chi tiết và đã nói được nhu cầu thì xin số điện thoại để nhân viên "
                   "gọi lại; đừng xin số ngay câu đầu nếu khách chỉ hỏi một thông tin đơn giản.")
    phone, web = (cfg.get("phone") or "").strip(), (cfg.get("website") or "").strip()
    contact = " · ".join(x for x in (f"điện thoại / Zalo {phone}" if phone else "", f"website {web}" if web else "") if x)
    tagline = (cfg.get("tagline") or "").strip()
    prompt = PROMPT.format(where=where, brand=(cfg.get("biz_name") or "").strip() or page_name,
                           tagline=f" ({tagline})" if tagline else "",
                           contact=f"Thông tin liên hệ: {contact}." if contact else "", call=f" hoặc gọi {phone}" if phone else "",
                           knowledge=(cfg.get("knowledge") or "(không có)").strip()[:8000], length=length,
                           privacy=privacy, context=ctx)
    data, used = ai.ask(prompt)
    reply = str(data.get("reply") or "").strip()
    return {"reply": reply[:1900], "skip": bool(data.get("skip")) or not reply, "handover": bool(data.get("handover")),
            "reason": str(data.get("reason") or "")[:200], "ai": used}


# ---------------------------------------------------------------- vòng chạy

def _log(d: dict, entry: dict) -> None:
    """Thêm một dòng nhật ký; việc đang chờ thử lại chỉ giữ một dòng (dòng mới thay dòng lỗi trước)."""
    d["log"] = [x for x in d["log"] if not (x.get("next_try") and x.get("acc") == entry["acc"]
                                            and x.get("key") == entry["key"])]
    d["log"].append(entry)
    d["log"] = d["log"][-LOG_KEEP:]


def _record(acc_id: str, key: str, entry: dict, expires: int | None = None) -> None:
    """Ghi kết quả. Gửi lỗi: hẹn thử lại, chưa tính là xong; hết lượt (hoặc quá hạn expires) → cần nhân viên."""
    now = int(time.time())
    entry = dict(entry, acc=acc_id, key=key, at=now)
    with _locked() as d:
        d["ai_fail"].pop(f"{acc_id}|{key}", None)
        waiting = d["retry"].setdefault(acc_id, {})
        tries = (waiting.pop(key, None) or {}).get("n", 0) + 1
        if entry.get("status") == "lỗi":
            nxt = now + RETRY_DELAYS[tries - 1] if tries <= len(RETRY_DELAYS) else None
            if nxt and not (expires and nxt >= expires):
                waiting[key] = {"n": tries, "next": nxt,
                                "entry": {k: v for k, v in entry.items() if k not in ("status", "error", "at")}}
                _log(d, dict(entry, tries=tries, next_try=nxt))
                return
            entry.update(tries=tries, handover=True, reason=f"Không gửi được sau {tries} lần thử, cần trả lời tay")
        if entry.get("status") == "đã trả lời":
            sent = d["sent"].setdefault(acc_id, [])
            sent.append({"id": _mid(str(entry.get("remote") or ""), entry.get("kind")) or None,
                         "t": _norm(entry.get("reply"))})
            d["sent"][acc_id] = sent[-SENT_KEEP:]
        done = d["done"].setdefault(acc_id, [])
        done.append(key)
        d["done"][acc_id] = done[-DONE_KEEP:]
        _log(d, entry)


def _said(item: dict) -> str:
    """Các tin khách gửi liền nhau chưa được trả lời (khách hay tách số điện thoại thành tin riêng)."""
    got = []
    for h in reversed(item.get("history") or []):
        if h["who"] == "page":
            if PAGE_SYSTEM.search(h["text"]):
                continue
            break
        if h["text"]:
            got.append(h["text"])
    return "\n".join(reversed(got))[:1500] or item["text"][:1500]


def _ai_failed(acc_id: str, item: dict, error: str) -> None:
    now = int(time.time())
    with _locked() as d:
        x = d["ai_fail"].setdefault(f"{acc_id}|{item['key']}", {"at": now})
        x.update(acc=acc_id, last=now, name=item["name"], who=item.get("psid") or item.get("who") or "", text=_said(item)[:500],
                 error=error[:200])
        d["ai_fail"] = {k: v for k, v in d["ai_fail"].items() if v["last"] > now - 86400}


def _drop_stale(d: dict, acc_id: str, now: int) -> None:
    """Bỏ hẹn thử lại đã quá lâu: người thật đã trả lời, khách nhắn tiếp, hoặc page đã tắt rồi bật lại."""
    waiting = d["retry"].get(acc_id) or {}
    for key in [k for k, v in waiting.items() if now - v["next"] > RETRY_STALE]:
        del waiting[key]
        for x in d["log"]:
            if x.get("acc") == acc_id and x.get("key") == key and x.pop("next_try", None):
                x["error"] = f"{x.get('error', '')} · đã thôi thử lại vì việc này không còn chờ trả lời"


def _send_msg(tok: str, page: str, psid: str, text: str) -> dict:
    """Gửi tin Messenger; hội thoại đang bị app khác giữ (#10 — vd lời chào tự động của quảng cáo, Hộp thư Meta) thì
    lấy lại quyền (take_thread_control, cần trang chọn app trong "Định tuyến cuộc trò chuyện") rồi gửi lại một lần."""
    payload = {"recipient": {"id": psid}, "messaging_type": "RESPONSE", "message": {"text": text}}
    try:
        return _p(tok, f"{page}/messages", payload)
    except social.SocialError as e:
        if "(#10)" not in str(e):
            raise
        try:
            _p(tok, "me/take_thread_control", {"recipient": {"id": psid}, "metadata": "LA Social Inbox tự trả lời"})
        except social.SocialError as e2:
            raise social.SocialError(f"{e} · lấy lại hội thoại không được: {e2}") from None
        return _p(tok, f"{page}/messages", payload)


def _handle(acc: dict, cfg: dict, kind: str, item: dict, dry: bool) -> dict:
    tok = social._token(acc)
    # thử lại: dùng đúng câu đã viết, không gọi AI lần nữa
    try:
        res = item.get("written") or draft(kind, item, cfg, acc["name"])
    except Exception as e:
        if not dry:
            _ai_failed(acc["id"], item, str(e))
        raise
    entry = {"kind": kind, "name": item["name"], "text": item["text"][:500], "reply": res["reply"],
             "skip": res["skip"], "handover": res["handover"], "reason": res["reason"], "ai": res["ai"],
             "who": item.get("psid") or item.get("who") or "", "said": _said(item)}
    if dry:
        return dict(entry, status="thử")
    if not res["skip"]:
        try:
            if kind == "comment":
                r = _p(tok, f"{item['reply_to']}/comments", {"message": res["reply"]})
            else:
                r = _send_msg(tok, acc["remote_id"], item["psid"], res["reply"])
            entry.update(status="đã trả lời", remote=r.get("id") or r.get("message_id"))
        except social.SocialError as e:
            entry.update(status="lỗi", error=str(e)[:300])
    else:
        entry["status"] = "bỏ qua"
    _record(acc["id"], item["key"], entry, item.get("expires"))
    return entry


def pending(acc_id: str) -> list[tuple[str, dict]]:
    """Việc mới chưa xử lý của một page (không gọi AI)."""
    acc = social.account(acc_id)
    cfg = config(acc_id)
    d = load()
    done = set(d["done"].get(acc_id) or [])
    since = int(cfg.get("since") or time.time())
    tok, page = social._token(acc), acc["remote_id"]
    pause = int(float(cfg.get("pause_hours") or 0) * 3600) if cfg.get("pause_human", True) else 0
    bot = _bot_marks(d, acc_id)
    resumed = d["resume"].get(acc_id) or {}
    held: list[dict] = []
    items: list[tuple[str, dict]] = []
    retry = {k: v for k, v in (d["retry"].get(acc_id) or {}).items() if k not in done}
    arrived: dict[str, str] = {}
    if cfg.get("messages"):
        items += [("message", x) for x in new_messages(tok, page, since, done, bot, pause, resumed, held,
                                                       retry, arrived)]
    if cfg.get("comments"):
        items += [("comment", x) for x in new_comments(tok, page, since, done, bot, pause, resumed, held,
                                                       retry, arrived)]
    for key, remote in arrived.items():       # báo lỗi nhưng thật ra đã tới khách → ghi là đã trả lời, không gửi lại
        _record(acc_id, key, dict(retry[key]["entry"], status="đã trả lời", remote=remote))
    now = int(time.time())
    items = [(kind, dict(x, written=retry[x["key"]]["entry"]) if x["key"] in retry else x) for kind, x in items
             if x["key"] not in retry or retry[x["key"]]["next"] <= now]
    with _locked() as dd:
        _drop_stale(dd, acc_id, now)
        snap = {}
        for h in held:
            if h["key"] not in snap or h["human_at"] > snap[h["key"]]["human_at"]:
                snap[h["key"]] = h
        dd["paused"][acc_id] = snap
        cut = int(time.time()) - 7 * 86400   # dọn mốc "Bật lại" cũ
        dd["resume"][acc_id] = {k: v for k, v in (dd["resume"].get(acc_id) or {}).items() if v > cut}
    return items


def poll_once(dry: bool = False) -> int:
    n = 0
    for acc_id, raw in load()["pages"].items():
        cfg = config(acc_id)
        acc = social.account(acc_id)
        if not cfg["enabled"] or not acc or acc.get("status") == "needs_login":
            continue
        try:
            items = pending(acc_id)
        except Exception as e:  # noqa: BLE001
            logger.warning(f"fb_inbox {acc['name']}: {e}")
            continue
        for kind, item in items[:PER_RUN - n]:
            try:
                e = _handle(acc, cfg, kind, item, dry)
                logger.info(f"fb_inbox {acc['name']} {kind} {item['key']}: {e['status']} — {e['reply'][:80]}")
                n += 1
            except Exception as e:  # noqa: BLE001 - AI hết lượt… → lượt sau thử lại
                logger.warning(f"fb_inbox {acc['name']} {kind}: {e}")
        if n >= PER_RUN:
            break
    return n


def main() -> int:
    from lasi import costs
    costs.set_context(source="trả lời Facebook")
    poll_once(dry="--dry" in sys.argv)
    return 0


if __name__ == "__main__":
    sys.exit(main())
