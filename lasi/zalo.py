"""Trang Zalo nói chuyện với bộ kết nối Zalo (zalo/, chạy bằng Node.js) qua API nội bộ 127.0.0.1:8796."""
import os
import shutil
from pathlib import Path

import requests

APP_DIR = Path(__file__).resolve().parent.parent
PORT = int(os.environ.get("LASI_ZALO_PORT") or 8796)
MODES = {"off": "Tắt", "draft": "Duyệt nháp", "auto": "Tự động gửi"}


class ZaloError(RuntimeError):
    pass


class NotRunning(ZaloError):
    pass


def command(python: str) -> list[str] | None:
    """Lệnh chạy bộ kết nối; None nếu máy chưa có Node.js hoặc chưa cài thư viện (npm ci)."""
    bundled = Path(python).parent.parent / "bin" / "node.exe"
    node = str(bundled) if bundled.exists() else shutil.which("node")
    if not node or not (APP_DIR / "zalo" / "node_modules" / "zca-js").is_dir():
        return None
    return [node, "--disable-warning=ExperimentalWarning", str(APP_DIR / "zalo" / "src" / "index.js")]


def _call(method: str, path: str, timeout: int, body: dict | None = None) -> dict:
    session = requests.Session()
    session.trust_env = False                    # không đưa nội dung chat qua proxy của hệ thống
    try:
        r = session.request(method, f"http://127.0.0.1:{PORT}/api/{path}", json=body, timeout=timeout,
                            headers={"x-lasi-zalo": "1"}, allow_redirects=False)
        data = r.json()
    except requests.Timeout:
        raise ZaloError("Bộ kết nối Zalo trả lời quá lâu, thử lại sau.") from None
    except (requests.RequestException, ValueError):
        raise NotRunning("Bộ kết nối Zalo chưa chạy.") from None
    finally:
        session.close()
    if r.status_code != 200:
        raise ZaloError(data.get("error") or f"HTTP {r.status_code}")
    return data


def state() -> dict:
    return _call("GET", "state", 5)


def do(action: str, **body):
    return _call("POST", action, 330 if action == "try" else 60, body)["result"]
