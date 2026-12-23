"""Kết nối tài khoản + đăng video lên mạng xã hội bằng API CHÍNH THỨC: YouTube (Data API v3), Facebook Fanpage
(Graph API: Reels / video), TikTok (Content Posting API: hộp nháp hoặc đăng thẳng).

- Ứng dụng (client id / secret từng nền tảng) và token tài khoản: data/state/social.json (chmod 600).
- Kết nối kiểu "dán link": tạo link đăng nhập → đăng nhập → dán địa chỉ trình duyệt chuyển tới (có code=…) vào phần mềm.
- Lịch đăng: bảng social_posts trong data/inbox.db; bộ chạy la-social-poster (mỗi phút + khi có lịch mới).
- YouTube hẹn giờ ngay trên YouTube (yt_native): tải lên sớm ở chế độ Riêng tư kèm publishAt, YouTube tự công khai.
- Token Facebook dùng cho cả tự trả lời (lasi.fb_inbox): quyền đọc / trả lời bình luận, nhắn tin Messenger.
"""
import base64
import contextlib
import hashlib
import json
import os
import re
import secrets
import time
from urllib.parse import parse_qs, urlencode, urlparse

import requests
from filelock import FileLock
from loguru import logger

from lasi import db as _dbmod, paths, settings

STATE = paths.STATE / "social.json"
TRIGGER = paths.SOCIAL_TRIGGER
GRAPH = "v26.0"
PLATFORMS = {"youtube": "YouTube", "facebook": "Facebook", "tiktok": "TikTok"}
ICONS = {"youtube": "▶️", "facebook": "📘", "tiktok": "🎵"}
DEFAULT_REDIRECT = {"youtube": "http://localhost:8765/", "facebook": "https://localhost/", "tiktok": ""}
YT_PRIVACY = {"public": "Công khai", "unlisted": "Không công khai (ai có link mới xem)", "private": "Riêng tư"}
TT_MODES = {"inbox": "Gửi vào hộp nháp TikTok (bạn mở app TikTok để bấm đăng)",
            "direct": "Đăng thẳng (cần ứng dụng TikTok đã qua xét duyệt; chưa duyệt chỉ đăng được Riêng tư)"}
TT_PRIVACY = {"PUBLIC_TO_EVERYONE": "Công khai", "MUTUAL_FOLLOW_FRIENDS": "Bạn bè", "FOLLOWER_OF_CREATOR": "Người theo dõi",
              "SELF_ONLY": "Chỉ mình tôi"}
YT_FORMATS = {"shorts": "Shorts", "video": "Video thường"}
FB_FORMATS = {"reels": "Reels", "video": "Video thường"}
STATUS = {"scheduled": "Chờ đăng", "posting": "Đang đăng", "done": "Đã đăng", "error": "Lỗi", "canceled": "Đã hủy",
          "uploaded": "Đã tải lên YouTube, chờ công khai"}
UA = {"User-Agent": "LASocialInbox/1.0"}


_SECRET = re.compile(r"""((?:access_token|refresh_token|fb_exchange_token|client_secret|appsecret_proof|[?&]code)
                         ["']?\s*[:=]\s*["']?)[^&\s"',)}]+""", re.IGNORECASE | re.VERBOSE)
_BARE_TOKEN = re.compile(r"\bEAA[A-Za-z0-9]{12,}|(?<=Bearer )\S+|(?<=OAuth )[A-Za-z0-9._-]{20,}")


def redact(text) -> str:
    """Che token / secret trong chữ sẽ ghi nhật ký hoặc hiện lên giao diện."""
    return _BARE_TOKEN.sub("***", _SECRET.sub(r"\1***", str(text)))


class SocialError(RuntimeError):
    """Lỗi hiện cho người dùng và ghi nhật ký: luôn được che token."""

    def __init__(self, message=""):
        super().__init__(redact(message))


def net_error(e: requests.RequestException) -> str:
    """Mô tả lỗi mạng KHÔNG kèm địa chỉ gọi: str(e) của requests chứa cả URL, có thể có access_token."""
    if isinstance(e, requests.Timeout):
        return "quá thời gian chờ"
    if isinstance(e, requests.exceptions.SSLError):
        return "lỗi bảo mật SSL"
    if isinstance(e, requests.ConnectionError):
        return "mất kết nối mạng"
    return type(e).__name__


# ---------------------------------------------------------------- lưu trữ

@contextlib.contextmanager
def _locked():
    os.makedirs(STATE.parent, exist_ok=True)
    lock = FileLock(str(STATE) + ".lock")
    lock.acquire()
    try:
        data = json.loads(STATE.read_text(encoding="utf-8")) if STATE.exists() else {}
        data.setdefault("apps", {})
        data.setdefault("accounts", [])
        data.setdefault("pending", {})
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


def app(platform: str) -> dict:
    a = dict(load()["apps"].get(platform) or {})
    a.setdefault("redirect_uri", DEFAULT_REDIRECT[platform])
    return a


def save_app(platform: str, **fields) -> None:
    with _locked() as d:
        cur = d["apps"].setdefault(platform, {})
        for k, v in fields.items():
            v = (v or "").strip() if isinstance(v, str) else v
            if k.endswith("secret") and not v:
                continue                        # để trống = giữ secret cũ
            cur[k] = v


def accounts(platform: str | None = None) -> list[dict]:
    return [a for a in load()["accounts"] if not platform or a["platform"] == platform]


def account(acc_id: str) -> dict | None:
    return next((a for a in load()["accounts"] if a["id"] == acc_id), None)


def public(acc: dict) -> dict:
    """Thông tin hiện trên giao diện (không có token)."""
    return {k: acc.get(k) for k in ("id", "platform", "name", "remote_id", "connected_at", "status", "detail")}


def _upsert(acc: dict) -> None:
    with _locked() as d:
        d["accounts"] = [a for a in d["accounts"] if a["id"] != acc["id"]] + [acc]


def _update(acc_id: str, **fields) -> None:
    with _locked() as d:
        for a in d["accounts"]:
            if a["id"] == acc_id:
                a.update(fields)


def remove(acc_id: str) -> None:
    with _locked() as d:
        d["accounts"] = [a for a in d["accounts"] if a["id"] != acc_id]


def label(acc: dict | None) -> str:
    if not acc:
        return "(tài khoản đã gỡ)"
    return f"{PLATFORMS[acc['platform']]} · {acc['name']}"


# ---------------------------------------------------------------- kết nối (OAuth "dán link")

def _req(method: str, url: str, **kw) -> dict:
    kw.setdefault("timeout", 40)
    kw["headers"] = {**UA, **kw.get("headers", {})}
    try:
        r = requests.request(method, url, **kw)
    except requests.RequestException as e:
        raise SocialError(f"Không kết nối được tới {urlparse(url).netloc}: {net_error(e)}") from None
    try:
        data = r.json()
    except ValueError:
        data = {"raw": r.text[:300]}
    if r.status_code >= 400 or (isinstance(data, dict) and data.get("error") and data.get("error") not in ({}, "")
                                and not (isinstance(data["error"], dict) and data["error"].get("code") == "ok")):
        raise SocialError(_err(data, r.status_code))
    return data


def _err(data, status) -> str:
    e = data.get("error") if isinstance(data, dict) else None
    if isinstance(e, dict):
        msg = e.get("message") or e.get("code") or json.dumps(e)[:200]
        if e.get("log_id"):
            msg += f" (log {e['log_id']})"
    else:
        msg = data.get("error_description") or e or data.get("message") or data.get("raw") or ""
    return f"HTTP {status}: {msg}"[:400]


def auth_url(platform: str) -> str:
    a = app(platform)
    cid = a.get("client_key" if platform == "tiktok" else "client_id")
    if not cid or not a.get("client_secret"):
        raise SocialError("Chưa nhập thông tin ứng dụng (client id / secret).")
    if not a.get("redirect_uri"):
        raise SocialError("Chưa nhập địa chỉ chuyển hướng (redirect URI).")
    state = secrets.token_urlsafe(16)
    verifier = secrets.token_urlsafe(48)
    with _locked() as d:
        now = time.time()
        d["pending"] = {k: v for k, v in d["pending"].items() if now - v["at"] < 3600}
        d["pending"][state] = {"platform": platform, "verifier": verifier, "at": now}
    if platform == "youtube":
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
        return "https://accounts.google.com/o/oauth2/v2/auth?" + urlencode({
            "client_id": cid, "redirect_uri": a["redirect_uri"], "response_type": "code", "state": state,
            "scope": "https://www.googleapis.com/auth/youtube.upload https://www.googleapis.com/auth/youtube.readonly",
            "access_type": "offline", "prompt": "consent select_account", "code_challenge": challenge,
            "code_challenge_method": "S256"})
    if platform == "facebook":
        # app kiểu "Facebook Login for Business" bắt buộc config_id (cấu hình chứa sẵn quyền + Fanpage), bỏ qua scope
        q = {"client_id": cid, "redirect_uri": a["redirect_uri"], "state": state, "response_type": "code"}
        if a.get("config_id"):
            q.update(config_id=a["config_id"], override_default_response_type="true")
        else:
            q["scope"] = ("pages_show_list,pages_read_engagement,pages_manage_posts,publish_video,"
                          "pages_read_user_content,pages_manage_engagement,pages_messaging")   # + tự trả lời (lasi.fb_inbox)
        return f"https://www.facebook.com/{GRAPH}/dialog/oauth?" + urlencode(q)
    scope = "user.info.basic,video.upload" + (",video.publish" if a.get("mode") == "direct" else "")
    return "https://www.tiktok.com/v2/auth/authorize/?" + urlencode({
        "client_key": cid, "redirect_uri": a["redirect_uri"], "state": state, "response_type": "code", "scope": scope})


def _code_from(pasted: str) -> tuple[str, dict]:
    pasted = (pasted or "").strip()
    q = parse_qs(urlparse(pasted).query) if "://" in pasted or pasted.startswith("?") else {}
    if q.get("error"):
        raise SocialError(f"Nền tảng từ chối: {q.get('error_description', q['error'])[0]}")
    code = (q.get("code") or [pasted if "://" not in pasted else ""])[0]
    state = (q.get("state") or [""])[0]
    if not code:
        raise SocialError("Không thấy mã đăng nhập (code=…) trong địa chỉ đã dán.")
    pend = {}
    if state:
        with _locked() as d:
            pend = d["pending"].pop(state, None) or {}
        if not pend:
            raise SocialError("Link đăng nhập đã hết hạn hoặc đã dùng — bấm tạo link mới.")
    return code, pend


def finish_auth(platform: str, pasted: str) -> list[str]:
    """Đổi mã lấy token, lưu tài khoản. Trả về tên các tài khoản đã kết nối."""
    code, pend = _code_from(pasted)
    if pend and pend.get("platform") != platform:
        raise SocialError("Link này là của nền tảng khác.")
    a = app(platform)
    now = int(time.time())
    if platform == "youtube":
        tok = _req("POST", "https://oauth2.googleapis.com/token", data={
            "code": code, "client_id": a["client_id"], "client_secret": a["client_secret"],
            "redirect_uri": a["redirect_uri"], "grant_type": "authorization_code",
            **({"code_verifier": pend["verifier"]} if pend.get("verifier") else {})})
        if not tok.get("refresh_token"):
            raise SocialError("Google không trả refresh token — gỡ quyền ứng dụng ở myaccount.google.com/permissions "
                              "rồi kết nối lại.")
        acc = {"platform": "youtube", "access_token": tok["access_token"], "refresh_token": tok["refresh_token"],
               "expires_at": now + int(tok.get("expires_in", 3600)) - 60, "connected_at": now, "status": "ok",
               "scope": tok.get("scope", ""),
               # nhớ ứng dụng Google đã cấp token: sau này đổi Client ID / secret, kênh này vẫn tự làm mới được
               "client_id": a["client_id"], "client_secret": a["client_secret"]}
        ch = _req("GET", "https://www.googleapis.com/youtube/v3/channels", params={"part": "snippet", "mine": "true"},
                  headers={"Authorization": f"Bearer {tok['access_token']}"})
        items = ch.get("items") or []
        if not items:
            raise SocialError("Tài khoản Google này chưa có kênh YouTube.")
        names = []
        for it in items:
            _upsert(dict(acc, id=f"yt-{it['id']}", remote_id=it["id"], name=it["snippet"]["title"]))
            names.append(it["snippet"]["title"])
        return names
    if platform == "facebook":
        tok = _req("GET", f"https://graph.facebook.com/{GRAPH}/oauth/access_token", params={
            "client_id": a["client_id"], "client_secret": a["client_secret"], "redirect_uri": a["redirect_uri"],
            "code": code})
        return facebook_from_token(tok["access_token"])
    tok = _req("POST", "https://open.tiktokapis.com/v2/oauth/token/", data={
        "client_key": a["client_key"], "client_secret": a["client_secret"], "code": code,
        "grant_type": "authorization_code", "redirect_uri": a["redirect_uri"]},
        headers={"Content-Type": "application/x-www-form-urlencoded"})
    if not tok.get("access_token"):
        raise SocialError(_err(tok, 200))
    info = _req("GET", "https://open.tiktokapis.com/v2/user/info/", params={"fields": "open_id,display_name"},
                headers={"Authorization": f"Bearer {tok['access_token']}"})
    user = (info.get("data") or {}).get("user") or {}
    name = user.get("display_name") or tok.get("open_id", "")[:10]
    _upsert({"id": f"tt-{tok['open_id']}", "platform": "tiktok", "remote_id": tok["open_id"], "name": name,
             "access_token": tok["access_token"], "refresh_token": tok.get("refresh_token"),
             "expires_at": now + int(tok.get("expires_in", 86400)) - 120,
             "refresh_expires_at": now + int(tok.get("refresh_expires_in", 0) or 0),
             "scope": tok.get("scope", ""), "connected_at": now, "status": "ok"})
    return [name]


def facebook_from_token(user_token: str) -> list[str]:
    """Token người dùng (từ đăng nhập, hoặc dán từ Graph API Explorer) → token dài hạn → token các Fanpage."""
    a = app("facebook")
    if not a.get("client_id") or not a.get("client_secret"):
        raise SocialError("Chưa nhập App ID / App Secret của ứng dụng Facebook.")
    long = _req("GET", f"https://graph.facebook.com/{GRAPH}/oauth/access_token", params={
        "grant_type": "fb_exchange_token", "client_id": a["client_id"], "client_secret": a["client_secret"],
        "fb_exchange_token": user_token.strip()})
    pages = _req("GET", f"https://graph.facebook.com/{GRAPH}/me/accounts",
                 params={"fields": "id,name,access_token,tasks", "limit": 100, "access_token": long["access_token"]})
    names = []
    now = int(time.time())
    for p in pages.get("data") or []:
        if "CREATE_CONTENT" not in (p.get("tasks") or ["CREATE_CONTENT"]):
            continue
        _upsert({"id": f"fb-{p['id']}", "platform": "facebook", "remote_id": p["id"], "name": p["name"],
                 "access_token": p["access_token"], "connected_at": now, "status": "ok"})
        names.append(p["name"])
    if not names:
        raise SocialError("Không thấy Fanpage nào bạn có quyền đăng bài (cần quyền pages_manage_posts, và bạn là "
                          "quản trị / biên tập viên của Trang).")
    return names


def _token(acc: dict) -> str:
    """Token còn hạn (tự làm mới YouTube / TikTok)."""
    now = time.time()
    if acc["platform"] == "facebook" or now < acc.get("expires_at", 0):
        return acc["access_token"]
    a = app(acc["platform"])
    if acc.get("client_id") and acc.get("client_secret"):   # làm mới bằng đúng ứng dụng Google đã cấp token cho kênh
        a = dict(a, client_id=acc["client_id"], client_secret=acc["client_secret"])
    try:
        if acc["platform"] == "youtube":
            tok = _req("POST", "https://oauth2.googleapis.com/token", data={
                "client_id": a["client_id"], "client_secret": a["client_secret"],
                "refresh_token": acc["refresh_token"], "grant_type": "refresh_token"})
            fields = {"access_token": tok["access_token"], "expires_at": int(now) + int(tok.get("expires_in", 3600)) - 60}
        else:
            tok = _req("POST", "https://open.tiktokapis.com/v2/oauth/token/", data={
                "client_key": a["client_key"], "client_secret": a["client_secret"],
                "grant_type": "refresh_token", "refresh_token": acc["refresh_token"]},
                headers={"Content-Type": "application/x-www-form-urlencoded"})
            if not tok.get("access_token"):
                raise SocialError(_err(tok, 200))
            fields = {"access_token": tok["access_token"], "refresh_token": tok.get("refresh_token", acc["refresh_token"]),
                      "expires_at": int(now) + int(tok.get("expires_in", 86400)) - 120}
    except SocialError as e:
        _update(acc["id"], status="needs_login", detail=str(e)[:200])
        if "unauthorized_client" in str(e) or "401" in str(e):
            raise SocialError(f"{label(acc)} được kết nối bằng ứng dụng Google khác với ứng dụng đang cài (đã đổi "
                              f"Client ID / secret) — kết nối lại kênh này ở trang Kết nối tài khoản. ({e})") from None
        raise SocialError(f"Phiên đăng nhập {label(acc)} đã hết — kết nối lại tài khoản. ({e})") from None
    _update(acc["id"], status="ok", detail="", **fields)
    acc.update(fields)
    return acc["access_token"]


def check(acc_id: str) -> str:
    """Kiểm tra tài khoản còn dùng được (không đăng gì)."""
    acc = account(acc_id)
    if not acc:
        raise SocialError("Không còn tài khoản này.")
    tok = _token(acc)
    try:
        if acc["platform"] == "youtube":
            _req("GET", "https://www.googleapis.com/youtube/v3/channels", params={"part": "id", "mine": "true"},
                 headers={"Authorization": f"Bearer {tok}"})
        elif acc["platform"] == "facebook":
            _req("GET", f"https://graph.facebook.com/{GRAPH}/{acc['remote_id']}",
                 params={"fields": "id,name", "access_token": tok})
        else:
            _req("GET", "https://open.tiktokapis.com/v2/user/info/", params={"fields": "open_id"},
                 headers={"Authorization": f"Bearer {tok}"})
    except SocialError as e:
        _update(acc_id, status="needs_login", detail=str(e)[:200])
        raise
    _update(acc_id, status="ok", detail="")
    return "Tài khoản dùng được."


# ---------------------------------------------------------------- nội dung bài đăng

def hashtags(text: str) -> list[str]:
    return [t.lstrip("#") for t in re.findall(r"#[\w]+", text or "")][:15]


def _probe(video: str) -> dict:
    import subprocess
    out = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                          "stream=width,height:stream_side_data=rotation:format=duration", "-of", "json", video],
                         capture_output=True, text=True, timeout=30).stdout
    d = json.loads(out or "{}")
    st = (d.get("streams") or [{}])[0]
    return {"w": int(st.get("width") or 0), "h": int(st.get("height") or 0),
            "duration": float((d.get("format") or {}).get("duration") or 0)}


# ---------------------------------------------------------------- đăng

def _synthetic() -> bool:
    return bool(settings.load().get("yt_synthetic", True))


def _youtube(acc, post) -> dict:
    tok = _token(acc)
    size = os.path.getsize(post["video"])
    title = re.sub(r"[<>]", "", post["title"]).strip()[:100] or "Video"
    desc = re.sub(r"[<>]", "", post["caption"])[:5000]
    info = _probe(post["video"])
    fits = info["h"] >= info["w"] and info["duration"] <= 180     # YouTube xếp vào Shorts: dọc / vuông, ≤ 3 phút
    want_short = (post.get("fmt") or "shorts") == "shorts"
    if want_short and fits and "#shorts" not in (title + desc).lower():
        if len(title) <= 92:
            title += " #Shorts"
        else:
            desc = (desc + "\n\n#Shorts").strip()
    tags = hashtags(post["caption"])[:15]
    while tags and sum(len(t) + (2 if " " in t else 0) + 1 for t in tags) > 480:
        tags.pop()
    # hẹn giờ trên YouTube: tải lên Riêng tư + publishAt (giờ hẹn còn ≥ NATIVE_MIN), YouTube tự công khai đúng giờ
    pub = int(post.get("run_at") or 0) if post.get("yt_native") and (post.get("privacy") or "public") == "public" else 0
    if pub and pub < time.time() + NATIVE_MIN:
        pub = 0
    meta = {"snippet": {"title": title, "description": desc, "tags": tags, "categoryId": "22"},
            "status": {"privacyStatus": "private" if pub else (post.get("privacy") or "public"),
                       "selfDeclaredMadeForKids": False,
                       **({"publishAt": _iso(pub)} if pub else {}),
                       # nhãn "Nội dung thay đổi / tổng hợp" (giọng đọc AI, ảnh AI) theo chính sách YouTube
                       **({"containsSyntheticMedia": True} if _synthetic() else {})}}
    try:
        r = requests.post("https://www.googleapis.com/upload/youtube/v3/videos",
                          params={"uploadType": "resumable", "part": "snippet,status"}, json=meta, timeout=60,
                          headers={**UA, "Authorization": f"Bearer {tok}", "X-Upload-Content-Type": "video/mp4",
                                   "X-Upload-Content-Length": str(size)})
        if r.status_code >= 400:
            raise SocialError(_err(r.json() if r.content else {}, r.status_code))
        loc = r.headers["Location"]
        with open(post["video"], "rb") as f:
            r = requests.put(loc, data=f, timeout=(30, 1800),
                             headers={**UA, "Content-Type": "video/mp4", "Content-Length": str(size)})
    except requests.RequestException as e:
        raise SocialError(f"Lỗi mạng khi tải lên YouTube: {net_error(e)}") from None
    if r.status_code >= 400:
        raise SocialError(_err(r.json() if r.content else {}, r.status_code))
    vid = r.json()["id"]
    thumb = os.path.join(os.path.dirname(post["video"]), "thumbnail.jpg")
    thumb_note = ""
    if os.path.exists(thumb):                   # ảnh thumbnail (video khung ngang); kênh cần xác minh số điện thoại
        try:
            with open(thumb, "rb") as f:
                tr = requests.post("https://www.googleapis.com/upload/youtube/v3/thumbnails/set",
                                   params={"videoId": vid}, data=f, timeout=(30, 300),
                                   headers={**UA, "Authorization": f"Bearer {tok}", "Content-Type": "image/jpeg"})
            thumb_note = " · có thumbnail" if tr.status_code < 400 else " · chưa gắn được thumbnail (kênh cần xác minh)"
        except requests.RequestException:
            thumb_note = " · chưa gắn được thumbnail"
    short = fits                                # video dọc ngắn luôn được YouTube xếp vào Shorts
    note = (_native_note(pub) if pub else YT_PRIVACY.get(post.get("privacy") or "public", "")) \
        + (" · Shorts" if short else " · Video thường")
    if want_short and not fits:
        note += " (video ngang hoặc dài hơn 3 phút nên không vào được Shorts)"
    note += thumb_note
    return {"remote_id": vid, "url": f"https://youtube.com/shorts/{vid}" if short else f"https://youtu.be/{vid}",
            "note": note, "publish_at": pub}


NATIVE_MIN = 15 * 60         # YouTube cần giờ công khai ở tương lai; còn ít hơn thì đăng Công khai luôn
NATIVE_NOTE = "Đã tải lên (Riêng tư) · YouTube tự công khai lúc "


def native_default() -> bool:
    return bool(settings.load().get("yt_native", True))


def upload_lead() -> int:
    """Tải video lên YouTube sớm nhất bao lâu trước giờ hẹn (Cài đặt yt_upload_lead_days, mặc định 7 ngày)."""
    try:
        return int(float(settings.load().get("yt_upload_lead_days", 7)) * 86400)
    except (TypeError, ValueError):
        return 7 * 86400


def _iso(ts: int) -> str:
    import datetime
    return datetime.datetime.fromtimestamp(int(ts), datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _native_note(ts: int) -> str:
    return NATIVE_NOTE + _vn(ts)


def _renote(note: str | None, ts: int) -> str:
    """Ghi chú bài đã tải lên với giờ công khai mới (giữ phần Shorts / thumbnail / playlist phía sau)."""
    note = note or ""
    m = re.match(re.escape(NATIVE_NOTE) + r"[0-9/: ]+", note) or re.match(r"(Đã hủy|Công khai)[^·]*", note)
    rest = note[m.end():].strip() if m else ""
    return _native_note(ts) + (" " + rest if rest.startswith("·") else "")


def yt_set_publish(acc: dict, vid: str, publish_at: int | None) -> None:
    """Đổi hẹn giờ của video đã tải lên: publish_at None = bỏ hẹn (ở lại Riêng tư); đã tới / sắp tới = Công khai ngay."""
    status = {"privacyStatus": "private", "selfDeclaredMadeForKids": False,
              **({"containsSyntheticMedia": True} if _synthetic() else {})}
    if publish_at is not None:
        if publish_at > time.time() + NATIVE_MIN:
            status["publishAt"] = _iso(publish_at)
        else:
            status["privacyStatus"] = "public"
    _req("PUT", "https://www.googleapis.com/youtube/v3/videos", params={"part": "status"},
         json={"id": vid, "status": status}, headers={**UA, "Authorization": f"Bearer {_token(acc)}"})


def yt_privacy(acc: dict, vid: str) -> str | None:
    """Chế độ hiện tại của video trên YouTube: public / unlisted / private; "missing" nếu không còn video."""
    r = _req("GET", "https://www.googleapis.com/youtube/v3/videos", params={"part": "status", "id": vid},
             headers={**UA, "Authorization": f"Bearer {_token(acc)}"})
    items = r.get("items") or []
    return items[0]["status"].get("privacyStatus") if items else "missing"


def sweep_uploaded() -> int:
    """Bài đã tải lên chờ YouTube công khai và đã tới giờ: kiểm tra trên YouTube rồi ghi "đã đăng" (thông báo chat bot
    đi đúng lúc video công khai). Video bị xóa / vẫn Riêng tư sau 3 giờ → lỗi để người dùng xem lại."""
    now = int(time.time())
    with db() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM social_posts WHERE status = 'uploaded' AND run_at <= ?",
                                           (now - 60,))]
    n = 0
    for p in rows:
        acc = account(p["account_id"])
        state = None
        try:
            state = yt_privacy(acc, p["remote_id"]) if acc else None
        except SocialError as e:
            logger.warning(f"#{p['id']} chưa kiểm tra được trên YouTube: {e}")
        note = (p.get("note") or "")
        note = re.sub(re.escape(NATIVE_NOTE) + r"[0-9/: ]+", "Công khai (YouTube hẹn giờ)", note)
        if state in ("public", "unlisted") or (state is None and now > p["run_at"] + 6 * 3600):
            if state is None:
                note += " · chưa kiểm tra được trên YouTube"
            with db() as c:
                c.execute("UPDATE social_posts SET status = 'done', posted_at = ?, note = ? WHERE id = ? "
                          "AND status = 'uploaded'", (now, note, p["id"]))
            n += 1
        elif state == "missing":
            mark_error(p["id"], "Video không còn trên YouTube (đã bị xóa trong YouTube Studio?).")
            n += 1
        elif state == "private" and now > p["run_at"] + 3 * 3600:
            mark_error(p["id"], "Quá giờ hẹn 3 tiếng mà YouTube chưa công khai video — mở YouTube Studio kiểm tra "
                                "(bấm Đăng lại để hẹn lại giờ, không tải lên lần hai).")
            n += 1
    return n


def _facebook(acc, post) -> dict:
    tok = _token(acc)
    page = acc["remote_id"]
    info = _probe(post["video"])
    size = os.path.getsize(post["video"])
    text = (post["title"] + "\n\n" + post["caption"]).strip() if post["caption"] else post["title"]
    fits = info["h"] > info["w"] and 3 <= info["duration"] <= 90     # yêu cầu của Reels API: dọc, 3–90 giây
    want_reel = (post.get("fmt") or "reels") == "reels"
    reel = want_reel and fits
    fallback = " (video không đủ điều kiện Reels: cần video dọc dài 3–90 giây)" if want_reel and not fits else ""
    if reel:                                    # Reels: start → tải file lên rupload → finish (đăng)
        start = _req("POST", f"https://graph.facebook.com/{GRAPH}/{page}/video_reels",
                     data={"upload_phase": "start", "access_token": tok})
        vid = start["video_id"]
        with open(post["video"], "rb") as f:
            up = _req("POST", start.get("upload_url") or f"https://rupload.facebook.com/video-upload/{GRAPH}/{vid}",
                      data=f, timeout=(30, 1800),
                      headers={"Authorization": f"OAuth {tok}", "offset": "0", "file_size": str(size)})
        if not up.get("success", True):
            raise SocialError(f"Facebook không nhận file: {up}")
        _req("POST", f"https://graph.facebook.com/{GRAPH}/{page}/video_reels", data={
            "upload_phase": "finish", "video_id": vid, "video_state": "PUBLISHED", "description": text[:2200],
            "access_token": tok})
        return {"remote_id": vid, "url": f"https://www.facebook.com/reel/{vid}", "note": "Reels"}
    with open(post["video"], "rb") as f:
        res = _req("POST", f"https://graph-video.facebook.com/{GRAPH}/{page}/videos", timeout=(30, 1800),
                   data={"title": post["title"][:255], "description": text[:5000], "published": "true",
                         "access_token": tok}, files={"source": ("video.mp4", f, "video/mp4")})
    vid = res["id"]
    return {"remote_id": vid, "url": f"https://www.facebook.com/{page}/videos/{vid}", "note": "Video thường" + fallback}


def _tiktok(acc, post) -> dict:
    tok = _token(acc)
    mode = app("tiktok").get("mode") or "inbox"
    size = os.path.getsize(post["video"])
    if size <= 64 * 1024 * 1024:
        chunk, count = size, 1
    else:                                       # nhiều phần ≥ 10 MB, phần cuối gộp phần dư
        chunk = 10 * 1024 * 1024
        count = size // chunk
    src = {"source": "FILE_UPLOAD", "video_size": size, "chunk_size": chunk, "total_chunk_count": count}
    h = {"Authorization": f"Bearer {tok}", "Content-Type": "application/json; charset=UTF-8"}
    if mode == "direct":
        ci = _req("POST", "https://open.tiktokapis.com/v2/post/publish/creator_info/query/", headers=h, json={})
        opts = (ci.get("data") or {}).get("privacy_level_options") or ["SELF_ONLY"]
        privacy = post.get("privacy") if post.get("privacy") in opts else ("SELF_ONLY" if "SELF_ONLY" in opts else opts[0])
        caption = " ".join(x for x in (post["title"], " ".join("#" + t for t in hashtags(post["caption"]))) if x).strip()
        init = _req("POST", "https://open.tiktokapis.com/v2/post/publish/video/init/", headers=h, json={
            "post_info": {"title": caption[:2200], "privacy_level": privacy, "disable_duet": False,
                          "disable_comment": False, "disable_stitch": False, "video_cover_timestamp_ms": 1000,
                          # nhãn "Creator labeled as AI-generated" (chỉ có ở đăng thẳng; hộp nháp: bật trong app)
                          **({"is_aigc": True} if _synthetic() else {})},
            "source_info": src})
    else:
        privacy = None
        init = _req("POST", "https://open.tiktokapis.com/v2/post/publish/inbox/video/init/", headers=h,
                    json={"source_info": src})
    data = init.get("data") or {}
    pid, url = data.get("publish_id"), data.get("upload_url")
    if not (pid and url):
        raise SocialError(f"TikTok không trả địa chỉ tải lên: {init}")
    with open(post["video"], "rb") as f:
        for k in range(count):
            start = k * chunk
            end = size - 1 if k == count - 1 else start + chunk - 1
            f.seek(start)
            body = f.read(end - start + 1)
            try:
                r = requests.put(url, data=body, timeout=(30, 900), headers={
                    "Content-Type": "video/mp4", "Content-Length": str(len(body)),
                    "Content-Range": f"bytes {start}-{end}/{size}"})
            except requests.RequestException as e:
                raise SocialError(f"Lỗi mạng khi tải lên TikTok: {net_error(e)}") from None
            if r.status_code not in (200, 201, 206):
                raise SocialError(f"TikTok không nhận phần {k + 1}/{count}: HTTP {r.status_code} {r.text[:200]}")
    status, post_ids = "", []
    for _ in range(40):                         # chờ TikTok xử lý (tối đa ~3 phút)
        time.sleep(5)
        st = _req("POST", "https://open.tiktokapis.com/v2/post/publish/status/fetch/", headers=h,
                  json={"publish_id": pid}).get("data") or {}
        status = st.get("status", "")
        post_ids = st.get("publicaly_available_post_id") or []
        if status == "FAILED":
            raise SocialError(f"TikTok xử lý video lỗi: {st.get('fail_reason', '')}")
        if status in ("SEND_TO_USER_INBOX", "PUBLISH_COMPLETE"):
            break
    if mode == "inbox":
        return {"remote_id": pid, "url": "", "note": "Đã gửi vào hộp nháp TikTok — mở app TikTok để đăng"
                + ("" if status == "SEND_TO_USER_INBOX" else f" (trạng thái {status or 'đang xử lý'})")}
    url = f"https://www.tiktok.com/@/video/{post_ids[0]}" if post_ids else ""
    return {"remote_id": str(post_ids[0]) if post_ids else pid, "url": url,
            "note": TT_PRIVACY.get(privacy, privacy) + ("" if status == "PUBLISH_COMPLETE" else f" · {status}")}


UPLOADERS = {"youtube": _youtube, "facebook": _facebook, "tiktok": _tiktok}


def publish(post: dict) -> dict:
    acc = account(post["account_id"])
    if not acc:
        raise SocialError("Tài khoản đã bị gỡ khỏi phần mềm.")
    if not os.path.exists(post["video"]):
        raise SocialError("File video không còn trên server.")
    post = dict(post, caption=post.get("caption") or "")
    return UPLOADERS[acc["platform"]](acc, post)


# ---------------------------------------------------------------- lịch đăng (bảng social_posts)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS social_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    video TEXT NOT NULL,              -- đường dẫn file video (data/videos/<mã>/…)
    video_name TEXT,
    account_id TEXT NOT NULL,
    platform TEXT NOT NULL,
    account_name TEXT,
    title TEXT, caption TEXT, privacy TEXT,
    auto_text INTEGER,                -- (không dùng, giữ để tương thích)
    brand_id INTEGER,
    fmt TEXT,                         -- YouTube: shorts | video; Facebook: reels | video
    run_at INTEGER NOT NULL,          -- giờ đăng (epoch)
    status TEXT NOT NULL DEFAULT 'scheduled',   -- scheduled | posting | uploaded | done | error | canceled
    remote_id TEXT, url TEXT, note TEXT, error TEXT,
    created_at INTEGER, started_at INTEGER, posted_at INTEGER, added_by TEXT
)"""


def db():
    c = _dbmod.connect()
    c.execute(_SCHEMA)
    cols = {r["name"] for r in c.execute("PRAGMA table_info(social_posts)")}
    for col, typ in (("fmt", "TEXT"), ("auto_text", "INTEGER"), ("brand_id", "INTEGER"), ("qc_override", "INTEGER"),
                     ("yt_native", "INTEGER"), ("next_try", "INTEGER")):
        if col not in cols:
            c.execute(f"ALTER TABLE social_posts ADD COLUMN {col} {typ}")
    return c


def trigger() -> None:
    with open(TRIGGER, "w", encoding="utf-8") as f:
        f.write(str(int(time.time())))


def schedule(items: list[dict], added_by: str | None = None) -> int:
    """items: [{video, video_name, account_id, title, caption, privacy, run_at}]"""
    now = int(time.time())
    rows = []
    for it in items:
        acc = account(it["account_id"])
        if not acc:
            raise SocialError("Tài khoản không còn.")
        native = it.get("yt_native")
        if native is None:
            native = native_default()
        native = 1 if native and acc["platform"] == "youtube" and (it.get("privacy") or "public") == "public" else 0
        rows.append((it["video"], it.get("video_name"), acc["id"], acc["platform"], acc["name"], it["title"][:200],
                     it.get("caption", "")[:5000], it.get("privacy"), it.get("fmt"), int(it.get("run_at") or now), now,
                     added_by, 1 if it.get("auto_text") else 0, it.get("brand_id"), native))
    with db() as c:
        c.executemany("INSERT INTO social_posts (video, video_name, account_id, platform, account_name, title, caption, "
                      "privacy, fmt, run_at, created_at, added_by, auto_text, brand_id, yt_native) "
                      "VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
    trigger()
    return len(rows)


def listing(status: tuple[str, ...] | None = None, limit: int = 200) -> list[dict]:
    with db() as c:
        if status:
            q = f"SELECT * FROM social_posts WHERE status IN ({','.join('?' * len(status))}) "
            args = list(status)
        else:
            q, args = "SELECT * FROM social_posts ", []
        order = "ORDER BY run_at" if status and set(status) <= {"scheduled", "posting", "uploaded"} else \
            "ORDER BY COALESCE(posted_at, started_at, run_at) DESC"
        return [dict(r) for r in c.execute(q + order + " LIMIT ?", args + [limit])]


def _get(post_id: int) -> dict | None:
    with db() as c:
        r = c.execute("SELECT * FROM social_posts WHERE id = ?", (post_id,)).fetchone()
    return dict(r) if r else None


def cancel(post_id: int) -> bool:
    p = _get(post_id)
    if p and p["status"] == "uploaded":         # đã tải lên YouTube: bỏ hẹn giờ, video ở lại chế độ Riêng tư
        acc = account(p["account_id"])
        if not acc:
            raise SocialError("Tài khoản không còn trong phần mềm — hủy hẹn giờ trực tiếp trên YouTube Studio.")
        yt_set_publish(acc, p["remote_id"], None)
        with db() as c:
            return c.execute("UPDATE social_posts SET status = 'canceled', note = ? WHERE id = ? AND status = 'uploaded'",
                             ("Đã hủy hẹn giờ — video vẫn ở chế độ Riêng tư trên YouTube", post_id)).rowcount > 0
    with db() as c:
        return c.execute("UPDATE social_posts SET status = 'canceled' WHERE id = ? AND status = 'scheduled'",
                         (post_id,)).rowcount > 0


def retry(post_id: int, run_at: int | None = None) -> bool:
    p = _get(post_id)
    if p and p["status"] in ("error", "canceled") and p["platform"] == "youtube" and p.get("remote_id") \
            and p.get("yt_native"):            # video đã nằm trên YouTube (Riêng tư): hẹn giờ lại, không tải lên lần hai
        acc = account(p["account_id"])
        if not acc:
            raise SocialError("Tài khoản không còn trong phần mềm.")
        t = int(run_at or time.time())
        yt_set_publish(acc, p["remote_id"], t)
        with db() as c:
            c.execute("UPDATE social_posts SET status = 'uploaded', error = NULL, run_at = ?, note = ? WHERE id = ?",
                      (t, _renote(p.get("note"), t), post_id))
        return True
    with db() as c:
        ok = c.execute("UPDATE social_posts SET status = 'scheduled', error = NULL, run_at = ? WHERE id = ? "
                       "AND status IN ('error', 'canceled')", (run_at or int(time.time()), post_id)).rowcount > 0
    if ok:
        trigger()
    return ok


def reschedule(post_id: int, run_at: int) -> bool:
    p = _get(post_id)
    if p and p["status"] == "uploaded":         # đã tải lên: đổi giờ công khai trên YouTube
        acc = account(p["account_id"])
        if not acc:
            raise SocialError("Tài khoản không còn trong phần mềm.")
        yt_set_publish(acc, p["remote_id"], int(run_at))
        with db() as c:
            return c.execute("UPDATE social_posts SET run_at = ?, note = ? WHERE id = ? AND status = 'uploaded'",
                             (int(run_at), _renote(p.get("note"), int(run_at)), post_id)).rowcount > 0
    with db() as c:
        return c.execute("UPDATE social_posts SET run_at = ? WHERE id = ? AND status = 'scheduled'",
                         (run_at, post_id)).rowcount > 0


def claim() -> dict | None:
    c = db()
    try:
        c.execute("BEGIN IMMEDIATE")
        c.execute("UPDATE social_posts SET status = 'error', error = 'Bị ngắt giữa chừng khi đang đăng — kiểm tra trên "
                  "nền tảng trước khi đăng lại' WHERE status = 'posting' AND started_at < ?", (int(time.time()) - 7200,))
        now = int(time.time())             # bài hẹn giờ trên YouTube: tải lên sớm, tối đa upload_lead() trước giờ hẹn
        row = c.execute("SELECT * FROM social_posts WHERE status = 'scheduled' AND (run_at <= ? OR (yt_native = 1 "
                        "AND platform = 'youtube' AND run_at <= ? AND COALESCE(next_try, 0) <= ?)) ORDER BY run_at, id LIMIT 1",
                        (now, now + upload_lead(), now)).fetchone()
        if row:
            c.execute("UPDATE social_posts SET status = 'posting', started_at = ? WHERE id = ?",
                      (int(time.time()), row["id"]))
        c.execute("COMMIT")
        return dict(row) if row else None
    except Exception:
        c.execute("ROLLBACK")
        raise
    finally:
        c.close()


def mark_done(post_id: int, res: dict) -> None:
    with db() as c:
        c.execute("UPDATE social_posts SET status = 'done', posted_at = ?, remote_id = ?, url = ?, note = ?, error = NULL "
                  "WHERE id = ?", (int(time.time()), res.get("remote_id"), res.get("url"), res.get("note"), post_id))


def mark_uploaded(post_id: int, res: dict) -> None:
    """Đã tải lên YouTube (Riêng tư + publishAt): YouTube tự công khai lúc run_at; sweep_uploaded() ghi "đã đăng"."""
    with db() as c:
        c.execute("UPDATE social_posts SET status = 'uploaded', remote_id = ?, url = ?, note = ?, error = NULL "
                  "WHERE id = ?", (res.get("remote_id"), res.get("url"), res.get("note"), post_id))


def mark_error(post_id: int, error: str) -> None:
    with db() as c:
        c.execute("UPDATE social_posts SET status = 'error', error = ?, posted_at = NULL WHERE id = ?",
                  (error[:500], post_id))


def run_due() -> int:
    """Đăng lần lượt các bài đến giờ (bộ chạy la-social-poster gọi)."""
    n = 0
    try:
        n += sweep_uploaded()
    except Exception as e:  # noqa: BLE001
        logger.warning(f"kiểm tra bài hẹn giờ trên YouTube lỗi: {e}")
    while True:
        post = claim()
        if not post:
            return n
        logger.info(f"đăng #{post['id']} “{post['title']}” → {PLATFORMS.get(post['platform'])} · {post['account_name']}")
        try:
            res = publish(post)
            # ghi "đã đăng" NGAY sau khi tải lên xong: bị dừng giữa chừng cũng không mất mã video → không đăng lại lần hai
            (mark_uploaded if res.get("publish_at") else mark_done)(post["id"], res)
            logger.info(f"#{post['id']} xong: {res.get('url') or res.get('note')}")
        except Exception as e:  # noqa: BLE001 - một bài lỗi không dừng các bài khác
            if _defer_upload_limit(post, str(e)):
                n += 1
                continue
            mark_error(post["id"], str(e) or type(e).__name__)
            logger.warning(f"#{post['id']} lỗi: {e}")
        n += 1


UPLOAD_LIMIT_WAIT = 2 * 3600     # kênh chạm giới hạn số video tải lên / ngày → bài tải sớm chờ bấy lâu rồi thử lại


def _defer_upload_limit(post: dict, err: str) -> bool:
    """YouTube "exceeded the number of videos they may upload" (giới hạn của KÊNH, khoảng 10 video / 24 giờ với kênh mới):
    bài tải sớm (còn xa giờ hẹn) không báo lỗi mà quay lại hàng chờ, cả kênh nghỉ UPLOAD_LIMIT_WAIT rồi thử lại. Tới giờ
    hẹn mà vẫn chưa lên thì claim() lấy theo giờ hẹn như bài thường (đăng Công khai luôn)."""
    now = int(time.time())
    if "exceeded the number of videos" not in err or not post.get("yt_native") or post["run_at"] <= now + NATIVE_MIN:
        return False
    nxt = now + UPLOAD_LIMIT_WAIT
    with db() as c:
        c.execute("UPDATE social_posts SET status = 'scheduled', started_at = NULL, next_try = ?, error = ? WHERE id = ?",
                  (nxt, f"Kênh đã chạm giới hạn số video YouTube cho tải lên mỗi ngày — thử lại lúc {_vn(nxt)}",
                   post["id"]))
        c.execute("UPDATE social_posts SET next_try = ? WHERE account_id = ? AND status = 'scheduled' AND yt_native = 1",
                  (nxt, post["account_id"]))
    logger.warning(f"#{post['id']} {post['account_name']}: chạm giới hạn tải lên / ngày của kênh — thử lại lúc {_vn(nxt)}")
    return True


def _vn(ts) -> str:
    import datetime
    from zoneinfo import ZoneInfo
    return datetime.datetime.fromtimestamp(ts, ZoneInfo("Asia/Ho_Chi_Minh")).strftime("%d/%m %H:%M") if ts else ""


def posted_line(posts: list[dict]) -> str:
    """Tóm tắt markdown "đã đăng ở đâu, lúc nào" của một video (trang Đăng video)."""
    parts = []
    for p in posts:
        name = f"{ICONS.get(p['platform'], '')} {PLATFORMS.get(p['platform'], '')} · {p['account_name']}"
        if p["status"] == "done":
            txt = f"{name} · {_vn(p['posted_at'])}"
            if p.get("url"):
                parts.append(f"[{txt}]({p['url']})")
            else:
                parts.append(txt + (" (hộp nháp)" if "nháp" in (p.get("note") or "") else ""))
        elif p["status"] == "uploaded":
            txt = f"{name} · đã tải lên, công khai {_vn(p['run_at'])}"
            parts.append(f"[{txt}]({p['url']})" if p.get("url") else txt)
        elif p["status"] in ("scheduled", "posting"):
            parts.append(f"{name} · {'đang đăng' if p['status'] == 'posting' else 'hẹn ' + _vn(p['run_at'])}")
        elif p["status"] == "error":
            parts.append(f"{name} · lỗi")
    return " · ".join(parts)
