"""Kiểm thử: gửi lỗi thì thử lại, không lộ token, key Claude dùng được. Không gọi Facebook hay AI thật."""
import datetime
import http.server
import json
import os
import pathlib
import re
import tempfile
import threading
import unittest
from unittest import mock

_HOME = tempfile.TemporaryDirectory()
os.environ["LASI_HOME"] = _HOME.name
os.environ["PYTHONUTF8"] = "1"

import requests  # noqa: E402

from lasi import fb_inbox, paid_llm, social  # noqa: E402

TOKEN = "EAABsbCS1iHgBAKZCx0123456789abcdef"
PAGE, ACC = "100", "fb-100"
REPLY = {"reply": "Bên em mở cửa 8h ạ.", "skip": False, "handover": False, "reason": "", "ai": "thử"}
T0 = 1_800_000_000


def iso(t):
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S+0000")


class Retry(unittest.TestCase):
    def setUp(self):
        for f in (fb_inbox.STATE, social.STATE):
            self.assertTrue(f.is_relative_to(pathlib.Path(tempfile.gettempdir()).resolve()), f"không phải thư mục tạm: {f}")
            f.unlink(missing_ok=True)
        self.now = T0
        self.msgs = [self.msg("k1", "9", "Mấy giờ mở cửa?", T0 - 60)]      # mới → cũ
        self.comments = []
        self.sent = []
        self.fail = None          # ngoại lệ khi gửi
        self.deliver_anyway = False
        social._upsert({"id": ACC, "platform": "facebook", "remote_id": PAGE, "name": "Page", "access_token": TOKEN,
                        "status": "ok"})
        for p in (mock.patch.object(fb_inbox.time, "time", lambda: self.now),
                  mock.patch.object(fb_inbox, "_g", self.get), mock.patch.object(fb_inbox, "_p", self.post),
                  mock.patch.object(fb_inbox, "draft", side_effect=lambda *a: dict(REPLY))):
            self.last = p.start()
            self.addCleanup(p.stop)
        self.draft = self.last
        fb_inbox.save_config(ACC, enabled=True)
        fb_inbox.save_config(ACC, since=T0 - 3600)

    @staticmethod
    def msg(mid, who, text, t):
        return {"id": mid, "from": {"id": who, "name": "Khách"}, "message": text, "created_time": iso(t)}

    def get(self, tok, path, **q):
        if path.endswith("conversations"):
            return {"data": [{"id": "c1", "updated_time": self.msgs[0]["created_time"], "messages": {"data": self.msgs}}]}
        if path.endswith("feed") and self.comments:
            return {"data": [{"id": "p1", "message": "Bài", "comments": {"data": self.comments}}]}
        return {"data": []}

    def post(self, tok, path, payload):
        text = payload["message"] if isinstance(payload["message"], str) else payload["message"]["text"]
        self.sent.append(text)
        if not self.fail or self.deliver_anyway:
            if path.endswith("comments"):
                self.comments.insert(0, dict(self.msg(f"p1_{900 + len(self.sent)}", PAGE, text, self.now),
                                             parent={"id": path.split("/")[0]}))
            else:
                self.msgs.insert(0, self.msg(f"b{len(self.sent)}", PAGE, text, self.now))
        if self.fail:
            raise self.fail
        return {"id": f"b{len(self.sent)}"}

    def poll(self, after=0):
        self.now += after
        fb_inbox.poll_once()

    def rows(self):
        return fb_inbox.logs(ACC)

    def test_loi_roi_thanh_cong(self):
        self.fail = social.SocialError("HTTP 500")
        self.poll()
        self.assertEqual((self.rows()[0]["status"], self.rows()[0]["next_try"]), ("lỗi", T0 + 120))
        self.poll(60)                                  # chưa tới giờ hẹn
        self.assertEqual(len(self.sent), 1)
        self.fail = None
        self.poll(60)
        self.poll(600)
        self.assertEqual(self.sent, [REPLY["reply"]] * 2)
        self.assertEqual(self.draft.call_count, 1)     # không gọi AI lại
        self.assertEqual([r["status"] for r in self.rows()], ["đã trả lời"])

    def test_het_luot_thi_can_nhan_vien(self):
        self.fail = social.SocialError("HTTP 400")
        for wait in (0, 120, 600, 1800, 3600, 7200, 7200):
            self.poll(wait)
        self.assertEqual(len(self.sent), 5)
        [row] = self.rows()
        self.assertTrue(row["handover"])
        self.assertNotIn("next_try", row)

    def test_sap_qua_24_gio_thi_chuyen_nhan_vien_ngay(self):
        self.msgs = [self.msg("k1", "9", "Alo", T0 - fb_inbox.MSG_WINDOW + 60)]
        fb_inbox.save_config(ACC, since=T0 - 2 * 86400)
        self.fail = social.SocialError("HTTP 500")
        self.poll()
        self.assertTrue(self.rows()[0]["handover"])

    def test_bao_loi_nhung_da_toi_khach_thi_khong_gui_trung(self):
        self.fail, self.deliver_anyway = social.SocialError("quá thời gian chờ"), True
        self.poll()
        self.fail = None
        self.msgs.insert(0, self.msg("k2", "9", "Còn chủ nhật?", self.now + 60))
        self.poll(120)                                 # câu cũ được nhận ra; câu hỏi mới vẫn được AI trả lời
        self.assertEqual(len(self.sent), 2)
        self.assertEqual({r["key"]: r["status"] for r in self.rows()}, {"mk1": "đã trả lời", "mk2": "đã trả lời"})
        self.assertEqual(fb_inbox.paused(ACC), {})     # không nhầm câu của AI là người thật

    def test_binh_luan_long_nhau_khong_gui_trung(self):
        self.msgs = [self.msg("x", PAGE, "chào", T0 - 90000)]
        root = self.msg("p1_1", "8", "Hay quá", T0 - 90000)
        self.comments = [dict(self.msg("p1_2", "9", "Giá sao shop?", T0 - 30), parent={"id": "p1_1"}), root]
        self.fail, self.deliver_anyway = social.SocialError("quá thời gian chờ"), True
        self.poll()
        self.fail = None
        self.poll(120)
        self.poll(600)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual([r["status"] for r in self.rows()], ["đã trả lời"])

    def test_nguoi_that_tra_loi_thi_thoi(self):
        self.fail = social.SocialError("HTTP 500")
        self.poll()
        self.fail = None
        self.msgs.insert(0, self.msg("h", PAGE, "Chào bạn, mình là Lan", self.now + 60))
        self.poll(120)
        self.poll(fb_inbox.RETRY_STALE + 60)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(fb_inbox.load()["retry"][ACC], {})
        self.assertNotIn("next_try", self.rows()[0])


class Secrets(unittest.TestCase):
    def check_hidden(self, call, error):
        with mock.patch.object(requests, "request", side_effect=error), self.assertRaises(social.SocialError) as cm:
            call()
        self.assertNotIn(TOKEN, str(cm.exception))
        self.assertNotIn("s3cret", str(cm.exception))
        self.assertIsNone(cm.exception.__cause__)
        return str(cm.exception)

    def test_loi_mang_khong_lo_token(self):
        url = f"/v26.0/x?access_token={TOKEN}&client_secret=s3cret"
        for err in (requests.ConnectionError(f"Max retries exceeded with url: {url}"), requests.Timeout(url)):
            self.check_hidden(lambda: fb_inbox._g(TOKEN, "x"), err)
            self.check_hidden(lambda: fb_inbox._p(TOKEN, "x", {}), err)
            self.check_hidden(lambda: social._req("GET", "https://graph.facebook.com/x"), err)

    def test_facebook_nhac_lai_token_trong_loi(self):
        r = requests.Response()
        r.status_code = 400
        r._content = json.dumps({"error": {"message": f"Malformed access token {TOKEN}"}}).encode()
        with mock.patch.object(requests, "request", return_value=r), self.assertRaises(social.SocialError) as cm:
            fb_inbox._g(TOKEN, "x")
        self.assertEqual(str(cm.exception), "HTTP 400: Malformed access token ***")

    def test_che_token_giu_noi_dung_loi(self):
        self.assertEqual(social.redact("{'access_token': 'abc', 'x': 1}"), "{'access_token': '***', 'x': 1}")
        self.assertEqual(social.redact("https://localhost/?code=abc&state=1"), "https://localhost/?code=***&state=1")
        plain = "HTTP 400: (#10) Error validating access token: Session has expired, code 190"
        self.assertEqual(social.redact(plain), plain)


class Claude(unittest.TestCase):
    def test_goi_anthropic_co_trong_requirements(self):
        text = (pathlib.Path(__file__).parent.parent / "requirements.txt").read_text(encoding="utf-8")
        self.assertRegex(text, re.compile(r"^anthropic==", re.M))

    def test_goi_claude_qua_may_chu_gia(self):
        seen = {}

        class H(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                seen.update(key=self.headers["authorization"], body=json.loads(self.rfile.read(int(self.headers["content-length"]))))
                out = json.dumps({"id": "m", "type": "message", "role": "assistant", "model": seen["body"]["model"],
                                  "content": [{"type": "text", "text": "OK"}], "stop_reason": "end_turn",
                                  "stop_sequence": None, "usage": {"input_tokens": 3, "output_tokens": 1}}).encode()
                self.send_response(200)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass

        srv = http.server.HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        with mock.patch.dict(os.environ, ANTHROPIC_BASE_URL=f"http://127.0.0.1:{srv.server_port}"):
            for model in ("claude-opus-5-5", "claude-haiku-5-5"):      # có / không có mô hình dự phòng
                e = {"provider": "anthropic", "key": "k", "model": model}
                self.assertEqual(paid_llm._anthropic(e, "Chào", [], 10), ("OK", 3, 1))
        self.assertEqual(seen["key"], "Bearer k")


if __name__ == "__main__":
    unittest.main()
