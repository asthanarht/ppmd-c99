"""Reproduce the full on-disk scoreboard with fresh-process native timing/RAM."""
import argparse
import csv
import ctypes
import hashlib
import io
import json
import os
import platform
import random
import statistics
import struct
import subprocess
import sys
import time
from pathlib import Path

from benchmark_contexts import save, save_json, verify_freeze
from native_baselines import Brotli, Zstd, baseline_directory
from native_context import NativeContext

ROOT = Path(__file__).parent
CORPUS = ROOT/"context-benchmark"
OUT = ROOT/"native-benchmark"
CODECS = ("ctx2-c99", "brotli-q11", "zstd-19")
EXTENSIONS = {"ctx2-c99": ".bin", "brotli-q11": ".br", "zstd-19": ".zst"}


def codec(label, directory):
    return NativeContext() if label == "ctx2-c99" else (
        Brotli(directory) if label == "brotli-q11" else Zstd(directory))


def decode(engine, label, blob, size):
    return engine.decompress(blob) if label == "ctx2-c99" else engine.decompress(blob, size)


def archive_path(name, label):
    return OUT/"archives"/(name+"."+label+EXTENSIONS[label])


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def pe_machine(path):
    with Path(path).open("rb") as f:
        if f.read(2) != b"MZ":
            raise ValueError(f"not a Windows executable: {path}")
        f.seek(60)
        offset = struct.unpack("<I", f.read(4))[0]
        f.seek(offset)
        if f.read(4) != b"PE\0\0":
            raise ValueError("invalid PE signature")
        return struct.unpack("<H", f.read(2))[0]


def memory():
    if os.name != "nt":
        raise RuntimeError("this measurement harness uses Windows peak working set")

    class Counters(ctypes.Structure):
        _fields_ = [("cb", ctypes.c_uint32), ("PageFaultCount", ctypes.c_uint32)]
        _fields_ += [(name, ctypes.c_size_t) for name in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
            "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage",
            "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage",
            "PrivateUsage")]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    kernel.GetCurrentProcess.restype = ctypes.c_void_p
    psapi.GetProcessMemoryInfo.argtypes = [ctypes.c_void_p, ctypes.POINTER(Counters),
                                         ctypes.c_uint32]
    psapi.GetProcessMemoryInfo.restype = ctypes.c_int
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not psapi.GetProcessMemoryInfo(kernel.GetCurrentProcess(), ctypes.byref(counters),
                                      counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return {"peak_working_set_bytes": counters.PeakWorkingSetSize,
            "working_set_bytes": counters.WorkingSetSize,
            "private_bytes": counters.PrivateUsage}


def worker(args):
    data = (CORPUS/"corpus"/args.file).read_bytes()
    blob = archive_path(args.file, args.codec).read_bytes()
    engine = codec(args.codec, args.baseline_dir)
    operation = ((lambda: engine.compress(data)) if args.direction == "encode" else
                 (lambda: decode(engine, args.codec, blob, len(data))))
    expected = blob if args.direction == "encode" else data
    before = memory()
    start = time.perf_counter()
    result = operation()
    warmup = time.perf_counter()-start
    if result != expected:
        raise AssertionError("warm-up output differs from retained bytes")
    batch = min(1000, max(1, int(0.06/max(warmup, 1e-9))))
    samples = []
    for _ in range(args.repeat):
        start = time.perf_counter()
        for _ in range(batch):
            result = operation()
        samples.append((time.perf_counter()-start)/batch)
        if result != expected:
            raise AssertionError("timed output differs from retained bytes")
    after = memory()
    print(json.dumps({"file": args.file, "codec": args.codec, "direction": args.direction,
                      "batch": batch, "samples_seconds": samples,
                      "median_seconds": statistics.median(samples),
                      "input_bytes": len(data), "memory_before": before, "memory_after": after,
                      "mb_per_second": len(data)/statistics.median(samples)/1e6}))


def prepare(directory):
    verify_freeze("v2", "held-out")
    manifest = json.loads((CORPUS/"manifest.json").read_text())["inputs"]
    engines = {label: codec(label, directory) for label in CODECS}
    records = []
    for row in manifest:
        source = CORPUS/"corpus"/row["file"]
        if sha(source) != row["sha256"]:
            raise ValueError("frozen input digest differs")
        data = source.read_bytes()
        for label, engine in engines.items():
            path = archive_path(row["file"], label)
            blob = engine.compress(data)
            if label == "ctx2-c99":
                reference = CORPUS/"archives"/(row["file"]+".v2.bin")
            else:
                reference = CORPUS/"baselines"/(
                    row["file"]+"."+label+EXTENSIONS[label])
            if blob != reference.read_bytes():
                raise AssertionError(f"API/CLI or frozen archive mismatch: {row['file']} {label}")
            save(path, blob)
            stored = path.read_bytes()
            if decode(engine, label, stored, len(data)) != data:
                raise AssertionError("on-disk round trip failed")
            records.append({**row, "codec": label, "archive_bytes": path.stat().st_size,
                            "archive_sha256": sha(path), "reference_identical": True,
                            "archive": str(path.relative_to(OUT))})
    save_json(OUT/"archive-verification.json", records)
    return records


def run(args):
    directory = baseline_directory(args.baseline_dir)
    binaries = {"python": Path(sys.executable),
                "ctx2-c99": OUT/"bin"/"context_native.dll",
                "brotli-q11": directory/"libbrotlienc.dll",
                "brotli-decoder": directory/"libbrotlidec.dll",
                "zstd-19": directory/"libzstd.dll"}
    machines = {name: pe_machine(path) for name, path in binaries.items()}
    if len(set(machines.values())) != 1:
        raise RuntimeError(f"mixed-architecture speed comparison forbidden: {machines}")
    records = prepare(directory)
    if args.prepare_only:
        print(f"Verified and persisted {len(records)} exact native/CLI archives.")
        return
    fingerprint = {name: sha(path) for name, path in binaries.items()}
    fingerprint["context_native.c"] = sha(ROOT/"context_native.c")
    fingerprint["native_context.py"] = sha(ROOT/"native_context.py")
    fingerprint["native_baselines.py"] = sha(ROOT/"native_baselines.py")
    fingerprint["benchmark_native.py"] = sha(Path(__file__))
    save_json(OUT/"measurement-freeze.json", {
        "sha256": fingerprint, "machines": machines,
        "python": platform.python_version(), "platform": platform.platform(),
        "brotli_version_integer": Brotli(directory).version, "zstd_version": Zstd(directory).version,
        "repeats": args.repeat, "batch_target_seconds": 0.06, "job_shuffle_seed": 2801,
        "speed_unit": "1 MB = 1000000 uncompressed bytes",
        "ram_unit": "1 MB = 1000000 bytes; total fresh-process peak working set",
        "included": "allocation, codec setup, CRC/checksum if in format, ctypes and result copy",
        "excluded": "interpreter startup, imports, file I/O, post-timing equality checks",
    })
    jobs = [(row, direction) for row in records for direction in ("encode", "decode")]
    random.Random(2801).shuffle(jobs)
    results = {}
    for row, direction in jobs:
        destination = OUT/"measurements"/(row["file"]+"."+row["codec"]+"."+direction+".json")
        if destination.exists():
            result = json.loads(destination.read_text())
        else:
            command = [sys.executable, str(Path(__file__).resolve()), "--worker",
                       "--file", row["file"], "--codec", row["codec"], "--direction", direction,
                       "--repeat", str(args.repeat), "--baseline-dir", str(directory)]
            completed = subprocess.run(command, cwd=ROOT, capture_output=True, text=True, check=True)
            result = json.loads(completed.stdout)
            save_json(destination, result)
        results[(row["file"], row["codec"], direction)] = result
        print(f"{row['file']} {row['codec']} {direction} "
              f"{result['mb_per_second']:.2f} MB/s", flush=True)
    rows = []
    for row in records:
        enc = results[row["file"], row["codec"], "encode"]
        dec = results[row["file"], row["codec"], "decode"]
        encode_peak = enc["memory_after"]["peak_working_set_bytes"]
        decode_peak = dec["memory_after"]["peak_working_set_bytes"]
        rows.append({"file": row["file"], "role": row["role"], "family": row["family"],
                     "codec": row["codec"], "input_bytes": row["bytes"],
                     "archive_bytes": row["archive_bytes"],
                     "bpc": round(8*row["archive_bytes"]/row["bytes"], 5),
                     "peak_ram_mb": round(max(encode_peak, decode_peak)/1e6, 3),
                     "encode_peak_ram_mb": round(encode_peak/1e6, 3),
                     "decode_peak_ram_mb": round(decode_peak/1e6, 3),
                     "encode_mb_s": round(enc["mb_per_second"], 3),
                     "decode_mb_s": round(dec["mb_per_second"], 3),
                     "encode_ms": round(enc["median_seconds"]*1000, 4),
                     "decode_ms": round(dec["median_seconds"]*1000, 4)})
    text = io.StringIO(newline="")
    writer = csv.DictWriter(text, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    save(OUT/"scoreboard.csv", text.getvalue().encode())
    save_json(OUT/"scoreboard.json", rows)
    print("Saved full 51-row scoreboard.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--baseline-dir", type=Path)
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--prepare-only", action="store_true")
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--file")
    parser.add_argument("--codec", choices=CODECS)
    parser.add_argument("--direction", choices=("encode", "decode"))
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    if args.worker and not all((args.file, args.codec, args.direction)):
        parser.error("worker requires file, codec and direction")
    worker(args) if args.worker else run(args)


if __name__ == "__main__":
    main()
