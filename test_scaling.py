import binascii
import os
import random
import struct
import subprocess
import tempfile
import unittest
from pathlib import Path

from native_context import NativeContext
from native_v1 import NativeV1

ROOT = Path(__file__).parent
BIN = ROOT / "scaling-benchmark" / "bin"
FRAME = Path(os.environ.get("SCALE_FRAME_EXE", BIN / "ctx1-scale.exe"))
STREAM = Path(os.environ.get("SCALE_STREAM_EXE", BIN / "ctx1-stream.exe"))
LIB = Path(os.environ.get("SCALE_LIBRARY", BIN / "scaling-core.dll"))
CORPUS = ROOT / "framed-benchmark" / "corpus" / "multilingual-complete.txt"


def inner_frames(blob):
    assert blob[:8] == b"CTX1\x02\x00\x20\x00"
    position = 32
    result = []
    while blob[position:position + 4] == b"FRM1":
        length = struct.unpack_from("<I", blob, position + 4)[0]
        result.append(blob[position + 32:position + 32 + length])
        position += 32 + length
    assert blob[position:position + 4] == b"END1" and position + 40 == len(blob)
    return result


class ScalingTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.counter = 0
        self.codec = NativeContext(LIB)

    def path(self, extension):
        self.counter += 1
        return self.root / (str(self.counter) + extension)

    def run_codec(self, exe, mode, source, output, options=(), success=True):
        result = subprocess.run([str(exe), mode, *options, str(source), str(output)],
                                capture_output=True, timeout=180)
        if success:
            self.assertEqual(result.returncode, 0, result.stderr.decode(errors="replace"))
        else:
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue(result.stderr)
        return result

    def encode(self, data, exe, options=()):
        source, archive = self.path(".txt"), self.path(".bin")
        source.write_bytes(data)
        self.run_codec(exe, "encode", source, archive, options)
        return source, archive

    def test_legacy_block_identity(self):
        original = NativeV1()
        with CORPUS.open("rb") as f:
            data = f.read(1 << 20)
        for size in (0, 1, 65537, 512 << 10, 1 << 20):
            part = data[:size]
            self.assertEqual(self.codec.compress(part), original.compress(part))

    def test_stream_payload_matches_monolithic_blocks(self):
        with CORPUS.open("rb") as f:
            data = f.read(4 << 20)
        for size in (0, 1, 65535, 65536, 65537, (1 << 20) + 17, 4 << 20):
            with self.subTest(size=size):
                part = data[:size]
                source, archive = self.encode(part, STREAM)
                block = self.codec.compress(part)
                blob = archive.read_bytes()
                self.assertEqual(blob[64:-32], block[32:])
                self.assertEqual(struct.unpack_from("<Q", blob, 16)[0],
                                 struct.unpack_from("<I", block, 24)[0])
                restored = self.path(".restored")
                self.run_codec(STREAM, "decode", archive, restored)
                self.assertEqual(source.read_bytes(), restored.read_bytes())

    def test_large_frames_and_worker_identity(self):
        with CORPUS.open("rb") as f:
            data = f.read((8 << 20) + 11)
        for kib in (512, 1024, 2048, 4096):
            _, one = self.encode(data, FRAME, ("--threads", "1", "--chunk-kib", str(kib)))
            source, many = self.encode(data, FRAME, ("--threads", "12", "--chunk-kib", str(kib)))
            self.assertEqual(one.read_bytes(), many.read_bytes())
            for number, payload in enumerate(inner_frames(one.read_bytes())):
                self.assertEqual(payload, self.codec.compress(data[number*kib*1024:(number+1)*kib*1024]))
            restored = self.path(".restored")
            self.run_codec(FRAME, "decode", many, restored, ("--threads", "12"))
            self.assertEqual(source.read_bytes(), restored.read_bytes())

    def test_random_stream_buffer_and_reset_boundaries(self):
        data = random.Random(4601).randbytes((2 << 20) + 29)
        _, archive = self.encode(data, STREAM)
        self.assertEqual(archive.read_bytes()[64:-32], self.codec.compress(data)[32:])
        output = self.path(".restored")
        result = self.run_codec(STREAM, "decode", archive, output)
        self.assertEqual(output.read_bytes(), data)
        self.assertNotIn(b"capacity_resets=0", result.stderr)

    def reject(self, blob):
        archive, output = self.path(".bin"), self.path(".out")
        archive.write_bytes(blob)
        self.run_codec(STREAM, "decode", archive, output, success=False)
        self.assertFalse(output.exists())

    def test_stream_corruption_and_no_overwrite(self):
        source, archive = self.encode(b"checked streaming bytes\n" * 7000, STREAM)
        good = archive.read_bytes()
        for size in (0, 4, 63, 64, len(good) - 33, len(good) - 1):
            self.reject(good[:size])
        self.reject(good + b"x")
        for offset in (4, 5, 28, 60, 65, len(good) - 33, len(good) - 1):
            bad = bytearray(good)
            bad[offset] ^= 1
            self.reject(bad)
        bad = bytearray(good)
        bad[24] ^= 1
        struct.pack_into("<I", bad, 60, binascii.crc32(bad[:60]))
        self.reject(bad)
        bad = bytearray(good)
        struct.pack_into("<Q", bad, 8, 2**64 - 1)
        struct.pack_into("<I", bad, 60, binascii.crc32(bad[:60]))
        self.reject(bad)
        self.run_codec(STREAM, "encode", source, archive, success=False)
        self.assertEqual(archive.read_bytes(), good)
        self.run_codec(FRAME, "decode", archive, self.path(".out"), success=False)
        output = self.path(".bin")
        self.run_codec(FRAME, "encode", source, output, ("--chunk-kib", "4097"), success=False)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
