"""Native, end-to-end file benchmarks; retain physical archives and every trial."""
import argparse
import csv
import ctypes
import datetime
import hashlib
import json
import os
import platform
import random
import shutil
import statistics
import subprocess
import time
from pathlib import Path
from ctypes import wintypes

from prepare_framed_corpus import OUT, ROOT, save, save_json, stage

VARIANTS = ("ctx1f-t1", "ctx1f-t12", "brotli-q11", "zstd-19-t1", "zstd-19-t12")
EXT = {v: (".bin" if v.startswith("ctx") else ".br" if v.startswith("brotli") else ".zst")
       for v in VARIANTS}


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def machine(path):
    with path.open("rb") as f:
        if f.read(2) != b"MZ":
            raise ValueError(f"not PE: {path}")
        f.seek(60)
        offset = int.from_bytes(f.read(4), "little")
        f.seek(offset)
        if f.read(4) != b"PE\0\0":
            raise ValueError("invalid PE")
        return int.from_bytes(f.read(2), "little")


def measure(command):
    class Counters(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("faults", wintypes.DWORD)]
        _fields_ += [(name, ctypes.c_size_t) for name in
                    ("peak", "working", "pp", "p", "pn", "n", "pf", "ppf")]
    api = ctypes.WinDLL("psapi", use_last_error=True)
    api.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
    api.GetProcessMemoryInfo.restype = wintypes.BOOL
    before = time.perf_counter()
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        stdout, stderr = process.communicate(timeout=1800)
    except subprocess.TimeoutExpired:
        process.kill()
        stdout, stderr = process.communicate()
        stage("measurement", "failed", command=command, error="1800-second timeout",
              stderr=stderr.decode(errors="replace"))
        raise
    elapsed = time.perf_counter() - before
    counters = Counters()
    counters.cb = ctypes.sizeof(counters)
    if not api.GetProcessMemoryInfo(int(process._handle), ctypes.byref(counters), counters.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    if process.returncode:
        stage("measurement", "failed", command=command, exit_code=process.returncode,
              stderr=stderr.decode(errors="replace"))
        raise RuntimeError(f"{command}: {stderr.decode(errors='replace')}")
    if not counters.peak:
        raise RuntimeError("lifetime peak working set unavailable")
    return {"command": command, "wall_seconds": elapsed, "peak_working_set_bytes": counters.peak,
            "stdout": stdout.decode(errors="replace"), "stderr": stderr.decode(errors="replace")}


def tools():
    brotli = shutil.which("brotli")
    if not brotli:
        raise RuntimeError("native Brotli CLI missing")
    return {"ctx1f": OUT / "bin" / "ctx1f.exe", "brotli": Path(brotli),
            "zstd-driver": OUT / "bin" / "zstd-native.exe",
            "zstd-library": Path(brotli).parent / "libzstd.dll",
            "brotli-library": Path(brotli).parent / "libbrotlienc.dll",
            "brotli-decoder": Path(brotli).parent / "libbrotlidec.dll",
            "brotli-common": Path(brotli).parent / "libbrotlicommon.dll"}


def command(label, direction, source, output, binaries):
    if label.startswith("ctx"):
        return [str(binaries["ctx1f"]), direction, "--threads", label.rsplit("t", 1)[1],
                str(source), str(output)]
    if label.startswith("brotli"):
        flags = ["-q", "11"] if direction == "encode" else ["-d"]
        return [str(binaries["brotli"]), *flags, "-o", str(output), str(source)]
    workers = label.rsplit("t", 1)[1] if direction == "encode" else "1"
    return [str(binaries["zstd-driver"]), str(binaries["zstd-library"]),
            direction, workers, str(source), str(output)]


def freeze(args, manifest, binaries):
    machines = {name: machine(path) for name, path in binaries.items()}
    if set(machines.values()) != {0xAA64}:
        raise RuntimeError(f"native ARM64 only: {machines}")
    files = ("context_v1_native.c", "context_v1_framed.c", "zstd_native_cli.c",
             "benchmark_framed.py", "prepare_framed_corpus.py", "framed_spec.md")
    record = {
        "sha256": {name: sha(ROOT / name) for name in files},
        "binary_sha256": {name: sha(path) for name, path in binaries.items()},
        "machines": machines, "platform": platform.platform(),
        "logical_cpu_count": os.cpu_count(), "repetitions": args.repeats,
        "chunk_bytes": 131072, "variants": VARIANTS,
        "corpus_manifest_sha256": sha(OUT / "corpus-manifest.json"),
        "method": "Each trial is a fresh native CLI process; wall time includes process startup, allocation, I/O, checksums, and thread joins. SHA256/round-trip comparisons occur outside timing.",
        "memory": "GetProcessMemoryInfo after exit, before closing process handle: lifetime PeakWorkingSetSize of native child; no Python host.",
        "units": "MB=1,000,000 bytes. Ratio=original_bytes/archive_bytes.",
        "caching": "Normal filesystem cache; no cache flush, CPU affinity or clock control. First and subsequent trials all retained.",
        "order_seed": 18473, "interpretation": "Engineering scale test; corpus overlaps earlier study and individual books, no new p-value or pooled independent units."
    }
    save_json(OUT / "measurement-freeze.json", record)
    for row in manifest:
        if sha(OUT / "corpus" / row["file"]) != row["sha256"]:
            raise ValueError("corpus hash mismatch")


def scoreboard(manifest, repeats):
    rows = []
    for row in manifest:
        for variant in VARIANTS:
            path = OUT / "results" / (row["file"] + "." + variant + ".json")
            if not path.exists():
                continue
            result = json.loads(path.read_text())
            enc = [trial["encode"] for trial in result["trials"]]
            dec = [trial["decode"] for trial in result["trials"]]
            if len(enc) != repeats:
                raise ValueError("trial count mismatch")
            record = {"file": row["file"], "codec": variant, "input_bytes": row["bytes"],
                      "archive_bytes": result["archive_bytes"],
                      "original_over_archive": row["bytes"] / result["archive_bytes"],
                      "archive_percent": 100 * result["archive_bytes"] / row["bytes"],
                      "bpc": 8 * result["archive_bytes"] / row["bytes"],
                      "encode_MB_s": row["bytes"] / statistics.median(r["wall_seconds"] for r in enc) / 1e6,
                      "decode_MB_s": row["bytes"] / statistics.median(r["wall_seconds"] for r in dec) / 1e6,
                      "encode_peak_MB": max(r["peak_working_set_bytes"] for r in enc) / 1e6,
                      "decode_peak_MB": max(r["peak_working_set_bytes"] for r in dec) / 1e6,
                      "repetitions": repeats, "archive_sha256": result["archive_sha256"],
                      "round_trip": True}
            rows.append(record)
    # These are derived views; raw trial records and archives are immutable.
    (OUT / "scoreboard.json").write_text(json.dumps(rows, indent=2) + "\n")
    if rows:
        with (OUT / "scoreboard.csv").open("w", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=rows[0])
            writer.writeheader()
            writer.writerows(rows)
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--freeze-only", action="store_true")
    parser.add_argument("--summarize", action="store_true")
    args = parser.parse_args()
    if args.repeats < 1:
        parser.error("repeats must be positive")
    manifest = json.loads((OUT / "corpus-manifest.json").read_text())
    if args.summarize:
        print(json.dumps(scoreboard(manifest, args.repeats), indent=2))
        return
    binaries = tools()
    freeze(args, manifest, binaries)
    if args.freeze_only:
        stage("benchmark-freeze", "done")
        return
    jobs = [(row, variant) for row in manifest for variant in VARIANTS]
    random.Random(18473).shuffle(jobs)
    for row, variant in jobs:
        key = row["file"] + "." + variant
        record_path = OUT / "results" / (key + ".json")
        source = OUT / "corpus" / row["file"]
        archive = OUT / "archives" / (key + EXT[variant])
        if record_path.exists():
            record = json.loads(record_path.read_text())
            if sha(archive) != record["archive_sha256"]:
                raise ValueError("retained archive changed")
            continue
        trials = []
        for iteration in range(args.repeats):
            trial_path = OUT / "trials" / f"{key}.{iteration}.json"
            if trial_path.exists():
                trials.append(json.loads(trial_path.read_text()))
                continue
            encoded = OUT / "tmp" / (key + f".{iteration}.encoded")
            decoded = OUT / "tmp" / (key + f".{iteration}.decoded")
            enc = measure(command(variant, "encode", source, encoded, binaries))
            stored_hash = sha(encoded)
            if archive.exists():
                if sha(archive) != stored_hash:
                    raise ValueError("repeated encoding changed archive bytes")
            else:
                save(archive, encoded.read_bytes())
            dec = measure(command(variant, "decode", archive, decoded, binaries))
            if decoded.stat().st_size != row["bytes"] or sha(decoded) != row["sha256"]:
                raise ValueError("full-file round trip failed")
            trial = {"iteration": iteration, "encode": enc, "decode": dec,
                     "archive_bytes": archive.stat().st_size, "archive_sha256": stored_hash,
                     "restored_sha256": sha(decoded),
                     "utc": datetime.datetime.now(datetime.timezone.utc).isoformat()}
            save_json(trial_path, trial)
            encoded.unlink()
            decoded.unlink()
            trials.append(trial)
            stage("measurement-trial", "done", file=row["file"], codec=variant, iteration=iteration,
                  archive_bytes=archive.stat().st_size,
                  encode_MB_s=row["bytes"] / enc["wall_seconds"] / 1e6,
                  decode_MB_s=row["bytes"] / dec["wall_seconds"] / 1e6)
            print(f"{key} trial={iteration + 1} bytes={archive.stat().st_size} "
                  f"enc={row['bytes']/enc['wall_seconds']/1e6:.3f} "
                  f"dec={row['bytes']/dec['wall_seconds']/1e6:.3f} MB/s", flush=True)
        save_json(record_path, {"file": row["file"], "codec": variant, "trials": trials,
                               "archive_bytes": archive.stat().st_size, "archive_sha256": sha(archive)})
        scoreboard(manifest, args.repeats)
    rows = scoreboard(manifest, args.repeats)
    if len(rows) != len(manifest) * len(VARIANTS):
        raise ValueError("incomplete scoreboard")
    for row in manifest:
        one = OUT / "archives" / (row["file"] + ".ctx1f-t1.bin")
        many = OUT / "archives" / (row["file"] + ".ctx1f-t12.bin")
        if sha(one) != sha(many):
            raise ValueError("worker count changed framed output")
    stage("benchmark", "done", rows=len(rows), trials=len(rows) * args.repeats)
    print(f"Completed {len(rows)} rows; {len(rows)*args.repeats} verified encode/decode trials.")


if __name__ == "__main__":
    main()
