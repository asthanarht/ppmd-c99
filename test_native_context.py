import ctypes
import hashlib
import json
import os
import random
import struct
import subprocess
import sys
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import context_v1 as v1
import context_v2 as v2
from native_context import NativeContext

ROOT = Path(__file__).parent


class NativeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.codec = NativeContext(os.environ.get("CTX_LIBRARY"))

    def test_exact_frozen_corpus(self):
        root = ROOT/"context-benchmark"
        manifest = json.loads((root/"manifest.json").read_text())
        for row in manifest["inputs"]:
            with self.subTest(file=row["file"]):
                data = (root/"corpus"/row["file"]).read_bytes()
                self.assertEqual(hashlib.sha256(data).hexdigest(), row["sha256"])
                golden = (root/"archives"/(row["file"]+".v2.bin")).read_bytes()
                encoded = self.codec.compress(data)
                self.assertEqual(encoded, golden)
                self.assertEqual(self.codec.decompress(golden), data)
        self.assertEqual(hashlib.sha256((ROOT/"context_v1.py").read_bytes()).hexdigest(),
                         "3c08d6630fae3c27e1d1f61aec48c1f4e28329bf0a29a4f4a1d9d2609a58b9ca")
        self.assertEqual(hashlib.sha256((ROOT/"context_v2.py").read_bytes()).hexdigest(),
                         "8b8190861a3133c0376b8d0630a18e1a274936457d10be7105af7b5f59df0bcf")

    def test_edges_and_cross_decode(self):
        rng = random.Random(199)
        samples = [b"", b"\0", b"ab", bytes(range(256))*8,
                   b"a"*40000+b"b"*8000, b"ab"*20000+b"c"*100,
                   b'{"a":1}\r\n'*150]
        samples += [rng.randbytes(n) for n in (3, 7, 31, 255, 256, 257, 8192)]
        for data in samples:
            with self.subTest(size=len(data)):
                blob = self.codec.compress(data)
                self.assertEqual(blob, v2.compress(data))
                self.assertEqual(v2.decompress(blob), data)
                self.assertEqual(self.codec.decompress(blob), data)
        data = b"abcd"*((1 << 20)//4)
        self.assertEqual(self.codec.decompress(self.codec.compress(data)), data)
        with self.assertRaises(ValueError):
            self.codec.compress(data+b"x")

    def test_actual_capacity_reset(self):
        class TrackingModel(v2.ContextModel):
            resets = 0

            def contexts(self):
                if len(self.tables)+v1.ORDER+1 > v1.MAX_CONTEXTS:
                    type(self).resets += 1
                return super().contexts()

        data = random.Random(9371).randbytes(150000)
        expected = v1.compress_with(data, TrackingModel, v2.MAGIC)
        self.assertGreater(TrackingModel.resets, 0)
        actual = self.codec.compress(data)
        self.assertEqual(actual, expected)
        self.assertEqual(self.codec.decompress(expected), data)
        self.assertEqual(v2.decompress(actual), data)

    def test_malformed_and_bounds(self):
        blob = self.codec.compress(b"hello world\n"*100)
        bad = [blob[:31], blob[:-1], blob+b"\0"]
        for offset in (0, 4, 5, 6, 8, 16, 28):
            candidate = bytearray(blob)
            candidate[offset] ^= 1
            bad.append(bytes(candidate))
        candidate = bytearray(blob)
        struct.pack_into("<Q", candidate, 8, (1 << 20)+1)
        bad.append(bytes(candidate))
        candidate = bytearray(blob)
        struct.pack_into("<I", candidate, 24, 33)
        bad.append(bytes(candidate))
        bits = struct.unpack_from("<I", blob, 24)[0]
        candidate = bytearray(blob)
        candidate[32+(bits-1)//8] |= 1 << (7-(bits-1) % 8)
        bad.append(bytes(candidate))
        empty = bytearray(self.codec.compress(b""))
        empty[-1] |= 1
        bad.append(bytes(empty))
        for candidate in bad:
            with self.assertRaises(ValueError):
                self.codec.decompress(candidate)

        lib = self.codec.library
        original = b"hello world\n"*100
        for function, source, capacities in (
            (lib.ctx_compress_block, original, (0, 31, 32, len(blob)-1)),
            (lib.ctx_decompress_block, blob, (0, len(original)-1)),
        ):
            for capacity in capacities:
                guarded = (ctypes.c_ubyte*(capacity+32))(*([165]*(capacity+32)))
                written = ctypes.c_size_t(999)
                status = function(source, len(source), ctypes.byref(guarded, 16),
                                  capacity, ctypes.byref(written))
                self.assertEqual(status, 3)
                self.assertEqual(written.value, 0)
                self.assertEqual(bytes(guarded[:16]), b"\xa5"*16)
                self.assertEqual(bytes(guarded[-16:]), b"\xa5"*16)
        self.assertEqual(lib.ctx_compress_block(b"", 0, None, 0, None), 1)

    def test_seeded_mutation_stress(self):
        rng = random.Random(486)
        original = (b"A test of corruption checks and arithmetic boundaries.\n"*15)
        blob = self.codec.compress(original)
        for _ in range(2000):
            candidate = bytearray(blob)
            for _ in range(rng.randrange(1, 5)):
                candidate[rng.randrange(len(candidate))] ^= 1 << rng.randrange(8)
            try:
                decoded = self.codec.decompress(bytes(candidate))
            except ValueError:
                continue
            # Some finalization-bit changes are noncanonical but decode identically.
            self.assertEqual(decoded, original)

    def test_independent_concurrent_calls(self):
        samples = [bytes(range(256))*3, b"abc"*500, b"", b"same"*2000]
        expected = [v2.compress(data) for data in samples]

        def check(index):
            data, blob = samples[index], expected[index]
            self.assertEqual(self.codec.compress(data), blob)
            self.assertEqual(self.codec.decompress(blob), data)

        with ThreadPoolExecutor(max_workers=4) as executor:
            list(executor.map(check, list(range(4))*8))

    def test_cli_writes_real_archive(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"sample.txt"
            path.write_bytes(b"the rain in Spain "*300)
            output = Path(folder)/"sample.bin"
            golden = Path(folder)/"golden.bin"
            golden.write_bytes(v2.compress(path.read_bytes()))
            command = [sys.executable, str(ROOT/"native_context.py"), str(path),
                       "--output", str(output), "--reference", str(golden), "--repeat", "1"]
            if os.environ.get("CTX_LIBRARY"):
                command += ["--library", os.environ["CTX_LIBRARY"]]
            result = subprocess.run(command, capture_output=True, text=True, check=True)
            self.assertIn(f"bin_bytes={output.stat().st_size}", result.stdout)
            self.assertEqual(Path(str(output)+".restored").read_bytes(), path.read_bytes())
            repeated = subprocess.run(command, capture_output=True, text=True)
            self.assertNotEqual(repeated.returncode, 0)


if __name__ == "__main__":
    unittest.main()
