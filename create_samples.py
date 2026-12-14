"""Create actual native sample archives; never overwrite existing evidence."""
import argparse
import hashlib
import json
import platform
import subprocess
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

import context_v1
import context_v2
from build_native import ROOT, artifact_paths
from native_context import NativeContext


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=ROOT / "examples")
    parser.add_argument("--build-dir", type=Path, default=ROOT / "build")
    args = parser.parse_args()
    output = args.output_dir.resolve()
    output.mkdir(parents=True, exist_ok=True)
    paths = artifact_paths(args.build_dir.resolve())
    source = ROOT / "examples" / "sample.txt"
    data = source.read_bytes()
    rows = []
    cases = (
        ("v1-block", "ctx1", "compress", "decompress", ()),
        ("v1-framed", "ctx1f", "encode", "decode", ("--threads", "2")),
        ("v1-scaling", "ctx1-scale", "encode", "decode",
         ("--threads", "2", "--chunk-kib", "4096")),
        ("v1-stream", "ctx1-stream", "encode", "decode", ()),
    )
    with tempfile.TemporaryDirectory() as temporary:
        for label, target, encode, decode, options in cases:
            archive = output / f"sample.{label}.bin"
            restored = Path(temporary) / label
            start = time.perf_counter_ns()
            enc = subprocess.run([str(paths[target]), encode, *options,
                                  str(source), str(archive)], capture_output=True, check=True)
            encode_ms = (time.perf_counter_ns() - start) / 1e6
            start = time.perf_counter_ns()
            dec = subprocess.run([str(paths[target]), decode,
                                  str(archive), str(restored)], capture_output=True, check=True)
            decode_ms = (time.perf_counter_ns() - start) / 1e6
            if restored.read_bytes() != data:
                raise AssertionError(f"round trip failed: {label}")
            blob = archive.read_bytes()
            if label == "v1-block" and blob != context_v1.compress(data):
                raise AssertionError("C99/Python v1 bytes differ")
            rows.append({"codec": label, "file": archive.name,
                         "archive_bytes": archive.stat().st_size,
                         "bpc": 8 * archive.stat().st_size / len(data),
                         "sha256": digest(blob), "roundtrip": True,
                         "encode_ms": encode_ms, "decode_ms": decode_ms,
                         "timing_scope": "single fresh CLI process, includes startup and I/O",
                         "encode_stderr": enc.stderr.decode().strip(),
                         "decode_stderr": dec.stderr.decode().strip()})
    codec = NativeContext(paths["context_native"])
    start = time.perf_counter_ns()
    blob = codec.compress(data)
    encode_ms = (time.perf_counter_ns() - start) / 1e6
    archive = output / "sample.v2-block.bin"
    with archive.open("xb") as stream:
        stream.write(blob)
    start = time.perf_counter_ns()
    decoded = codec.decompress(archive.read_bytes())
    decode_ms = (time.perf_counter_ns() - start) / 1e6
    if decoded != data or blob != context_v2.compress(data):
        raise AssertionError("C99/Python v2 identity or round trip failed")
    rows.append({"codec": "v2-block", "file": archive.name,
                 "archive_bytes": archive.stat().st_size,
                 "bpc": 8 * archive.stat().st_size / len(data),
                 "sha256": digest(blob), "roundtrip": True,
                 "encode_ms": encode_ms, "decode_ms": decode_ms,
                 "timing_scope": "single ctypes call; decode includes archive read"})
    report = {
        "created_utc": datetime.now(timezone.utc).isoformat(),
        "purpose": "Original small interoperability sample; not a benchmark win.",
        "platform": platform.platform(),
        "input_file": "examples/sample.txt", "input_bytes": len(data),
        "input_sha256": digest(data), "results": rows,
        "warning": "One-shot smoke timings are not performance estimates and "
                   "CLI/ctypes timing scopes are not comparable.",
    }
    with (output / "results.json").open("x", encoding="utf-8") as stream:
        json.dump(report, stream, indent=2)
        stream.write("\n")
    for row in rows:
        print(f"{row['codec']}: archive_bytes={row['archive_bytes']} "
              f"bpc={row['bpc']:.6f} roundtrip=True")


if __name__ == "__main__":
    main()
