"""Reproducible on-disk baselines and development-only selection for GCX1.

python benchmark_texts.py dev --root grammar-benchmark
python benchmark_texts.py test --root grammar-benchmark
python benchmark_texts.py scoreboard --root grammar-benchmark

Requires brotli CLI and zstd CLI (PATH or ROOT/tools/zstd.exe).
Corpus inputs must already be in ROOT. No network or data downloads.
"""
import argparse
import csv
import hashlib
import io
import json
import shutil
import statistics
import subprocess
import time
from pathlib import Path

import grammar_context as gc

DEVELOPMENT = "asyoulik.txt"
HELD_OUT = "plrabn12.txt"
CANDIDATES = [(r, h) for r in (16, 64, 128) for h in (4, 5)]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_new_or_identical(path, data):
    if path.exists():
        if path.read_bytes() != data:
            raise ValueError(f"refusing to overwrite differing artifact: {path}")
    else:
        with path.open("xb") as f:
            f.write(data)


def zstd_frame(data, root, source):
    exe = shutil.which("zstd")
    if not exe and (root/"tools"/"zstd.exe").is_file():
        exe = str((root/"tools"/"zstd.exe").resolve())
    if not exe:
        raise RuntimeError("zstd CLI is required (PATH or ROOT/tools/zstd.exe)")
    encoded = subprocess.run([exe, "-19", "-q", "-c", str(source)],
                             capture_output=True, check=True).stdout
    decoded = subprocess.run([exe, "-d", "-q", "-c"], input=encoded,
                             capture_output=True, check=True).stdout
    if decoded != data:
        raise AssertionError("zstd baseline failed round trip")
    version = subprocess.check_output([exe, "--version"]).decode().strip()
    return encoded, version+"; CLI -19 -q -c <source>"


def baselines(root, name):
    src = root/name
    data = src.read_bytes()
    folder = root/"baselines"
    folder.mkdir(exist_ok=True)
    if not shutil.which("brotli"):
        raise RuntimeError("brotli CLI is required")
    br = subprocess.run(["brotli", "-q", "11", "-c", str(src)],
                        capture_output=True, check=True).stdout
    if subprocess.run(["brotli", "-d", "-c"], input=br,
                      capture_output=True, check=True).stdout != data:
        raise AssertionError("brotli baseline failed round trip")
    zs, zv = zstd_frame(data, root, src)
    files = [folder/(name+".brotli-q11.br"), folder/(name+".zstd-19.zst")]
    for path, payload in zip(files, (br, zs)):
        write_new_or_identical(path, payload)
    meta = {
        "source": name, "source_bytes": src.stat().st_size, "source_sha256": digest(src),
        "brotli_version": subprocess.check_output(["brotli", "--version"]).decode().strip(),
        "brotli_args": ["-q", "11", "-c", "<source>"], "zstd_version_and_settings": zv,
        "files": [{"path": str(p), "bytes": p.stat().st_size, "sha256": digest(p)} for p in files],
    }
    write_new_or_identical(folder/(name+".json"),
                           json.dumps(meta, indent=2, sort_keys=True).encode()+b"\n")
    return [p.stat().st_size for p in files]


def prototype(root, name, rules, order, repeats=3):
    data = (root/name).read_bytes()
    out = root/"results"
    out.mkdir(exist_ok=True)
    path = out/f"{name}.g{rules}.h{order}.bin"
    started = time.perf_counter()
    encoded = gc.compress(data, rules, order)
    encode_ms = (time.perf_counter()-started)*1000
    write_new_or_identical(path, encoded)
    stored = path.read_bytes()
    samples = []
    for _ in range(repeats):
        started = time.perf_counter()
        decoded = gc.decompress(stored)
        samples.append((time.perf_counter()-started)*1000)
        assert data == decoded, "round-trip mismatch"
    _, _, _, r, _, token_count, bits, _ = gc.HEADER.unpack_from(stored)
    row = {
        "source": name, "source_bytes": len(data), "source_sha256": digest(root/name),
        "rules_limit": rules, "context_order": order, "actual_rules": r,
        "archive": str(path), "archive_bytes": path.stat().st_size,
        "archive_sha256": digest(path), "header_bytes": gc.HEADER.size,
        "grammar_bits": gc.grammar_bits(r), "grammar_bytes": (gc.grammar_bits(r)+7)//8,
        "coded_bits": bits, "coded_bytes": (bits+7)//8, "tokens": token_count,
        "encode_ms": round(encode_ms, 3),
        "decode_ms_median": round(statistics.median(samples), 3),
        "decode_repeats": repeats, "roundtrip": True,
    }
    print(json.dumps(row, sort_keys=True), flush=True)
    return row


def scoreboard(root):
    frozen = json.loads((root/"frozen.json").read_text())
    dev = json.loads((root/"development.json").read_text())
    chosen = next(r for r in dev["candidates"]
                  if (r["rules_limit"], r["context_order"]) == (frozen["rules"], frozen["order"]))
    records = [{"role": "development", "grammar": chosen,
                "context_only": dev["context_only_control"]}]
    records += json.loads((root/"evaluation.json").read_text())
    rows = []
    for record in records:
        g, c = record["grammar"], record["context_only"]
        meta = json.loads((root/"baselines"/(g["source"]+".json")).read_text())
        if digest(root/g["source"]) != meta["source_sha256"]:
            raise ValueError("baseline source digest changed")
        artifacts = [g, c]+meta["files"]
        sizes = []
        for item in artifacts:
            path = Path(item.get("archive", item.get("path")))
            expected = item.get("archive_sha256", item.get("sha256"))
            if digest(path) != expected:
                raise ValueError(f"archive digest changed: {path}")
            sizes.append(path.stat().st_size)
        rows.append({
            "role": record["role"], "source": g["source"],
            "input_bytes": (root/g["source"]).stat().st_size,
            "grammar_bytes": sizes[0], "context_only_bytes": sizes[1],
            "brotli_q11_bytes": sizes[2], "zstd_19_bytes": sizes[3],
            "grammar_decode_ms_median": g["decode_ms_median"],
        })
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=list(rows[0]))
    writer.writeheader()
    writer.writerows(rows)
    text = output.getvalue()
    write_new_or_identical(root/"scoreboard.csv", text.encode())
    print(text, end="")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("phase", choices=("dev", "test", "scoreboard"))
    parser.add_argument("--root", type=Path, default=Path("grammar-benchmark"))
    args = parser.parse_args()
    root = args.root
    freeze_path = root/"frozen.json"
    code = digest(Path(gc.__file__))
    if args.phase == "scoreboard":
        if json.loads(freeze_path.read_text())["codec_sha256"] != code:
            raise ValueError("codec changed after development freeze")
        scoreboard(root)
        return
    if args.phase == "dev":
        if freeze_path.exists():
            parser.error("selection already frozen; do not retune against evaluation results")
        baseline = baselines(root, DEVELOPMENT)
        rows = [prototype(root, DEVELOPMENT, r, h) for r, h in CANDIDATES]
        winner = min(rows, key=lambda x: (x["archive_bytes"], x["rules_limit"], x["context_order"]))
        # Grammar-free control is measured but is not eligible to replace the grammar experiment.
        control = prototype(root, DEVELOPMENT, 0, winner["context_order"])
        report = {"development": DEVELOPMENT, "baseline_bytes_brotli_zstd": baseline,
                  "candidates": rows, "context_only_control": control}
        write_new_or_identical(root/"development.json",
                              json.dumps(report, indent=2, sort_keys=True).encode()+b"\n")
        frozen = {
            "codec_sha256": code, "development": DEVELOPMENT,
            "development_sha256": digest(root/DEVELOPMENT),
            "held_out": HELD_OUT, "diagnostic_not_holdout": "alice29.txt",
            "rules": winner["rules_limit"], "order": winner["context_order"],
            "selection": "minimum complete on-disk size among the six preregistered grammar settings",
        }
        write_new_or_identical(freeze_path, json.dumps(frozen, indent=2, sort_keys=True).encode()+b"\n")
        print("FROZEN "+json.dumps(frozen, sort_keys=True), flush=True)
    else:
        frozen = json.loads(freeze_path.read_text())
        if frozen["codec_sha256"] != code:
            raise ValueError("codec changed after development freeze")
        if frozen["development_sha256"] != digest(root/DEVELOPMENT):
            raise ValueError("development corpus changed after freeze")
        rows = []
        for name in (frozen["held_out"], frozen["diagnostic_not_holdout"]):
            baseline = baselines(root, name)
            actual = prototype(root, name, frozen["rules"], frozen["order"])
            control = prototype(root, name, 0, frozen["order"])
            rows.append({"role": "held-out" if name == frozen["held_out"] else "diagnostic",
                         "baseline_bytes_brotli_zstd": baseline,
                         "grammar": actual, "context_only": control})
        write_new_or_identical(root/"evaluation.json",
                              json.dumps(rows, indent=2, sort_keys=True).encode()+b"\n")


if __name__ == "__main__":
    main()
