"""Preregistered disk-size and native-throughput experiment; no codec tuning."""
import argparse
import csv
import datetime
import hashlib
import io
import json
import lzma
import os
import platform
import random
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

import context_v1
from benchmark_contexts import save, save_json
from benchmark_native import memory, pe_machine
from fetch_prose_corpus import protocol
from native_v1 import NativeV1

ROOT = Path(__file__).parent
OUT = ROOT/"prose-benchmark"
EXTENSIONS = {"v1": ".bin", "brotli": ".br", "zstd": ".zst", "xz": ".xz"}
FROZEN_FILES = ("context_v1.py", "context_v1_native.c", "context_v1_cli.c",
                "native_v1.py", "native_context.py", "benchmark_prose.py",
                "fetch_prose_corpus.py", "prose_statistics.py", "analyze_prose.py",
                "benchmark_contexts.py", "benchmark_native.py", "native_baselines.py",
                "prose-benchmark/bin/context_v1.dll", "prose-benchmark/bin/ctx1.exe",
                "prose-benchmark/bin/ctx1.x64.exe")


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def archive(row, label):
    return OUT/"archives"/(row["id"]+"."+label+EXTENSIONS[label])


def sources():
    p = protocol()
    freeze = json.loads((OUT/"corpus-freeze.json").read_text())
    if sha(OUT/"corpus-manifest.json") != freeze["manifest_sha256"]:
        raise ValueError("frozen corpus manifest changed")
    rows = json.loads((OUT/"corpus-manifest.json").read_text())
    if len(rows) != p["planned_documents"]:
        raise ValueError("incomplete preregistered corpus")
    for row in rows:
        path = OUT/"corpus"/row["file"]
        if sha(path) != row["sha256"] or path.stat().st_size != row["bytes"]:
            raise ValueError("frozen sample changed")
    return rows


def tools(args):
    paths = {
        "brotli": args.brotli or shutil.which("brotli"),
        "zstd": args.zstd or shutil.which("zstd") or ROOT/"context-benchmark"/"tools"/"zstd.exe",
        "xz": args.xz or shutil.which("xz") or OUT/"tools"/"xz-5.8.5"/"bin_x86-64"/"xz.exe",
    }
    for name, value in paths.items():
        if not value or not Path(value).is_file():
            raise RuntimeError(f"missing {name} CLI; supply --{name}")
    return {name: str(Path(value).resolve()) for name, value in paths.items()}


def freeze(args):
    sources()
    paths = tools(args)
    if pe_machine(sys.executable) != pe_machine(OUT/"bin"/"context_v1.dll"):
        raise ValueError("timed interpreter and native codec architectures differ")
    data = {
        "source_sha256": {name: sha(ROOT/Path(name)) for name in FROZEN_FILES},
        "baseline_sha256": {name: sha(path) for name, path in paths.items()},
        "baseline_versions": {name: subprocess.check_output([path, "--version"]).decode().strip()
                              for name, path in paths.items()},
        "baseline_machines": {name: pe_machine(path) for name, path in paths.items()},
        "timed_machine": pe_machine(OUT/"bin"/"context_v1.dll"),
        "python": platform.python_version(),
        "platform": platform.platform(),
        "note": "Baseline CLIs measure archive sizes only; no emulated CLI timing is reported.",
    }
    existing = OUT/"implementation-freeze.json"
    if existing.exists():
        old = json.loads(existing.read_text())
        if {k: v for k, v in old.items() if k != "frozen_at_utc"} != data:
            raise ValueError("implementation or tools changed after measurement freeze")
    else:
        data["frozen_at_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
        save_json(existing, data)
    return paths


def measure_archives(rows, paths):
    native = NativeV1()
    for row in rows:
        record_path = OUT/"results"/(row["id"]+".json")
        if record_path.exists():
            record = json.loads(record_path.read_text())
            for label, item in record["archives"].items():
                if sha(archive(row, label)) != item["sha256"]:
                    raise ValueError("retained archive changed")
            continue
        path = OUT/"corpus"/row["file"]
        original = path.read_bytes()
        expected = context_v1.compress(original)
        if native.compress(original) != expected:
            raise AssertionError("C/Python encoding differs")
        output = archive(row, "v1")
        output.parent.mkdir(parents=True, exist_ok=True)
        if not output.exists():
            subprocess.run([str(OUT/"bin"/"ctx1.exe"), "compress", str(path), str(output)],
                           capture_output=True, check=True)
        stored = output.read_bytes()
        if stored != expected or context_v1.decompress(stored) != original:
            raise AssertionError("standalone binary / Python archive mismatch")
        if native.decompress(stored) != original:
            raise AssertionError("native round trip differs")
        references = {
            "brotli": ["-q", "11", "-c", str(path)],
            "zstd": ["-19", "-q", "-c", str(path)],
            "xz": ["-9", "--threads=1", "--check=crc64", "-c", str(path)],
        }
        for label, arguments in references.items():
            blob = subprocess.check_output([paths[label], *arguments])
            save(archive(row, label), blob)
            if label == "xz":
                restored = lzma.decompress(archive(row, label).read_bytes())
            else:
                restored = subprocess.run([paths[label], "-d", "-c"],
                    input=archive(row, label).read_bytes(), capture_output=True, check=True).stdout
            if restored != original:
                raise AssertionError(f"{label} round trip differs")
        record = {**row, "python_native_bit_identical": True,
                  "archives": {label: {"bytes": archive(row, label).stat().st_size,
                                       "sha256": sha(archive(row, label))}
                               for label in EXTENSIONS}}
        save_json(record_path, record)
        print(row["id"]+" "+json.dumps({k: v["bytes"] for k, v in record["archives"].items()}),
              flush=True)


def worker(args):
    data = (OUT/"corpus"/(args.document+".txt")).read_bytes()
    blob = archive({"id": args.document}, "v1").read_bytes()
    native = NativeV1()
    operation = (lambda: native.compress(data)) if args.direction == "encode" else (
        lambda: native.decompress(blob))
    expected = blob if args.direction == "encode" else data
    before = memory()
    start = time.perf_counter()
    result = operation()
    elapsed = time.perf_counter()-start
    if result != expected:
        raise AssertionError("warm-up mismatch")
    batch = min(1000, max(1, int(0.06/max(elapsed, 1e-9))))
    times = []
    for _ in range(5):
        start = time.perf_counter()
        for _ in range(batch):
            result = operation()
        times.append((time.perf_counter()-start)/batch)
        if result != expected:
            raise AssertionError("timed output differs")
    print(json.dumps({"id": args.document, "direction": args.direction,
                     "samples_seconds": times, "median_seconds": statistics.median(times),
                     "batch": batch, "mb_s": len(data)/statistics.median(times)/1e6,
                     "memory_before": before, "memory_after": memory()}))


def timing(rows):
    jobs = [(row, direction) for row in rows for direction in ("encode", "decode")]
    random.Random(42173).shuffle(jobs)
    for row, direction in jobs:
        destination = OUT/"measurements"/(row["id"]+"."+direction+".json")
        if destination.exists():
            continue
        result = subprocess.run(
            [sys.executable, str(Path(__file__).resolve()), "--worker",
             "--document", row["id"], "--direction", direction],
            cwd=ROOT, capture_output=True, text=True, check=True)
        save_json(destination, json.loads(result.stdout))
    output = []
    for row in rows:
        record = json.loads((OUT/"results"/(row["id"]+".json")).read_text())
        enc = json.loads((OUT/"measurements"/(row["id"]+".encode.json")).read_text())
        dec = json.loads((OUT/"measurements"/(row["id"]+".decode.json")).read_text())
        output.append({"id": row["id"], "title": row["title"], "language": row["language"],
                       "group": row["group"], "era": row["era"], "input_bytes": row["bytes"],
                       **{label+"_bytes": item["bytes"] for label, item in record["archives"].items()},
                       "v1_bpc": 8*record["archives"]["v1"]["bytes"]/row["bytes"],
                       "native_encode_mb_s": enc["mb_s"], "native_decode_mb_s": dec["mb_s"],
                       "encode_peak_ram_mb": enc["memory_after"]["peak_working_set_bytes"]/1e6,
                       "decode_peak_ram_mb": dec["memory_after"]["peak_working_set_bytes"]/1e6,
                       "python_native_bit_identical": True})
    text = io.StringIO(newline="")
    writer = csv.DictWriter(text, fieldnames=list(output[0]))
    writer.writeheader()
    writer.writerows(output)
    save(OUT/"scoreboard.csv", text.getvalue().encode())
    save_json(OUT/"scoreboard.json", output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for label in ("brotli", "zstd", "xz"):
        parser.add_argument("--"+label, type=Path)
    parser.add_argument("--freeze-only", action="store_true")
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--document")
    parser.add_argument("--direction", choices=("encode", "decode"))
    args = parser.parse_args()
    if args.worker:
        if not args.document or not args.direction:
            parser.error("worker requires document and direction")
        worker(args)
        return
    paths = freeze(args)
    if args.freeze_only:
        print("Implementation and measurement plan frozen before held-out compression.")
        return
    rows = sources()
    measure_archives(rows, paths)
    timing(rows)
    print("All 22 work-level comparisons and native timing records persisted.")


if __name__ == "__main__":
    main()
