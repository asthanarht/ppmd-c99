"""Frozen-boundary experiment: every archive and raw process measurement retained."""
import csv
import datetime
import json
import os
import platform
import random
import re
import statistics
import sys
from pathlib import Path

import benchmark_framed as timing
from prepare_framed_corpus import save, save_json

ROOT = Path(__file__).parent
OUT = ROOT / "scaling-benchmark"
CORPUS = ROOT / "framed-benchmark" / "corpus" / "multilingual-complete.txt"
CORPUS_SHA = "4d5d4124660191520581a86122061f2a8b78b4f2552e2ad308e1bf29aef30436"
CONFIGS = [
    {"name": "frame-128-t1", "kib": 128, "workers": 1},
    {"name": "frame-128-t12", "kib": 128, "workers": 12},
    {"name": "frame-512-t12", "kib": 512, "workers": 12},
    {"name": "frame-1024-t12", "kib": 1024, "workers": 12},
    {"name": "frame-2048-t12", "kib": 2048, "workers": 12},
    {"name": "frame-4096-t12", "kib": 4096, "workers": 12},
    {"name": "continuous-t1", "kib": None, "workers": 1},
]
REPEATS = 3


def stage(phase, status, **details):
    path = OUT / "tmp" / "stages.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps({"utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                            "stage": phase, "status": status, **details}) + "\n")


timing.stage = stage


def command(config, direction, source, output):
    exe = "ctx1-scale.exe" if config["kib"] else "ctx1-stream.exe"
    flags = []
    if config["kib"]:
        flags = ["--threads", str(config["workers"])]
        if direction == "encode":
            flags += ["--chunk-kib", str(config["kib"])]
    return [str(OUT / "bin" / exe), direction, *flags, str(source), str(output)]


def freeze():
    assert CORPUS.stat().st_size == 56077044 and timing.sha(CORPUS) == CORPUS_SHA
    baselines = {}
    for label, ext, size, digest in (
            ("brotli-q11", "br", 15262990, "4abc09f7e8240ccaea099d7e4a252357dd88ce21aec4cc0dcfca07641a29edfe"),
            ("zstd-19-t1", "zst", 15470843, "93422cf8c5b5f6d612e8762962289894779a93db938745392db79aa826f99305")):
        path = ROOT / "framed-benchmark" / "archives" / f"multilingual-complete.txt.{label}.{ext}"
        assert path.stat().st_size == size and timing.sha(path) == digest
        baselines[label] = {"bytes": size, "sha256": digest, "source": str(path.relative_to(ROOT))}
    files = ("context_v1_native.c", "context_v1_framed.c", "generate_scaling_sources.py",
             "context_scaling_core.c", "context_scaling_framed.c", "context_scaling_stream.c",
             "scaling_plan.md", "benchmark_scaling.py", "benchmark_framed.py",
             "prepare_framed_corpus.py", "test_scaling.py")
    binaries = {name: OUT / "bin" / name for name in
                ("ctx1-scale.exe", "ctx1-stream.exe", "scaling-core.dll")}
    machines = {name: timing.machine(path) for name, path in binaries.items()}
    assert set(machines.values()) == {0xAA64}
    save_json(OUT / "freeze.json", {
        "corpus_bytes": CORPUS.stat().st_size, "corpus_sha256": CORPUS_SHA,
        "source_sha256": {name: timing.sha(ROOT / name) for name in files},
        "binary_sha256": {name: timing.sha(path) for name, path in binaries.items()},
        "machines": machines, "configurations": CONFIGS, "repeats": REPEATS,
        "baselines": baselines, "order_seed": 56077044,
        "platform": platform.platform(), "logical_cpus": os.cpu_count(),
        "method": "Fresh native processes, interleaved trial order; median end-to-end wall rates and maximum lifetime native-process peak working set. Same method as framed study, no host-Python RAM.",
        "caching": "Shared machine; no affinity, frequency control or cache flush.",
        "interpretation": "Only frame/history boundaries change. The existing capacity-triggered global clears remain enabled; no guarantee of monotonic archive sizes or a crossover."
    })


def summarize():
    rows = []
    for c in CONFIGS:
        paths = [OUT / "trials" / f"{c['name']}.{i}.json" for i in range(REPEATS)]
        if not all(p.exists() for p in paths):
            continue
        trials = [json.loads(p.read_text()) for p in paths]
        archive = OUT / "archives" / (c["name"] + ".bin")
        size = archive.stat().st_size
        assert all(t["archive_bytes"] == size and t["archive_sha256"] == timing.sha(archive) for t in trials)
        resets = {t["capacity_resets"] for t in trials}
        assert len(resets) == 1
        frames = (56077044 + c["kib"]*1024-1) // (c["kib"]*1024) if c["kib"] else 1
        row = {**c, "input_bytes": 56077044, "archive_bytes": size,
               "ratio_original_over_archive": 56077044 / size,
               "encode_MB_s": 56077044 / statistics.median(t["encode"]["wall_seconds"] for t in trials) / 1e6,
               "decode_MB_s": 56077044 / statistics.median(t["decode"]["wall_seconds"] for t in trials) / 1e6,
               "encode_peak_MB": max(t["encode"]["peak_working_set_bytes"] for t in trials) / 1e6,
               "decode_peak_MB": max(t["decode"]["peak_working_set_bytes"] for t in trials) / 1e6,
               "capacity_resets": resets.pop(), "independent_models": frames,
               "frame_transition_resets": frames - 1,
               "delta_vs_brotli_bytes": size - 15262990,
               "delta_vs_zstd_bytes": size - 15470843,
               "archive_sha256": timing.sha(archive)}
        rows.append(row)
    (OUT / "scoreboard.json").write_text(json.dumps(rows, indent=2) + "\n")
    if rows:
        with (OUT / "scoreboard.csv").open("w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=rows[0])
            w.writeheader(); w.writerows(rows)
    return rows


def main():
    freeze()
    if "--freeze-only" in sys.argv:
        stage("freeze", "done", configurations=CONFIGS)
        return
    jobs = [(c, i) for c in CONFIGS for i in range(REPEATS)]
    random.Random(56077044).shuffle(jobs)
    for config, number in jobs:
        name = config["name"]
        record_path = OUT / "trials" / f"{name}.{number}.json"
        if record_path.exists():
            record = json.loads(record_path.read_text())
            assert timing.sha(OUT / "archives" / (name + ".bin")) == record["archive_sha256"]
            continue
        archive = OUT / "archives" / (name + ".bin")
        encoded, decoded = [OUT / "tmp" / f"{name}.{number}.{suffix}" for suffix in ("encoded", "decoded")]
        enc = timing.measure(command(config, "encode", CORPUS, encoded))
        digest = timing.sha(encoded)
        if archive.exists():
            assert timing.sha(archive) == digest
        else:
            save(archive, encoded.read_bytes())
        dec = timing.measure(command(config, "decode", archive, decoded))
        assert decoded.stat().st_size == 56077044 and timing.sha(decoded) == CORPUS_SHA
        counts = [int(re.search(r"capacity_resets=(\d+)", r["stderr"]).group(1)) for r in (enc, dec)]
        assert counts[0] == counts[1]
        result = {"config": config, "trial": number, "encode": enc, "decode": dec,
                  "archive_bytes": archive.stat().st_size, "archive_sha256": digest,
                  "restored_sha256": timing.sha(decoded), "capacity_resets": counts[0]}
        save_json(record_path, result)
        encoded.unlink(); decoded.unlink()
        stage("trial", "done", name=name, trial=number, archive_bytes=archive.stat().st_size,
              capacity_resets=counts[0])
        print(f"{name} trial={number + 1} bytes={archive.stat().st_size} "
              f"encode={56077044/enc['wall_seconds']/1e6:.3f} "
              f"decode={56077044/dec['wall_seconds']/1e6:.3f} MB/s resets={counts[0]}", flush=True)
        summarize()
    assert len(summarize()) == len(CONFIGS)
    stage("measurement", "done", configurations=len(CONFIGS), trial_pairs=len(jobs))


if __name__ == "__main__":
    main()
