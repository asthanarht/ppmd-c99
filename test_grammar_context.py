import random
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import grammar_context as gc


class GrammarArchiveTests(unittest.TestCase):
    def test_roundtrip_and_accounting(self):
        rng = random.Random(711)
        cases = [
            b"", b"a", b"\x00\xff", b"abcd"*1024, bytes(range(256))*4,
            "Unicode: \u00e9 \u0301 \U0001f642\r\n".encode()*120,
            rng.randbytes(10240),
        ]
        for data in cases:
            for rules, order in ((0, 0), (16, 2), (64, 4), (8, 6)):
                with self.subTest(length=len(data), rules=rules, order=order):
                    blob = gc.compress(data, rules, order)
                    self.assertEqual(gc.decompress(blob), data)
                    magic, h, flags, r, n, tokens, bits, crc = gc.HEADER.unpack_from(blob)
                    self.assertEqual(magic, b"GCX1")
                    self.assertEqual(flags, 0)
                    self.assertEqual(n, len(data))
                    self.assertLessEqual(r, rules)
                    self.assertEqual(len(blob), 32+(gc.grammar_bits(r)+7)//8+(bits+7)//8)

    def test_deterministic_serialization(self):
        data = b"abcabcabcbacbac"*100
        self.assertEqual(gc.compress(data), gc.compress(data))

    def test_context_reset_and_rescale(self):
        data = (b"abacabadabacaba\xff"*128)+bytes(range(256))
        with patch.object(gc, "RESCALE", 64):
            self.assertEqual(gc.decompress(gc.compress(data, 0, 2)), data)
        with patch.object(gc, "MAX_CONTEXTS", 8):
            self.assertEqual(gc.decompress(gc.compress(data, 0, 2)), data)

    def test_bad_headers_and_truncation(self):
        blob = gc.compress(b"abcdefgh"*128)
        for end in (0, 1, 31, 32, len(blob)-1):
            with self.assertRaises(ValueError):
                gc.decompress(blob[:end])
        for index, value in ((0, b"BAD!"), (1, 7), (2, 1), (3, 1025),
                             (4, gc.MAX_INPUT+1), (5, 2000)):
            fields = list(gc.HEADER.unpack_from(blob))
            fields[index] = value
            with self.assertRaises(ValueError):
                gc.decompress(gc.HEADER.pack(*fields)+blob[32:])
        with self.assertRaises(ValueError):
            gc.decompress(blob+b"\x00")
        with self.assertRaises(ValueError):
            gc.decompress(blob, max_output=20)

    def test_checksum_guard_and_forward_reference(self):
        blob = gc.compress(b"abcdefghijklmnop"*128, 16, 4)
        damaged = bytearray(blob)
        damaged[28] ^= 1
        with self.assertRaisesRegex(ValueError, "CRC32"):
            gc.decompress(damaged)
        fields = gc.HEADER.unpack_from(blob)
        r, bits = fields[3], fields[6]
        g = gc.grammar_bits(r)
        off = 32+(g+7)//8
        damaged = bytearray(blob)
        bit = bits-32
        damaged[off+bit//8] ^= 1 << (7-bit % 8)
        with self.assertRaisesRegex(ValueError, "guard"):
            gc.decompress(damaged)
        source = gc.BitReader(blob[32:off], g)
        writer = gc.BitWriter()
        for i in range(r):
            width = (255+i).bit_length()
            left, right = source.get(width), source.get(width)
            writer.put(257 if i == 1 else left, width)
            writer.put(right, width)
        with self.assertRaisesRegex(ValueError, "forward"):
            gc.decompress(blob[:32]+writer.finish()+blob[off:])

    def test_cli_writes_and_refuses_overwrite(self):
        script = str(Path(gc.__file__).resolve())
        with tempfile.TemporaryDirectory() as folder:
            src, dst = Path(folder)/"source.txt", Path(folder)/"output.bin"
            src.write_bytes(b"the rain in Spain.\r\n"*100)
            command = [sys.executable, script, str(src), "--output", str(dst), "--repeat", "1"]
            done = subprocess.run(command, capture_output=True, text=True, check=True)
            self.assertIn(f"bin_bytes={dst.stat().st_size}", done.stdout)
            self.assertEqual(Path(str(dst)+".restored").read_bytes(), src.read_bytes())
            original = dst.read_bytes()
            refused = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(refused.returncode, 0)
            self.assertEqual(dst.read_bytes(), original)


if __name__ == "__main__":
    unittest.main()
