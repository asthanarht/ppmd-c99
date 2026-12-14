import hashlib
import itertools
import json
import os
import subprocess
import tempfile
import unittest
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

import context_v1
import test_native_context as shared
from fetch_prose_corpus import protocol, sample
from native_v1 import NativeV1
from prose_statistics import holm, signed_rank

ROOT = Path(__file__).parent


class NativeV1Tests(shared.NativeTests):
    @classmethod
    def setUpClass(cls):
        cls.path = os.environ.get("CTX1_LIBRARY") or str(ROOT/"prose-benchmark"/"bin"/"context_v1.dll")
        cls.codec = NativeV1(cls.path)

    def setUp(self):
        reference = patch.object(shared, "v2", context_v1)
        environment = patch.dict(os.environ, {"CTX_LIBRARY": self.path})
        reference.start()
        environment.start()
        self.addCleanup(reference.stop)
        self.addCleanup(environment.stop)

    def test_exact_frozen_corpus(self):
        root = ROOT/"context-benchmark"
        for row in json.loads((root/"manifest.json").read_text())["inputs"]:
            data = (root/"corpus"/row["file"]).read_bytes()
            blob = (root/"archives"/(row["file"]+".v1.bin")).read_bytes()
            self.assertEqual(self.codec.compress(data), blob)
            self.assertEqual(self.codec.decompress(blob), data)
        self.assertEqual(hashlib.sha256((ROOT/"context_v1.py").read_bytes()).hexdigest(),
                         protocol()["frozen_model"]["sha256"])

    def test_standalone_binary_and_no_overwrite(self):
        binary = ROOT/"prose-benchmark"/"bin"/"ctx1.exe"
        with tempfile.TemporaryDirectory() as folder:
            source, archive, restored = [Path(folder)/n for n in ("input.txt", "out.bin", "back.txt")]
            source.write_bytes(bytes(range(256))*8+b"\0"*40000)
            subprocess.run([str(binary), "compress", str(source), str(archive)],
                           capture_output=True, check=True)
            self.assertEqual(archive.read_bytes(), context_v1.compress(source.read_bytes()))
            subprocess.run([str(binary), "decompress", str(archive), str(restored)],
                           capture_output=True, check=True)
            self.assertEqual(restored.read_bytes(), source.read_bytes())
            result = subprocess.run([str(binary), "compress", str(source), str(archive)],
                                    capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(archive.read_bytes(), context_v1.compress(source.read_bytes()))
            source.write_bytes(b"bad")
            restored.unlink()
            result = subprocess.run([str(binary), "decompress", str(source), str(restored)],
                                    capture_output=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse(restored.exists())


class ProtocolTests(unittest.TestCase):
    def test_utf8_window_preserves_original_bytes(self):
        p = {"minimum_body_bytes": 1, "target_sample_bytes": 7}
        body = "é漢字аabcdefghé".encode()
        data, offsets = sample(body, False, p)
        data.decode("utf-8")
        self.assertLessEqual(len(data), 7)
        self.assertEqual(data, body[offsets["sample_start_in_body"]:offsets["sample_end_in_body"]])
        wrapped = b"*** START OF THE PROJECT GUTENBERG EBOOK X ***\r\n"+body
        wrapped += b"\r\n*** END OF THE PROJECT GUTENBERG EBOOK X ***\r\n"
        data, offsets = sample(wrapped, True, p)
        start = offsets["body_start"]+offsets["sample_start_in_body"]
        end = offsets["body_start"]+offsets["sample_end_in_body"]
        self.assertEqual(data, wrapped[start:end])
        with self.assertRaises(ValueError):
            sample(body, True, p)

    def test_exact_distribution_matches_independent_enumeration(self):
        cases = ([1, 2, 3], [1, -1, 2, -3, 0], [1, 1, -2, 0],
                 [0, 0], [-4, -4, -2, 7, 9], [3, -2, 5, 5, -8, 0])
        for differences in cases:
            values = [v for v in differences if v]
            ranks = [Fraction(1+sum(abs(x) < abs(v) for x in values),
                              1)+Fraction(sum(abs(x) == abs(v) for x in values)-1, 2)
                     for v in values]
            sums = [sum(r for r, sign in zip(ranks, signs) if sign)
                    for signs in itertools.product((False, True), repeat=len(values))]
            observed = sum(r for r, v in zip(ranks, values) if v > 0)
            expected = min(Fraction(1), Fraction(2*min(
                sum(s <= observed for s in sums), sum(s >= observed for s in sums)), len(sums)))
            actual = signed_rank(differences)
            self.assertEqual(Fraction(actual["two_sided_p"]["fraction"]), expected)
        self.assertEqual(Fraction(signed_rank(list(range(1, 23)))["two_sided_p"]["fraction"]),
                         Fraction(1, 2097152))
        self.assertEqual(holm([Fraction(1, 100), Fraction(4, 100), Fraction(3, 100)]),
                         [Fraction(3, 100), Fraction(6, 100), Fraction(6, 100)])


if __name__ == "__main__":
    unittest.main()
