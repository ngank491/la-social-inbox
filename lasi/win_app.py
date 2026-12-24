"""Chạy LA Social Inbox trên máy tính (bản cài đặt Windows), thay cho các unit systemd:

- giao diện web (Streamlit) ở http://127.0.0.1:8504, tự mở trình duyệt;
- đọc + trả lời Facebook mỗi 2 phút (và ngay khi webhook báo có tin mới);
- đăng bài đến giờ mỗi phút (và ngay khi có lịch mới);
- thông báo Telegram / Zalo cho bạn mỗi phút khi có khách cần người thật, và tổng hợp hằng ngày;
- bộ kết nối Zalo cá nhân 127.0.0.1:8796 (Node.js, thư mục zalo/);
- webhook Messenger 127.0.0.1:8100 (chỉ dùng được khi bạn tự mở địa chỉ HTTPS trỏ về đây).

Tắt cửa sổ là tắt phần mềm (tự trả lời dừng theo).   python -m lasi.win_app [--no-browser]
Chạy được cả trên Linux để thử.
"""
import os
import socket
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

HOST, PORT = "127.0.0.1", int(os.environ.get("LASI_PORT") or 8504)
URL = f"http://{HOST}:{PORT}"
APP_DIR = Path(__file__).resolve().parent.parent          # chứa lasi/ và webui/
PY = sys.executable


def _env() -> dict:
    from lasi import paths
    env = dict(os.environ, LASI_HOME=str(paths.ROOT), PYTHONUTF8="1", PYTHONIOENCODING="utf-8",
               PYTHONDONTWRITEBYTECODE="1", LASI_LAUNCHER="1", LASI_PYTHON=PY)
    # ffprobe.exe đi kèm bản cài: <thư mục cài>\bin
    for d in (Path(PY).parent / "bin", Path(PY).parent.parent / "bin"):
        if (d / "ffprobe.exe").exists() or (d / "ffprobe").exists():
            env["PATH"] = str(d) + os.pathsep + env.get("PATH", "")
            break
    return env


def _alive() -> bool:
    try:
        with urllib.request.urlopen(URL + "/_stcore/health", timeout=2) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def _port_busy(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex((HOST, port)) == 0


def _say(msg: str) -> None:
    print(time.strftime("%H:%M:%S"), msg, flush=True)


class Daemon:
    """Tiến trình chạy liên tục (giao diện, webhook); tự chạy lại nếu chết."""

    def __init__(self, name: str, args: list[str], env: dict, give_up: int = 0):
        self.name, self.args, self.env, self.give_up = name, args, env, give_up
        self.proc: subprocess.Popen | None = None
        self.next_start = 0.0
        self.fails = 0

    def tick(self) -> None:
        if self.proc and self.proc.poll() is None:
            return
        if self.give_up and self.fails >= self.give_up:
            return
        if self.proc:
            self.fails += 1
            if self.give_up and self.fails >= self.give_up:
                _say(f"{self.name} không chạy được (mã {self.proc.returncode}), bỏ qua — phần còn lại vẫn chạy bình thường.")
                self.proc = None
                return
            _say(f"{self.name} đã dừng (mã {self.proc.returncode}), chạy lại…")
            self.next_start = time.time() + min(60, 5 * self.fails)
            self.proc = None
        if time.time() >= self.next_start:
            self.proc = subprocess.Popen(self.args, cwd=str(APP_DIR), env=self.env)

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()


class Job:
    """Việc ngắn chạy định kỳ (như .timer) hoặc khi file trigger đổi (như .path); không chạy chồng."""

    def __init__(self, name: str, module: str, every: int, trigger: Path, env: dict, timeout: int):
        self.name, self.module, self.every, self.trigger, self.env, self.timeout = name, module, every, trigger, env, timeout
        self.proc: subprocess.Popen | None = None
        self.started = 0.0
        self.last = 0.0
        self.seen = self._mtime()

    def _mtime(self) -> float:
        try:
            return self.trigger.stat().st_mtime
        except OSError:
            return 0.0

    def tick(self, start: bool = True) -> None:
        now = time.time()
        if self.proc:
            if self.proc.poll() is None:
                if now - self.started > self.timeout:
                    _say(f"{self.name}: quá {self.timeout // 60} phút, dừng lượt này")
                    self.proc.kill()
                return
            self.proc = None
        if not start:
            return
        m = self._mtime()
        if m != self.seen or now - self.last >= self.every:
            self.seen = m
            self.last = self.started = now
            self.proc = subprocess.Popen([PY, "-m", self.module], cwd=str(APP_DIR), env=self.env)

    def stop(self) -> None:
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()


def _start_installer(file: Path, parts: list) -> bool:
    """Tắt hẳn các tiến trình con (chúng giữ file trong thư mục cài) rồi mở trình cài đặt."""
    for x in parts:
        x.stop()
    for x in parts:
        if x.proc:
            try:
                x.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                x.proc.kill()
                x.proc.wait(timeout=10)
    try:
        subprocess.Popen([str(file)], cwd=str(file.parent))     # cwd ngoài thư mục cài để trình cài đặt thay được file
    except OSError as e:
        _say(f"Không mở được trình cài đặt ({e.strerror or e}). Phần mềm chạy tiếp bản hiện tại.")
        return False
    _say("Đã mở trình cài đặt. Làm theo các bước để cập nhật.")
    return True


def main() -> int:
    for s in (sys.stdout, sys.stderr):  # cửa sổ lệnh Windows không phải lúc nào cũng UTF-8
        try:
            s.reconfigure(encoding="utf-8", errors="replace")
        except Exception:  # noqa: BLE001
            pass
    if os.name == "nt":
        os.system("title LA Social Inbox - đóng cửa sổ này để tắt phần mềm")
    no_browser = "--no-browser" in sys.argv
    if _port_busy(PORT):
        if _alive():
            _say(f"LA Social Inbox đang chạy rồi: {URL}")
            if not no_browser:
                webbrowser.open(URL)
            time.sleep(3)
            return 0
        _say(f"Cổng {PORT} đang bị phần mềm khác dùng — tắt phần mềm đó rồi mở lại.")
        input("Nhấn Enter để đóng…")
        return 1

    env = _env()
    from lasi import paths, update, zalo
    from lasi.version import VERSION
    for d in (paths.DATA, paths.STATE, paths.AUTH, paths.VIDEOS):
        d.mkdir(parents=True, exist_ok=True)
    update.cleanup()
    _say(f"Phiên bản {VERSION} · Dữ liệu: {paths.ROOT}")

    ui = Daemon("Giao diện", [PY, "-m", "streamlit", "run", str(APP_DIR / "webui" / "app.py"),
                               f"--server.address={HOST}", f"--server.port={PORT}", "--server.headless=true",
                               "--browser.gatherUsageStats=false", "--client.toolbarMode=minimal",
                               "--server.maxUploadSize=1024", "--global.developmentMode=false"], env)
    daemons = [ui, Daemon("Webhook", [PY, "-m", "lasi.fb_webhook"], env, give_up=3)]
    zalo_cmd = zalo.command(PY)
    if zalo_cmd:
        daemons.append(Daemon("Zalo", zalo_cmd, env, give_up=5))
    else:
        _say("Chưa có Node.js hoặc thư viện Zalo: bỏ qua phần Zalo, phần còn lại vẫn chạy bình thường.")
    jobs = [Job("Trả lời Facebook", "lasi.fb_inbox", 120, paths.FBINBOX_TRIGGER, env, 15 * 60),
            Job("Đăng bài", "lasi.social_worker", 60, paths.SOCIAL_TRIGGER, env, 60 * 60),
            Job("Thông báo", "lasi.notify", 60, paths.NOTIFY_TRIGGER, env, 15 * 60)]
    opened = no_browser
    installer = None
    try:
        while True:
            if not installer:
                installer = update.take_request()
                if installer:
                    _say("Chuẩn bị cập nhật: chờ việc đang làm xong…")
            if installer:                         # không nhận việc mới; việc quá giờ vẫn bị dừng như thường
                for j in jobs:
                    j.tick(start=False)
                if not any(j.proc for j in jobs):
                    if _start_installer(installer, daemons + jobs):
                        return 0
                    installer = None
                time.sleep(1)
                continue
            for d in daemons:
                d.tick()
            if not opened and _alive():
                opened = True
                _say(f"Đã mở {URL} — giữ cửa sổ này chạy để AI tự trả lời và đăng bài đúng giờ.")
                webbrowser.open(URL)
            for j in jobs:
                j.tick()
            time.sleep(2)
    except KeyboardInterrupt:
        pass
    finally:
        for x in daemons + jobs:
            x.stop()
    return 0


if __name__ == "__main__":
    sys.exit(main())
