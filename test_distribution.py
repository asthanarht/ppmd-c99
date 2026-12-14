"""Data-independent checks for the published source and native sample artifacts."""
import hashlib
import json
import random
import subprocess
import tempfile
import unittest
from pathlib import Path

import context_v1
import context_v2
from build_native import ROOT, artifact_paths
from native_context import NativeContext


class DistributionTests(unittest.TestCase):
    def test_published_snapshot_hashes(self):
        report = json.loads((ROOT / "publication-manifest.json").read_text())
        for row in report["published_files"]:
            with self.subTest(path=row["path"]):
                path = (ROOT / row["path"]).resolve()
                self.assertTrue(path.is_relative_to(ROOT))
                data = path.read_bytes()
                self.assertEqual(len(data), row["published_bytes"])
                self.assertEqual(hashlib.sha256(data).hexdigest(), row["published_sha256"])
                if path.suffix in {".c", ".py"}:
                    self.assertEqual(row["sha256"], row["published_sha256"])

    def test_native_samples_and_python_identity(self):
        paths = artifact_paths()
        folder = ROOT / "examples"
        report = json.loads((folder / "results.json").read_text())
        data = (folder / "sample.txt").read_bytes()
        self.assertEqual(len(data), report["input_bytes"])
        self.assertEqual(hashlib.sha256(data).hexdigest(), report["input_sha256"])
        targets = {"v1-block": ("ctx1", "decompress"),
                   "v1-framed": ("ctx1f", "decode"),
                   "v1-scaling": ("ctx1-scale", "decode"),
                   "v1-stream": ("ctx1-stream", "decode")}
        with tempfile.TemporaryDirectory() as temporary:
            for row in report["results"]:
                archive = folder / row["file"]
                blob = archive.read_bytes()
                self.assertEqual(len(blob), row["archive_bytes"])
                self.assertEqual(hashlib.sha256(blob).hexdigest(), row["sha256"])
                if row["codec"] == "v2-block":
                    native = NativeContext(paths["context_native"])
                    self.assertEqual(native.decompress(blob), data)
                    self.assertEqual(native.compress(data), blob)
                    self.assertEqual(context_v2.compress(data), blob)
                else:
                    target, mode = targets[row["codec"]]
                    restored = Path(temporary) / row["codec"]
                    subprocess.run([str(paths[target]), mode, str(archive), str(restored)],
                                   check=True, capture_output=True, timeout=60)
                    self.assertEqual(restored.read_bytes(), data)
                    if row["codec"] == "v1-block":
                        self.assertEqual(context_v1.compress(data), blob)
                        reencoded = Path(temporary) / "native-v1.bin"
                        subprocess.run([str(paths[target]), "compress",
                                        str(folder / "sample.txt"), str(reencoded)],
                                       check=True, capture_output=True, timeout=60)
                        self.assertEqual(reencoded.read_bytes(), blob)

    def test_parallel_and_continuous_synthetic_boundaries(self):
        paths = artifact_paths()
        seed = (ROOT / "examples" / "sample.txt").read_bytes()
        seed += random.Random(1915).randbytes(8192)
        size = (4 << 20) + 17
        data = (seed * ((size + len(seed) - 1) // len(seed)))[:size]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "input.txt"
            source.write_bytes(data)
            for kib in (512, 4096):
                archives = []
                for workers in (1, 4):
                    archive = root / f"{kib}-{workers}.bin"
                    subprocess.run([str(paths["ctx1-scale"]), "encode", "--threads",
                                    str(workers), "--chunk-kib", str(kib),
                                    str(source), str(archive)],
                                   check=True, capture_output=True, timeout=180)
                    archives.append(archive)
                self.assertEqual(archives[0].read_bytes(), archives[1].read_bytes())
                restored = root / f"{kib}.restored"
                subprocess.run([str(paths["ctx1-scale"]), "decode", "--threads", "4",
                                str(archives[1]), str(restored)],
                               check=True, capture_output=True, timeout=180)
                self.assertEqual(restored.read_bytes(), data)
            archive, restored = root / "stream.bin", root / "stream.restored"
            subprocess.run([str(paths["ctx1-stream"]), "encode", str(source), str(archive)],
                           check=True, capture_output=True, timeout=180)
            subprocess.run([str(paths["ctx1-stream"]), "decode", str(archive), str(restored)],
                           check=True, capture_output=True, timeout=180)
            self.assertEqual(restored.read_bytes(), data)
