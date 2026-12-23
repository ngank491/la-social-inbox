"""Kiểm thử phần Python của trang Zalo. Không gọi AI hay Zalo thật."""
import io
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

_HOME = tempfile.TemporaryDirectory()
os.environ.setdefault("LASI_HOME", _HOME.name)

from lasi import ai, zalo, zalo_ai  # noqa: E402

THEM = {"role": "them", "text": 'Mai "mấy giờ" {làm}?'}


class ZaloAi(unittest.TestCase):
    def ask(self, answer, **data):
        with mock.patch.object(ai, "ask", return_value=(answer, "thử")) as m:
            out = zalo_ai.compose({"history": [THEM], "guide": "Giờ làm 8h<!-- ghi chú kín -->", "now": "thứ Hai", **data})
        self.prompt = m.call_args[0][0]
        return out

    def test_soan(self):
        out = self.ask({"needs_human": False, "reason": "r", "reply": " 8h nhé "}, note="Gọi là sếp")
        self.assertEqual(out, {"needsHuman": False, "reason": "r", "text": "8h nhé"})
        self.assertIn("Gọi là sếp", self.prompt)
        self.assertIn(json.dumps(THEM["text"], ensure_ascii=False), self.prompt)
        self.assertNotIn("ghi chú kín", self.prompt)

    def test_ket_qua_thieu_thi_cho_nguoi_that(self):
        for bad in ({"reply": "ok"}, {"needs_human": "false", "reply": "ok"}, {"needs_human": False, "reply": ""},
                    {"needs_human": False, "reply": None}):
            self.assertTrue(self.ask(bad)["needsHuman"], bad)

    def test_khong_co_tin_can_tra_loi(self):
        for h in ([], [THEM, {"role": "me", "text": "ok"}]):
            with self.assertRaises(ValueError):
                zalo_ai.build_prompt({"history": h})

    def test_loi_ai_duoc_bao_lai(self):
        out = io.BytesIO()
        with mock.patch.object(ai, "ask", side_effect=RuntimeError("hết lượt")), \
                mock.patch.object(zalo_ai.sys, "stdin", mock.Mock(buffer=io.BytesIO(json.dumps({"history": [THEM]}).encode()))), \
                mock.patch.object(zalo_ai.sys, "stdout", mock.Mock(buffer=out)):
            zalo_ai.main()
        self.assertEqual(json.loads(out.getvalue()), {"error": "hết lượt"})


class Client(unittest.TestCase):
    def test_chua_chay(self):
        with mock.patch.object(zalo, "PORT", 9), self.assertRaises(zalo.NotRunning):
            zalo.state()

    def test_thieu_node_thi_bo_qua(self):
        with mock.patch.object(zalo.shutil, "which", return_value=None):
            self.assertIsNone(zalo.command(str(pathlib.Path(_HOME.name) / "a" / "python")))


if __name__ == "__main__":
    unittest.main()
