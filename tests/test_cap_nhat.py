"""Kiểm thử cập nhật phần mềm. Không gọi GitHub thật, không chạy trình cài đặt thật."""
import hashlib
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

_HOME = tempfile.TemporaryDirectory()
os.environ["LASI_HOME"] = _HOME.name      # luôn ép thư mục tạm: kiểm thử xóa / ghi đè data/state

import requests  # noqa: E402

from lasi import update, win_app  # noqa: E402

EXE = b"MZ" + b"x" * 3_000_000
BASE = f"https://github.com/{update.REPO}/releases/download"


def release(version="9.0.0", **asset):
    name = f"LA-Social-Inbox-Setup-{version}.exe"
    return {"tag_name": f"v{version}", "body": "Mới", "assets": [
        {"name": name, "size": len(EXE), "digest": "sha256:" + hashlib.sha256(EXE).hexdigest(),
         "browser_download_url": f"{BASE}/v{version}/{name}", **asset}]}


def response(body, status=200):
    r = requests.Response()
    r.status_code = status
    r.raw = io.BytesIO(body if isinstance(body, bytes) else json.dumps(body).encode())
    return r


class Update(unittest.TestCase):
    def setUp(self):
        update.STATE.unlink(missing_ok=True)
        update.REQUEST.unlink(missing_ok=True)
        for f in update.DIR.glob("*"):
            f.unlink()

    def check(self, body, status=200):
        with mock.patch.object(requests, "get", return_value=response(body, status)):
            return update.check()

    def test_so_sanh_phien_ban(self):
        with mock.patch.object(update, "VERSION", "1.9.0"):
            self.assertEqual(self.check(release("1.10.0"))["version"], "1.10.0")
            self.assertIsNone(self.check(release("1.9.0")))
            self.assertIsNone(self.check(release("1.8.9")))
        for bad in ("v1.2", "1.2.3-beta", "", None, "abc"):
            self.assertIsNone(update.parse(bad))

    def test_loi_mang_giu_ket_qua_cu(self):
        self.check(release())
        with mock.patch.object(requests, "get", side_effect=requests.ConnectionError("x")), \
                self.assertRaises(update.UpdateError):
            update.check()
        self.assertEqual(update.available()["version"], "9.0.0")
        self.assertIn("GitHub", update.status()["error"])
        with self.assertRaises(update.UpdateError):
            self.check({}, 403)
        self.assertIsNone(self.check({}, 404))

    def test_khong_hoi_lai_khi_chua_toi_han(self):
        self.check(release())
        with mock.patch.object(update.threading, "Thread") as t:
            update.check_in_background()
            t.assert_not_called()

    def test_tu_choi_file_cai_khong_hop_le(self):
        for bad in ({"digest": None}, {"digest": "sha256:abc"}, {"name": "khac.exe"}, {"size": 0},
                    {"browser_download_url": "https://evil.example/LA-Social-Inbox-Setup-9.0.0.exe"}):
            self.assertIsNone(self.check(release(**bad))["asset"], bad)

    def test_tai_dung_va_yeu_cau_cai(self):
        rel = self.check(release())
        with mock.patch.object(requests, "get", return_value=response(EXE)) as get:
            file = update.download(rel)
            update.download(rel)                       # đã có file đúng: không tải lại
            self.assertEqual(get.call_count, 1)
        self.assertEqual(file.read_bytes(), EXE)
        update.request_install(rel)
        self.assertEqual(update.take_request(), file)
        self.assertIsNone(update.take_request())       # mỗi yêu cầu chỉ dùng một lần
        update.request_install(rel)
        file.write_bytes(EXE[:-1] + b"y")              # bị sửa sau khi tải
        self.assertIsNone(update.take_request())

    def test_file_sai_bi_xoa(self):
        rel = self.check(release())
        for body in (EXE[:-1] + b"y", EXE[:100], EXE + b"z"):
            with mock.patch.object(requests, "get", return_value=response(body)), self.assertRaises(update.UpdateError):
                update.download(rel)
        self.assertEqual(list(update.DIR.glob("*")), [])

    def test_don_file_cu(self):
        self.check(release())
        update.DIR.mkdir(exist_ok=True)
        for v in ("8.0.0", "9.0.0"):
            (update.DIR / f"LA-Social-Inbox-Setup-{v}.exe").write_bytes(b"x")
        update.cleanup()
        self.assertEqual([f.name for f in update.DIR.glob("*")], ["LA-Social-Inbox-Setup-9.0.0.exe"])

    def test_khong_mo_file_cai_khi_chay_tu_ma_nguon(self):
        with mock.patch.dict(os.environ, LASI_LAUNCHER="1"):
            self.assertFalse(update.can_install())


class Launcher(unittest.TestCase):
    def test_tat_tien_trinh_con_truoc_khi_mo_trinh_cai_dat(self):
        d = win_app.Daemon("thử", [sys.executable, "-c", "import time; time.sleep(60)"], dict(os.environ))
        d.tick()
        real, seen = subprocess.Popen, {}

        def fake(args, **kw):
            seen.update(args=args, cwd=kw["cwd"], child_dead=d.proc.poll() is not None)
        with mock.patch.object(win_app.subprocess, "Popen", fake), mock.patch.object(win_app, "_say"):
            self.assertTrue(win_app._start_installer(pathlib.Path(_HOME.name) / "a.exe", [d]))
        self.assertIs(subprocess.Popen, real)
        self.assertTrue(seen["child_dead"])
        self.assertEqual(seen["cwd"], _HOME.name)

    def test_viec_dang_lam_khong_bi_cat_va_khong_nhan_viec_moi(self):
        j = win_app.Job("thử", "x", 0, pathlib.Path("khong-co"), {}, 60)
        j.proc = mock.Mock(poll=mock.Mock(return_value=None))
        j.started = time.time()
        j.tick(start=False)
        j.proc.kill.assert_not_called()
        j.proc.poll.return_value = 0
        with mock.patch.object(win_app.subprocess, "Popen") as p:
            j.tick(start=False)
            p.assert_not_called()
        self.assertIsNone(j.proc)


if __name__ == "__main__":
    unittest.main()
