"""Kiểm thử thông báo + tổng hợp ngày. Không gọi Telegram, Zalo, Facebook hay AI thật."""
import datetime
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

_HOME = tempfile.TemporaryDirectory()
os.environ["LASI_HOME"] = _HOME.name      # luôn ép thư mục tạm: kiểm thử xóa / ghi đè data/state

import requests  # noqa: E402

from lasi import ai, fb_inbox, notify, social, zalo  # noqa: E402

T = int(datetime.datetime(2026, 12, 24, 15, 0, tzinfo=notify.VN).timestamp())
TOKEN = "123456:BIMAT"


class DienThoai(unittest.TestCase):
    def test_nhan_so(self):
        for s, want in {"0900000001": ["0900000001"], "sđt 090.000.0001 nhé": ["0900000001"], "+84 900 000 001": ["0900000001"],
                        "84900000001": ["0900000001"], "0200 0000 001": ["02000000001"], "gọi 0900000001 hoặc 0912 345 678": ["0900000001", "0912345678"],
                        "giá 1500000 hay 2.500.000đ": [], "stk 19034567890123": [], "nhà 70m2 năm 2026": [], "": [],
                        "https://x.vn/0900000001": []}.items():
            self.assertEqual(notify.phones(s), want, s)
        self.assertEqual(notify.phones("số shop 0900 000 002 à", ("0900000002",)), [])


class Nen(unittest.TestCase):
    def setUp(self):
        for f in (fb_inbox.STATE, social.STATE, notify.STATE):
            self.assertTrue(f.is_relative_to(pathlib.Path(tempfile.gettempdir()).resolve()), f)
            f.unlink(missing_ok=True)
        self.now, self.sent, self.gui_loi = T, [], None
        social._upsert({"id": "fb-1", "platform": "facebook", "remote_id": "1", "name": "Trang", "access_token": "x", "status": "ok"})
        self.z = {"contacts": [], "messages": [], "drafts": [], "errors": []}
        for p in (mock.patch.object(notify.time, "time", lambda: self.now), mock.patch.object(notify, "send", self.fake_send),
                  mock.patch.object(zalo, "do", lambda a, **k: self.z)):
            p.start()
            self.addCleanup(p.stop)
        notify.update(lambda d: d.update(telegram={"token": TOKEN, "me": "@b", "chats": [{"id": "9", "name": "Tôi"}]}))
        with notify._locked() as d:
            d["since"] = T - 3600

    def fake_send(self, to, text):
        if self.gui_loi:
            raise notify.NotifyError(self.gui_loi)
        self.sent.append(text)

    def fb(self, key, text, **kw):
        with fb_inbox._locked() as d:
            d["log"].append(dict({"acc": "fb-1", "key": key, "kind": "message", "name": "Bình", "text": text, "reply": "Dạ vâng ạ.",
                                  "status": "đã trả lời", "handover": False, "reason": "", "at": self.now, "who": "k"}, **kw))

    def run_once(self):
        notify.collect()
        notify.deliver()
        out, self.sent = self.sent, []
        return out


class BaoNgay(Nen):
    def test_fanpage(self):
        self.fb("m0", "Shop ở đâu?")
        self.fb("m1", "gọi mình", said="0900 000 001\ngọi mình")
        self.fb("m2", "vay tiền 0911111111", status="bỏ qua", who="spam")
        self.fb("m3", "0911111112", at=T - 7200, who="cu")                 # trước lúc bật
        out = self.run_once()
        self.assertEqual(len(out), 1)
        for x in ("📞", "Bình", "Trang", "0900000001", "gọi mình", "Dạ vâng ạ."):
            self.assertIn(x, out[0])
        self.assertEqual(self.run_once(), [])                              # không báo lại

    def test_can_nguoi_gop_trong_5_phut_nhung_so_dien_thoai_bao_ngay(self):
        self.fb("a", "Cho xin số tài khoản", handover=True, reason="Xin STK")
        self.assertIn("🙋", self.run_once()[0])
        self.now += 60
        self.fb("b", "Sao chưa gửi?", handover=True)
        self.assertEqual(self.run_once(), [])
        self.fb("c", "Gọi 0900000001")
        out = self.run_once()
        self.assertEqual(len(out), 1)
        self.assertIn("Sao chưa gửi?", out[0])

    def test_loi_cho_thu_lai_thi_chua_bao_het_luot_thi_bao(self):
        self.fb("a", "alo", status="lỗi", next_try=T + 60)
        self.assertEqual(self.run_once(), [])
        self.fb("b", "alo", status="lỗi", handover=True, reason="Không gửi được")
        self.assertIn("CHƯA được trả lời", self.run_once()[0])

    def test_ai_loi_keo_dai(self):
        item = {"key": "m9", "name": "Lan", "text": "giá?", "psid": "7"}
        with mock.patch.object(fb_inbox, "draft", side_effect=RuntimeError("hết lượt")), self.assertRaises(RuntimeError):
            fb_inbox._handle({"id": "fb-1", "platform": "facebook", "name": "Trang", "remote_id": "1", "access_token": "x"}, {}, "message", item, False)
        self.assertEqual(self.run_once(), [])
        self.now += 700
        fb_inbox._ai_failed("fb-1", item, "hết lượt")
        self.assertIn("hết lượt", self.run_once()[0])
        fb_inbox._record("fb-1", "m9", {"kind": "message", "name": "Lan", "text": "giá?", "reply": "Dạ", "status": "đã trả lời"})
        self.assertEqual(fb_inbox.load()["ai_fail"], {})

    def test_zalo(self):
        ms = lambda s: (T + s) * 1000  # noqa: E731
        c = lambda i, **k: dict({"id": i, "name": f"K{i}", "mode": "auto", "pausedUntil": 0}, **k)  # noqa: E731
        m = lambda n, i, role, text, s: {"id": n, "contactId": i, "role": role, "text": text, "at": ms(s)}  # noqa: E731
        dr = lambda n, i, s, **k: dict({"id": n, "contactId": i, "text": "nháp", "needsHuman": True, "reason": "Xin STK",  # noqa: E731
                                        "status": "pending", "error": None, "at": ms(s)}, **k)
        self.z = {"contacts": [c("1"), c("2"), c("3", pausedUntil=ms(900)), c("4", mode="draft"), c("5"), c("6")],
                  "messages": [m(1, "1", "them", "cho xin", -100), m(2, "1", "them", "số tài khoản", -99), m(3, "2", "them", "0900000001", -10),
                               m(4, "3", "them", "stk?", -50), m(5, "4", "them", "alo", -50), m(6, "5", "them", "[Đã gửi ảnh]", -50),
                               m(7, "6", "them", "giá?", -50)],
                  "drafts": [dr(1, "1", -90), dr(2, "3", -40), dr(3, "4", -40, needsHuman=False), dr(4, "5", -40, needsHuman=False)],
                  "errors": [{"contactId": "6", "error": "hết lượt", "at": ms(-50)}]}
        out = self.run_once()
        self.assertEqual(len(out), 3)                                      # 3: chủ đang trực; 4: chỉ duyệt nháp; 2: đợi AI trả lời
        self.assertIn("cho xin / số tài khoản", out[0])
        self.assertIn("nháp", out[0])
        self.assertIn("Đã gửi ảnh", out[2])
        self.assertIn("hết lượt", out[1])
        self.now += 60
        self.z["messages"].append(m(8, "2", "me", "Em sẽ gọi ạ", 5))
        out = self.run_once()
        self.assertEqual(len(out), 1)
        self.assertIn("Em sẽ gọi ạ", out[0])

    def test_gui_loi_thi_gui_lai_khong_mat(self):
        self.fb("a", "0900000001")
        self.gui_loi = "mất mạng"
        self.assertEqual(self.run_once(), [])
        self.gui_loi = None
        self.assertEqual(self.run_once(), [])                              # chưa tới giờ thử lại
        self.now += 61
        self.assertEqual(len(self.run_once()), 1)
        self.assertEqual(notify.load()["outbox"], [])

    def test_tat_tung_loai(self):
        notify.update(lambda d: d.update(events={"phone": False, "human": True}))
        self.fb("a", "0900000001")
        self.assertEqual(self.run_once(), [])


class TongHop(Nen):
    def test_dung_gio_mot_lan_va_noi_tiep(self):
        with notify._locked() as d:
            d["daily"].update(until=T - 86400, date="")
        self.fb("a", "Làm web giá sao?")
        self.z = {"contacts": [{"id": "1", "name": "Mai", "mode": "auto", "pausedUntil": 0}], "drafts": [], "errors": [],
                  "messages": [{"id": 1, "contactId": "1", "role": "them", "text": "số em 0900000001", "at": T * 1000}]}
        tra = {"items": [{"id": 0, "need": "Hỏi giá web", "advised": "Báo từ 1,5 triệu", "next": ""}, {"id": 99, "need": "bịa"}]}
        with mock.patch.object(ai, "ask", return_value=(tra, "x")):
            self.assertFalse(notify.daily())                               # 15:00, chưa tới 20:00
            self.now = T + 5 * 3600
            self.assertTrue(notify.daily())
            self.assertFalse(notify.daily())
            notify.deliver()
            text = self.sent[0]
            for x in ("2 khách", "Bình", "Hỏi giá web", "Báo từ 1,5 triệu", "Mai", "0900000001", "Làm web giá sao?"):
                self.assertIn(x, text)
            self.assertNotIn("bịa", text)
            self.now += 86400
            self.assertTrue(notify.daily())
            notify.deliver()
            self.assertIn("Không có khách nào", self.sent[1])              # không tính lại khách hôm trước

    def test_ai_loi_van_gui_nguyen_van(self):
        self.fb("a", "Làm web giá sao?")
        with mock.patch.object(ai, "ask", side_effect=RuntimeError("hỏng")):
            self.assertIn("Làm web giá sao?", notify.digest(T - 10, T + 10))

    def test_bat_sau_gio_hen_thi_bat_dau_tu_mai(self):
        notify.STATE.unlink()
        gio = datetime.datetime(2026, 12, 24, 21, 0, tzinfo=notify.VN)
        with mock.patch.object(notify.datetime, "datetime", mock.Mock(wraps=datetime.datetime, now=lambda _tz: gio)):
            notify.update(lambda d: d.update(zalo={"id": "1", "name": "Tôi"}))
        self.assertEqual(notify.load()["daily"]["date"], "2026-12-24")


class Gui(unittest.TestCase):
    def test_cat_tin_dai(self):
        text = "\n".join(["dòng " + "x" * 90] * 100) + "\n" + "y" * 5000
        parts = notify._chunks(text, 1900)
        self.assertTrue(all(len(p) <= 1900 for p in parts))
        self.assertEqual("".join(parts).replace("\n", ""), text.replace("\n", ""))

    def test_khong_lo_token(self):
        e = requests.ConnectionError(f"https://api.telegram.org/bot{TOKEN}/sendMessage")
        with mock.patch.object(notify.requests, "post", side_effect=e), self.assertRaises(notify.NotifyError) as c:
            notify.telegram(TOKEN, "sendMessage")
        self.assertNotIn("BIMAT", str(c.exception))
        self.assertTrue(c.exception.__suppress_context__)

    def test_gop_tin_khach_chua_tra_loi(self):
        item = {"text": "gọi nhé", "history": [{"who": "khach", "text": "cũ"}, {"who": "page", "text": "Dạ"}, {"who": "khach", "text": "0900000001"},
                                               {"who": "page", "text": "Đã thêm nhãn tự động"}, {"who": "khach", "text": "gọi nhé"}]}
        self.assertEqual(fb_inbox._said(item), "0900000001\ngọi nhé")
        self.assertEqual(fb_inbox._said({"text": "bình luận"}), "bình luận")


if __name__ == "__main__":
    unittest.main()
