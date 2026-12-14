import contextlib
import io
import json
import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import context_v1 as v1
import context_v2 as v2
import time_contexts


class NoOutputCoder:
    def interval(self, start, end, total):
        assert 0 <= start < end <= total


class ContextTests(unittest.TestCase):
    def test_roundtrip_full_archive(self):
        rng = random.Random(901)
        samples = [b"", b"\0", b"ab"*1000, bytes(range(256))*8,
                   rng.randbytes(8192), b'{"value":100}\r\n'*150]
        for codec in (v1, v2):
            for data in samples:
                with self.subTest(codec=codec.MAGIC, size=len(data)):
                    blob = codec.compress(data)
                    self.assertEqual(codec.decompress(blob), data)
                    self.assertEqual(codec.compress(data), blob)
                    self.assertEqual(len(blob), 32+(v1.HEADER.unpack_from(blob)[6]+7)//8)

    def test_identical_model_capacity(self):
        data = (b"prefix A "*50+b"prefix B "*50+b"prefix C "*50)*3
        data += bytes(range(256))*2
        a, b = v1.ContextModel(), v2.ContextModel()
        coder = NoOutputCoder()
        for i, symbol in enumerate(data):
            a.process(coder, symbol)
            b.process(coder, symbol)
            if i % 97 == 0:
                self.assertEqual(a.tables.keys(), b.tables.keys())
                for key in a.tables:
                    self.assertEqual(list(a.tables[key][0]), list(b.tables[key][0]))
        self.assertNotEqual(a.tables[()][1], b.tables[()][1])

    def test_deterministic_context_not_aged_early(self):
        for codec in (v1, v2):
            model = codec.ContextModel()
            for _ in range(500):
                model.process(NoOutputCoder(), 65)
            self.assertEqual(model.tables[()][1], 500)

    def test_reset_synchronization(self):
        with patch.object(v1, "MAX_CONTEXTS", 12):
            for codec in (v1, v2):
                data = bytes(range(100))*5
                self.assertEqual(codec.decompress(codec.compress(data)), data)

    def test_malformed_and_wrong_version(self):
        for codec, other in ((v1, v2), (v2, v1)):
            blob = codec.compress(b"hello world\n"*100)
            for bad in (blob[:31], blob[:-1], blob+b"\0", b"BAD!"+blob[4:]):
                with self.assertRaises(ValueError):
                    codec.decompress(bad)
            with self.assertRaises(ValueError):
                other.decompress(blob)
            corrupt = bytearray(blob)
            corrupt[28] ^= 1
            with self.assertRaisesRegex(ValueError, "CRC"):
                codec.decompress(corrupt)
            with self.assertRaises(ValueError):
                codec.decompress(blob, max_output=10)

    def test_cli_measures_disk(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"input.txt"
            path.write_bytes(b"sample text "*250)
            for codec in (v1, v2):
                output = Path(folder)/(codec.MAGIC.decode()+".bin")
                result = subprocess.run(
                    [sys.executable, str(Path(codec.__file__).resolve()), str(path),
                     "--output", str(output), "--repeat", "1"],
                    capture_output=True, text=True, check=True)
                self.assertIn(f"bin_bytes={output.stat().st_size}", result.stdout)
                self.assertEqual(Path(str(output)+".restored").read_bytes(), path.read_bytes())

    def test_paired_timing_harness(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root/"corpus").mkdir()
            (root/"archives").mkdir()
            for name in ("nginx-1024.jsonl", "apache-2k.log", "pride-and-prejudice.txt"):
                data = (name+"\n").encode()*8
                (root/"corpus"/name).write_bytes(data)
                for label, codec in (("v1", v1), ("v2", v2)):
                    (root/"archives"/(name+"."+label+".bin")).write_bytes(codec.compress(data))
            with patch.object(time_contexts, "ROOT", root), \
                    patch.object(time_contexts, "verify_freeze"), \
                    contextlib.redirect_stdout(io.StringIO()):
                time_contexts.main()
            report = json.loads((root/"paired-timing.json").read_text())
            self.assertEqual(len(report["records"]), 3)
            for row in report["records"]:
                self.assertEqual(len(row["samples_ms"]["v1"]), 3)
                self.assertEqual(len(row["samples_ms"]["v2"]), 3)


if __name__ == "__main__":
    unittest.main()
