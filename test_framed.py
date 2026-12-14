import binascii
import hashlib
import os
import random
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

import context_v1

ROOT = Path(__file__).parent
EXE = Path(os.environ.get("CTX_FRAMED_EXE", ROOT / "framed-benchmark" / "bin" / "ctx1f.exe"))


def crc_header(blob, start, size):
    struct.pack_into("<I", blob, start + size - 4,
                     binascii.crc32(blob[start:start + size - 4]))


def frames(blob):
    assert blob[:8] == b"CTX1\x01\x00\x20\x00"
    position = 32
    result = []
    while blob[position:position + 4] == b"FRM1":
        size, plain = struct.unpack_from("<II", blob, position + 4)
        result.append((position, plain, blob[position + 32:position + 32 + size]))
        position += 32 + size
    assert blob[position:position + 4] == b"END1"
    assert position + 40 == len(blob)
    return result


class FramedTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.counter = 0

    def path(self, extension):
        self.counter += 1
        return self.root / (str(self.counter) + extension)

    def run_codec(self, mode, source, output, options=(), success=True):
        result = subprocess.run([str(EXE), mode, *options, str(source), str(output)],
                                capture_output=True, timeout=180)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        else:
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue(result.stderr)
        return result

    def encode(self, data, threads=4, kib=1):
        source, archive = self.path(".in"), self.path(".bin")
        source.write_bytes(data)
        self.run_codec("encode", source, archive, ("--threads", str(threads), "--chunk-kib", str(kib)))
        return source, archive

    def test_frozen_core_unchanged(self):
        self.assertEqual(hashlib.sha256((ROOT / "context_v1_native.c").read_bytes()).hexdigest(),
                         "6bd6b371050910e3a8b03f0471ce54c1055d3702be963a8ecd673744aadf4059")

    def test_boundaries_and_thread_identity(self):
        rng = random.Random(8019)
        for size in (0, 1, 1023, 1024, 1025, 8192, 8193, 17000):
            with self.subTest(size=size):
                data = rng.randbytes(size)
                source, archive = self.encode(data, 1)
                _, parallel = self.encode(data, 4)
                self.assertEqual(archive.read_bytes(), parallel.read_bytes())
                for workers in (1, 3):
                    restored = self.path(".out")
                    self.run_codec("decode", archive, restored, ("--threads", str(workers)))
                    self.assertEqual(restored.read_bytes(), source.read_bytes())
                self.assertEqual(len(frames(archive.read_bytes())), (size + 1023) // 1024)
                if size == 0:
                    self.assertEqual(archive.stat().st_size, 72)

    def test_python_block_identity_and_utf8_splits(self):
        data = ("Framing preserves exact byte predictions. 中文 Россия café\n" * 100).encode()
        _, archive = self.encode(data, 5)
        for number, (_, plain, payload) in enumerate(frames(archive.read_bytes())):
            chunk = data[number * 1024:(number + 1) * 1024]
            self.assertEqual(plain, len(chunk))
            self.assertEqual(payload, context_v1.compress(chunk))
            self.assertEqual(context_v1.decompress(payload), chunk)

    def test_multi_megabyte_and_max_chunk(self):
        book = (ROOT / "prose-benchmark" / "sources" / "pg2701.txt").read_bytes()
        data = book + book[:1000000]
        for kib in (128, 256, 1024):
            _, archive = self.encode(data, 4, kib)
            restored = self.path(".out")
            self.run_codec("decode", archive, restored, ("--threads", "4"))
            self.assertEqual(restored.read_bytes(), data)

    def reject(self, blob):
        archive, output = self.path(".bin"), self.path(".out")
        archive.write_bytes(blob)
        self.run_codec("decode", archive, output, ("--threads", "3"), success=False)
        self.assertFalse(output.exists(), "partial output must be removed")

    def test_truncation_checksums_and_framing(self):
        _, archive = self.encode(random.Random(73).randbytes(4000))
        good = archive.read_bytes()
        for length in (0, 4, 31, 32, 63, 64, len(good) - 41, len(good) - 1):
            self.reject(good[:length])
        self.reject(good + b"x")
        for offset in (4, 5, 16, 28, 32, 36, 44, 60, 75, len(good) - 8, len(good) - 1):
            bad = bytearray(good)
            bad[offset] ^= 1
            self.reject(bad)
        for offset, value in ((36, 0xFFFFFFFF), (40, 0), (40, 1025), (56, 1)):
            bad = bytearray(good)
            struct.pack_into("<I", bad, offset, value)
            crc_header(bad, 32, 32)
            self.reject(bad)
        blocks = frames(good)
        bad = bytearray(good)
        bad[64 + 28] ^= 1
        struct.pack_into("<I", bad, 44, binascii.crc32(bad[64:64 + len(blocks[0][2])]))
        crc_header(bad, 32, 32)
        self.reject(bad)
        bad = bytearray(good)
        struct.pack_into("<Q", bad, blocks[1][0] + 16, 0)
        crc_header(bad, blocks[1][0], 32)
        self.reject(bad)
        bad = bytearray(good)
        struct.pack_into("<Q", bad, 64 + 8, 999)
        struct.pack_into("<I", bad, 44, binascii.crc32(bad[64:64 + len(blocks[0][2])]))
        crc_header(bad, 32, 32)
        self.reject(bad)
        bad = bytearray(good)
        struct.pack_into("<Q", bad, len(good) - 24, 3999)
        crc_header(bad, len(good) - 40, 40)
        self.reject(bad)
        self.reject(context_v1.compress(b"legacy"))

    def test_no_overwrite_and_invalid_options(self):
        source, archive = self.encode(b"existing destination")
        original = archive.read_bytes()
        self.run_codec("encode", source, archive, success=False)
        self.assertEqual(archive.read_bytes(), original)
        for options in (("--threads", "0"), ("--threads", "65"),
                        ("--threads", "-1"), ("--threads", "999999999999"),
                        ("--chunk-kib", "1025"), ("--chunk-kib", "0")):
            output = self.path(".bin")
            self.run_codec("encode", source, output, options, success=False)
            self.assertFalse(output.exists())
        self.run_codec("decode", archive, self.path(".out"), ("--chunk-kib", "128"), success=False)
        before = source.read_bytes()
        self.run_codec("encode", source, source, success=False)
        self.assertEqual(source.read_bytes(), before)

    def test_defaults_and_aliases(self):
        source = self.path(".in")
        source.write_bytes(b"Default framed settings\n" * 8000)
        default, explicit, restored = self.path(".bin"), self.path(".bin"), self.path(".out")
        self.run_codec("compress", source, default)
        self.run_codec("encode", source, explicit, ("--threads", "1", "--chunk-kib", "128"))
        self.assertEqual(default.read_bytes(), explicit.read_bytes())
        self.run_codec("decompress", default, restored)
        self.assertEqual(restored.read_bytes(), source.read_bytes())


if __name__ == "__main__":
    unittest.main()
