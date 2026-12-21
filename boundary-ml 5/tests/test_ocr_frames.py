import importlib.util
import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch, Mock

worker = Path(__file__).resolve().parents[1] / "electron-app/python/ocr_easy.py"
spec = importlib.util.spec_from_file_location("ocr_easy", worker)
ocr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ocr)


class OcrFramesTests(unittest.TestCase):
    def test_bad_frame_stops_the_cycle(self):
        for data in (b"\x00", bytes(4), bytes([1, 0, 0, 0]), bytes([0, 0, 0, 3, 1])):
            with self.assertRaises(ValueError):
                list(ocr.frames(io.BytesIO(data)))

    def test_one_reader_for_two_images(self):
        data = bytes([0, 0, 0, 2, 97, 98, 0, 0, 0, 1, 99])
        source = Mock(buffer=io.BytesIO(data))
        sink = io.StringIO()
        with patch.object(sys, "argv", ["ocr_easy.py", "--frames"]), \
             patch.object(sys, "stdin", source), patch.object(sys, "stdout", sink), \
             patch.object(ocr, "make_reader", return_value=bytes.decode) as make:
            ocr.main()
        make.assert_called_once()
        self.assertEqual(json.loads(sink.getvalue()), ["ab", "c"])
