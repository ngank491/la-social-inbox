"""Đường dẫn của LA Social Inbox. LASI_HOME đổi được thư mục gốc (mặc định /opt/la-social-inbox; trên Windows
%LOCALAPPDATA%\\LA Social Inbox)."""
import os
from pathlib import Path

if os.name == "nt":
    _DEFAULT = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "LA Social Inbox"
else:
    _DEFAULT = Path("/opt/la-social-inbox")
ROOT = Path(os.environ.get("LASI_HOME") or _DEFAULT).resolve()
DATA = ROOT / "data"
STATE = DATA / "state"
AUTH = DATA / "auth"                 # phiên đăng nhập ChatGPT (codex_oauth) — KHÔNG chép từ / sang phần mềm khác
VIDEOS = DATA / "videos"             # video tải lên ở trang Đăng video: data/videos/<mã>/video.<đuôi>
DB = DATA / "inbox.db"               # lịch đăng (social_posts) + sổ chi phí AI (ai_usage)
CONFIG = ROOT / "config.toml"        # khóa API, cài đặt — không đưa vào git
SOCIAL_TRIGGER = DATA / "social_trigger"          # la-social-poster.path: đăng ngay khi có lịch mới
FBINBOX_TRIGGER = STATE / "fbinbox_trigger"       # la-social-fbinbox.path: webhook báo có tin mới
NOTIFY_TRIGGER = STATE / "notify_trigger"         # bản Windows: file đổi thì chạy lasi.notify ngay
