"""Kiểm thử phần Python của trang Zalo. Không gọi AI hay Zalo thật."""
import io
import json
import os
import pathlib
import tempfile
import unittest
from unittest import mock

_HOME = tempfile.TemporaryDirectory()
os.environ["LASI_HOME"] = _HOME.name      # luôn ép thư mục tạm: kiểm thử xóa / ghi đè data/state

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


class GeminiQuaTai(unittest.TestCase):
    def test_503_thi_sang_model_du_phong(self):
        from google import genai
        from lasi import costs, gemini_usage, llm, settings
        goi = []

        class Loi(Exception):
            code = 503

        def tra_loi(model, **_kw):
            goi.append(model)
            if model == "chinh":
                raise Loi("503 UNAVAILABLE")
            return mock.Mock(text="{}", usage_metadata=None)

        client = mock.MagicMock()
        client.__enter__.return_value.models.generate_content.side_effect = tra_loi
        cfg = {"gemini_api_key": "a,b,c,d", "gemini_model_name": "chinh", "gemini_fallback_model_name": "phu"}
        with mock.patch.object(genai, "Client", return_value=client), mock.patch.object(settings, "load", return_value=cfg), \
                mock.patch.object(gemini_usage, "record"), mock.patch.object(costs, "record"):
            self.assertEqual(llm._ask_gemini_free("x"), "{}")
        self.assertEqual(goi, ["chinh", "chinh", "phu"])


class Client(unittest.TestCase):
    def test_chua_chay(self):
        with mock.patch.object(zalo, "PORT", 9), self.assertRaises(zalo.NotRunning):
            zalo.state()

    def test_thieu_node_thi_bo_qua(self):
        with mock.patch.object(zalo.shutil, "which", return_value=None):
            self.assertIsNone(zalo.command(str(pathlib.Path(_HOME.name) / "a" / "python")))


if __name__ == "__main__":
    unittest.main()
