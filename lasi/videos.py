"""Video tải lên ở trang Đăng video: data/videos/<mã>/<tên file gốc> + info.json (tên, lúc tải, kích thước, khung)."""
import json
import os
import re
import secrets
import shutil
import time

from lasi import paths

EXTS = ("mp4", "mov", "m4v", "webm", "mkv")


def _safe(name: str) -> str:
    base, ext = os.path.splitext(os.path.basename(name or "video.mp4"))
    base = re.sub(r"[^\w.\- ]+", "_", base, flags=re.UNICODE).strip(" ._") or "video"
    return base[:80] + (ext.lower() or ".mp4")


def save(stream, filename: str, title: str = "") -> dict:
    """stream: đối tượng file (UploadedFile của Streamlit). Chép theo từng khúc, không đọc cả file vào RAM."""
    vid = time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(3)
    folder = paths.VIDEOS / vid
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / _safe(filename)
    with open(dest, "wb") as f:
        shutil.copyfileobj(stream, f, 4 * 1024 * 1024)
    info = {"id": vid, "file": dest.name, "name": (title or os.path.splitext(filename)[0]).strip()[:150],
            "uploaded_at": int(time.time()), "size": dest.stat().st_size}
    try:
        from lasi import social
        info.update(social._probe(str(dest)))
    except Exception:  # noqa: BLE001 - ffprobe lỗi: vẫn lưu, lúc đăng sẽ báo
        pass
    (folder / "info.json").write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    return dict(info, path=str(dest))


def all_videos() -> list[dict]:
    out = []
    if not paths.VIDEOS.exists():
        return out
    for d in paths.VIDEOS.iterdir():
        try:
            info = json.loads((d / "info.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        p = d / info.get("file", "")
        if p.exists():
            out.append(dict(info, path=str(p)))
    return sorted(out, key=lambda x: x.get("uploaded_at", 0), reverse=True)


def rename(vid: str, name: str) -> None:
    f = paths.VIDEOS / vid / "info.json"
    info = json.loads(f.read_text(encoding="utf-8"))
    info["name"] = name.strip()[:150] or info["name"]
    f.write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")


def remove(vid: str) -> None:
    """Xóa video khỏi server. Bài đã hẹn mà chưa đăng của video này phải hủy trước (trang gọi kiểm tra)."""
    if not re.fullmatch(r"[\w-]+", vid or ""):
        raise ValueError("mã video không hợp lệ")
    shutil.rmtree(paths.VIDEOS / vid, ignore_errors=True)
