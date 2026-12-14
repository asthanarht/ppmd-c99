"""On-disk, split-enforced context benchmark. Requires Brotli and Zstd CLIs.

python benchmark_contexts.py freeze-v1
python benchmark_contexts.py run --version v1 --split development
python benchmark_contexts.py run --version v2 --split held-out
python benchmark_contexts.py scoreboard

XZ/LZMA2 baseline: Python liblzma, preset=9, FORMAT_XZ, CRC64.
"""
import argparse
import csv
import hashlib
import importlib
import io
import json
import lzma
import platform
import shutil
import statistics
import subprocess
import time
from pathlib import Path

ROOT = Path("context-benchmark")


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"refusing to overwrite differing artifact: {path}")
    else:
        with path.open("xb") as f:
            f.write(data)


def save_json(path, data):
    save(path, json.dumps(data, indent=2, sort_keys=True).encode()+b"\n")


def baselines(row):
    source = ROOT/"corpus"/row["file"]
    directory = ROOT/"baselines"
    meta = directory/(row["file"]+".json")
    if meta.exists():
        record = json.loads(meta.read_text())
        if record["source_sha256"] != row["sha256"]:
            raise ValueError("baseline/input mismatch")
        for item in record["archives"]:
            path = ROOT/item["path"]
            if sha(path) != item["sha256"] or path.stat().st_size != item["bytes"]:
                raise ValueError("baseline archive changed")
        return record
    data = source.read_bytes()
    brotli, zstd = shutil.which("brotli"), shutil.which("zstd")
    if not zstd and (ROOT/"tools"/"zstd.exe").is_file():
        zstd = str((ROOT/"tools"/"zstd.exe").resolve())
    if not brotli or not zstd:
        raise RuntimeError("Brotli and Zstd CLIs required")
    archives = []
    for label, exe, options, extension in (
        ("brotli-q11", brotli, ["-q", "11"], ".br"),
        ("zstd-19", zstd, ["-19", "-q"], ".zst"),
    ):
        encoded = subprocess.run([exe, *options, "-c", str(source)],
                                 capture_output=True, check=True).stdout
        decoded = subprocess.run([exe, "-d", "-c"], input=encoded,
                                 capture_output=True, check=True).stdout
        if data != decoded:
            raise AssertionError(f"{label} round-trip failed")
        path = directory/(source.name+"."+label+extension)
        save(path, encoded)
        archives.append({"codec": label, "path": str(path.relative_to(ROOT)),
                         "bytes": path.stat().st_size, "sha256": sha(path),
                         "version": subprocess.check_output([exe, "--version"]).decode().strip()})
    encoded = lzma.compress(data, format=lzma.FORMAT_XZ, check=lzma.CHECK_CRC64, preset=9)
    if lzma.decompress(encoded) != data:
        raise AssertionError("XZ9 round-trip failed")
    path = directory/(source.name+".xz-9.xz")
    save(path, encoded)
    archives.append({"codec": "xz-9", "path": str(path.relative_to(ROOT)),
                     "bytes": path.stat().st_size, "sha256": sha(path),
                     "version": "Python "+platform.python_version()+" liblzma; XZ preset 9 CRC64"})
    record = {"source_sha256": row["sha256"], "archives": archives}
    save_json(meta, record)
    return record


def verify_freeze(version, split):
    baseline = json.loads((ROOT/"v1-freeze.json").read_text())
    if baseline["codec_sha256"] != sha(Path("context_v1.py")):
        raise ValueError("v1-context changed after freeze")
    if baseline["manifest_sha256"] != sha(ROOT/"manifest.json"):
        raise ValueError("corpus split changed after freeze")
    if version == "v2" or split == "held-out":
        frozen = json.loads((ROOT/"v2-freeze.json").read_text())
        if frozen["codec_sha256"] != sha(Path("context_v2.py")):
            raise ValueError("v2-context changed after freeze")


def measure(row, version, repeats):
    codec = importlib.import_module("context_"+version)
    source = ROOT/"corpus"/row["file"]
    if sha(source) != row["sha256"]:
        raise ValueError("corpus digest mismatch")
    existing = ROOT/"results"/(row["file"]+"."+version+".json")
    if existing.exists():
        result = json.loads(existing.read_text())
        path = ROOT/result["archive"]
        if result["source_sha256"] != row["sha256"] or sha(path) != result["archive_sha256"]:
            raise ValueError("existing experiment artifact changed")
        return result
    reference = baselines(row)
    data = source.read_bytes()
    start = time.perf_counter()
    blob = codec.compress(data)
    encode_ms = 1000*(time.perf_counter()-start)
    path = ROOT/"archives"/(row["file"]+"."+version+".bin")
    save(path, blob)
    stored = path.read_bytes()
    samples = []
    for _ in range(repeats):
        start = time.perf_counter()
        decoded = codec.decompress(stored)
        samples.append(1000*(time.perf_counter()-start))
        assert data == decoded, "context codec round-trip mismatch"
    record = {
        **row, "version": version, "source_sha256": row["sha256"],
        "archive": str(path.relative_to(ROOT)), "archive_sha256": sha(path),
        "archive_bytes": path.stat().st_size, "encode_ms": round(encode_ms, 3),
        "decode_ms_median": round(statistics.median(samples), 3),
        "decode_ms_samples": samples, "roundtrip": True,
        "baselines": {a["codec"]: a["bytes"] for a in reference["archives"]},
    }
    save_json(existing, record)
    return record


def scoreboard():
    rows = []
    for row in json.loads((ROOT/"manifest.json").read_text())["inputs"]:
        if sha(ROOT/"corpus"/row["file"]) != row["sha256"]:
            raise ValueError("scoreboard input digest mismatch")
        records = []
        for version in ("v1", "v2"):
            path = ROOT/"results"/(row["file"]+"."+version+".json")
            records.append(json.loads(path.read_text()) if path.exists() else None)
        if records[0] is None:
            continue
        references = json.loads((ROOT/"baselines"/(row["file"]+".json")).read_text())
        if references["source_sha256"] != row["sha256"]:
            raise ValueError("scoreboard baseline/input mismatch")
        sizes = {}
        for item in references["archives"]:
            path = ROOT/item["path"]
            if sha(path) != item["sha256"]:
                raise ValueError("baseline archive digest mismatch")
            sizes[item["codec"]] = path.stat().st_size
        for label, record in zip(("v1", "v2"), records):
            if record:
                if record["source_sha256"] != row["sha256"]:
                    raise ValueError("scoreboard context/input mismatch")
                path = ROOT/record["archive"]
                if sha(path) != record["archive_sha256"]:
                    raise ValueError("context archive digest mismatch")
                sizes[label] = path.stat().st_size
        rows.append({
            "role": row["role"], "family": row["family"], "file": row["file"],
            "input_bytes": (ROOT/"corpus"/row["file"]).stat().st_size,
            "v1_bytes": sizes["v1"], "v2_bytes": sizes.get("v2", ""),
            "brotli_q11_bytes": sizes["brotli-q11"], "zstd_19_bytes": sizes["zstd-19"],
            "xz_9_bytes": sizes["xz-9"],
            "v1_decode_ms": records[0]["decode_ms_median"],
            "v2_decode_ms": records[1]["decode_ms_median"] if records[1] else "",
        })
    text = io.StringIO(newline="")
    writer = csv.DictWriter(text, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    out = ROOT/("scoreboard-final.csv" if all(r["v2_bytes"] != "" for r in rows) else "scoreboard-v1.csv")
    save(out, text.getvalue().encode())
    print(text.getvalue(), end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("freeze-v1", "run", "scoreboard"))
    parser.add_argument("--version", choices=("v1", "v2"), default="v1")
    parser.add_argument("--split", choices=("development", "held-out"), default="development")
    parser.add_argument("--repeat", type=int, default=3)
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    if args.command == "freeze-v1":
        save_json(ROOT/"v1-freeze.json", {
            "name": "v1-context", "codec_sha256": sha(Path("context_v1.py")),
            "manifest_sha256": sha(ROOT/"manifest.json"),
            "order": 4, "alphabet": 256, "rescale": 32768, "max_contexts": 262144,
            "grammar": False, "raw_fallback": False,
            "legacy_compatibility": "GCX1 rule_limit=0/order=4 payload identical; only magic differs",
        })
    elif args.command == "scoreboard":
        scoreboard()
    else:
        verify_freeze(args.version, args.split)
        for row in json.loads((ROOT/"manifest.json").read_text())["inputs"]:
            if row["role"] == args.split:
                result = measure(row, args.version, args.repeat)
                print(json.dumps({k: result[k] for k in (
                    "file", "version", "archive_bytes", "decode_ms_median", "baselines")}),
                    flush=True)


if __name__ == "__main__":
    main()
