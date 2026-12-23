"""Cập nhật phần mềm từ GitHub Releases.

- check(): hỏi GitHub bản phát hành mới nhất (bỏ qua bản nháp / thử nghiệm), nhớ trong data/state/update.json.
- Bản cài Windows: download() tải file cài, chỉ nhận đúng tên + đúng kho + đúng mã SHA-256 GitHub công bố; request_install()
  nhắn trình khởi chạy (lasi.win_app) chờ việc đang làm xong, tắt phần mềm rồi mở trình cài đặt.
- Máy chủ Linux: chỉ báo có bản mới, người quản trị tự chạy lệnh cập nhật.
"""
import hashlib
import json
import os
import re
import threading
import time
import uuid
from pathlib import Path

import requests

from lasi import paths
from lasi.version import VERSION

REPO = "ngank491/la-social-inbox"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
STATE = paths.STATE / "update.json"
REQUEST = paths.STATE / "update_request"       # giao diện ghi phiên bản muốn cài; lasi.win_app đọc
DIR = paths.DATA / "updates"
CHECK_EVERY = 6 * 3600
RETRY_AFTER = 1800                             # kiểm tra lỗi (mất mạng…) → chờ rồi mới hỏi lại
MAX_SIZE = 1024 ** 3
_checking = threading.Lock()


class UpdateError(RuntimeError):
    pass


def parse(version: str) -> tuple[int, int, int] | None:
    m = re.fullmatch(r"v?(\d{1,6})\.(\d{1,6})\.(\d{1,6})", str(version or "").strip())
    return tuple(int(x) for x in m.groups()) if m else None


def _load() -> dict:
    try:
        data = json.loads(STATE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _save(data: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(f"{STATE.name}.{uuid.uuid4().hex}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, STATE)


def _asset(rel: dict, version: str) -> dict | None:
    """File cài Windows của bản phát hành; thiếu mã SHA-256 hoặc sai chỗ thì coi như không có."""
    name = f"LA-Social-Inbox-Setup-{version}.exe"
    for a in rel.get("assets") or []:
        digest = re.fullmatch(r"sha256:([0-9a-f]{64})", a.get("digest") or "")
        url = a.get("browser_download_url") or ""
        size = a.get("size")
        if a.get("name") == name and digest and isinstance(size, int) and 0 < size <= MAX_SIZE \
                and url == f"https://github.com/{REPO}/releases/download/{rel['tag_name']}/{name}":
            return {"name": name, "url": url, "size": size, "sha256": digest[1]}
    return None


def check() -> dict | None:
    """Hỏi GitHub ngay. Trả về bản mới hơn (hoặc None). Lỗi → UpdateError, giữ kết quả lần trước."""
    try:
        r = requests.get(API, timeout=15, headers={"User-Agent": f"LASocialInbox/{VERSION}",
                                                   "Accept": "application/vnd.github+json"})
        if r.status_code == 404:                  # chưa có bản phát hành nào
            release = None
        elif r.status_code in (403, 429):
            raise UpdateError("GitHub đang giới hạn số lần hỏi, thử lại sau ít phút")
        elif r.status_code != 200:
            raise UpdateError(f"GitHub báo lỗi HTTP {r.status_code}")
        else:
            rel = r.json()
            ver = parse(rel.get("tag_name"))
            if not ver:
                raise UpdateError("Bản phát hành mới nhất không đặt tên theo dạng v1.2.3")
            version = ".".join(map(str, ver))
            release = {"version": version, "notes": str(rel.get("body") or "")[:20000],
                       "page": f"https://github.com/{REPO}/releases/tag/{rel['tag_name']}", "asset": _asset(rel, version)}
    except (requests.RequestException, ValueError, UpdateError) as e:
        msg = str(e) if isinstance(e, UpdateError) else "Không kết nối được tới GitHub"
        _save(dict(_load(), next=int(time.time()) + RETRY_AFTER, error=msg))
        raise UpdateError(msg) from None
    now = int(time.time())
    _save({"checked": now, "next": now + CHECK_EVERY, "error": "", "release": release})
    return available()


def available() -> dict | None:
    """Bản mới hơn bản đang chạy, theo lần kiểm tra gần nhất (không gọi mạng)."""
    rel = _load().get("release") or {}
    ver = parse(rel.get("version"))
    return rel if ver and ver > parse(VERSION) else None


def status() -> dict:
    d = _load()
    return {"checked": d.get("checked"), "error": d.get("error") or ""}


def check_in_background() -> None:
    """Tới hạn thì hỏi GitHub ở luồng riêng, không làm chậm giao diện."""
    if time.time() < (_load().get("next") or 0) or not _checking.acquire(blocking=False):
        return

    def run():
        try:
            check()
        except (UpdateError, OSError):
            pass
        finally:
            _checking.release()
    threading.Thread(target=run, daemon=True).start()


# ---------------------------------------------------------------- cài đặt (bản Windows)

def can_install() -> bool:
    """Đang chạy bằng trình khởi chạy của bản cài Windows (không phải chạy từ mã nguồn)."""
    return os.name == "nt" and os.environ.get("LASI_LAUNCHER") == "1" \
        and (Path(__file__).resolve().parents[2] / "uninstall.exe").exists()


def _matches(file: Path, asset: dict) -> bool:
    try:
        if file.stat().st_size != asset["size"]:
            return False
        with open(file, "rb") as f:
            return hashlib.file_digest(f, "sha256").hexdigest() == asset["sha256"]
    except OSError:
        return False


def download(rel: dict, progress=lambda part: None) -> Path:
    asset = rel.get("asset")
    if not asset:
        raise UpdateError("Bản phát hành này không có file cài Windows hợp lệ")
    DIR.mkdir(parents=True, exist_ok=True)
    out = DIR / asset["name"]
    if _matches(out, asset):
        return out
    tmp = DIR / f"{asset['name']}.{uuid.uuid4().hex}.part"
    try:
        got, h = 0, hashlib.sha256()
        with requests.get(asset["url"], stream=True, timeout=(15, 60),
                          headers={"User-Agent": f"LASocialInbox/{VERSION}"}) as r, open(tmp, "wb") as f:
            if r.status_code != 200:
                raise UpdateError(f"Không tải được file cài: HTTP {r.status_code}")
            for chunk in r.iter_content(1 << 20):
                got += len(chunk)
                if got > asset["size"]:
                    break
                h.update(chunk)
                f.write(chunk)
                progress(got / asset["size"])
        if got != asset["size"] or h.hexdigest() != asset["sha256"]:
            raise UpdateError("File tải về không khớp mã kiểm tra của GitHub nên đã bị xóa. Hãy thử lại.")
        os.replace(tmp, out)
    except requests.RequestException:
        raise UpdateError("Mất kết nối khi tải bản cập nhật. Hãy thử lại.") from None
    except OSError as e:
        raise UpdateError(f"Không ghi được file cài: {e.strerror or type(e).__name__}") from None
    finally:
        tmp.unlink(missing_ok=True)
    return out


def request_install(rel: dict) -> None:
    REQUEST.parent.mkdir(parents=True, exist_ok=True)
    REQUEST.write_text(rel["version"], encoding="utf-8")


def take_request() -> Path | None:
    """Trình khởi chạy gọi: file cài đã được yêu cầu, kiểm tra lại lần nữa ngay trước khi chạy."""
    try:
        wanted = REQUEST.read_text(encoding="utf-8").strip()
        REQUEST.unlink()
    except (OSError, ValueError):
        return None
    rel = available()
    if not rel or rel["version"] != wanted or not rel.get("asset"):
        return None
    file = DIR / rel["asset"]["name"]
    return file if _matches(file, rel["asset"]) else None


def cleanup() -> None:
    """Lúc khởi động: bỏ yêu cầu cũ và file cài không còn cần."""
    keep = ((available() or {}).get("asset") or {}).get("name")
    for f in [REQUEST, *DIR.glob("LA-Social-Inbox-Setup-*")]:
        if f.name != keep:
            try:
                f.unlink(missing_ok=True)
            except OSError:                       # trình cài đặt vừa mở lại phần mềm, file còn đang dùng: lần sau xóa
                pass
