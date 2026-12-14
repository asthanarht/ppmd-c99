"""Reproduce paired-size summaries and development-only causal diagnostics."""
import collections
import csv
import json
import math
import random
import sys
from pathlib import Path

import context_v1 as v1
import context_v2 as v2
from benchmark_contexts import ROOT, save_json


class CostRecorder:
    def __init__(self):
        self.bits = 0.0

    def interval(self, start, end, total):
        self.bits += math.log2(total/(end-start))


def graph_bytes(obj, seen=None):
    seen = set() if seen is None else seen
    identity = id(obj)
    if identity in seen:
        return 0
    seen.add(identity)
    size = sys.getsizeof(obj)
    if isinstance(obj, dict):
        size += sum(graph_bytes(k, seen)+graph_bytes(v, seen) for k, v in obj.items())
    elif isinstance(obj, (tuple, list)):
        size += sum(graph_bytes(v, seen) for v in obj)
    return size


def diagnosis():
    data = (ROOT/"corpus"/"nginx-1024.jsonl").read_bytes()
    models, results = [], []
    for module in (v1, v2):
        model, coder = module.ContextModel(), CostRecorder()
        costs = collections.defaultdict(float)
        for i, symbol in enumerate(data):
            before = coder.bits
            model.process(coder, symbol)
            costs[data[max(0, i-4):i]] += coder.bits-before
        models.append(model)
        results.append({
            "ideal_bits": coder.bits, "by_history": costs,
            "context_tables": len(model.tables),
            "symbol_records": sum(len(t) for t, _ in model.tables.values()),
            "reachable_python_state_bytes": graph_bytes(vars(model)),
        })
    if models[0].tables.keys() != models[1].tables.keys():
        raise AssertionError("context sets changed")
    for key in models[0].tables:
        if list(models[0].tables[key][0]) != list(models[1].tables[key][0]):
            raise AssertionError("symbol record sets or ordering changed")
    cost1, cost2 = [r.pop("by_history") for r in results]
    differences = {k: cost2[k]-cost1[k] for k in cost1}

    def detail(key):
        return {"history": repr(key), "v1_bits": cost1[key], "v2_bits": cost2[key],
                "delta_bits": differences[key]}

    return {
        "development_file": "nginx-1024.jsonl",
        "v1_state": results[0], "v2_state": results[1],
        "timestamp_context": detail(b"15:1"),
        "largest_regressions": [detail(k) for k in sorted(differences, key=differences.get,
                                                        reverse=True)[:6]],
        "largest_improvements": [detail(k) for k in sorted(differences,
                                                         key=differences.get)[:6]],
        "memory_note": "sys.getsizeof graph of reachable model state at EOF, not RSS or peak memory",
    }


def main():
    rows = list(csv.DictReader((ROOT/"scoreboard-final.csv").open(newline="")))
    fields = ("input_bytes", "v1_bytes", "v2_bytes", "brotli_q11_bytes",
              "zstd_19_bytes", "xz_9_bytes")
    for row in rows:
        for key in fields:
            row[key] = int(row[key])
    groups = {}
    for name, group in (
        ("all", rows),
        ("development", [r for r in rows if r["role"] == "development"]),
        ("held-out", [r for r in rows if r["role"] == "held-out"]),
    ):
        groups[name] = {
            "files": len(group), "sum_bytes": {k: sum(r[k] for r in group) for k in fields},
            "v2_file_wins": sum(r["v2_bytes"] < r["v1_bytes"] for r in group),
            "v2_file_ties": sum(r["v2_bytes"] == r["v1_bytes"] for r in group),
            "v1_vs_baseline_file_wins": {
                k: sum(r["v1_bytes"] < r[k] for r in group) for k in fields[3:]},
        }
    for family in ("prose", "source", "markup", "logs"):
        group = [r for r in rows if r["family"] == family]
        groups[family] = {
            "files": len(group), "sum_bytes": {k: sum(r[k] for r in group) for k in fields},
            "v2_file_wins": sum(r["v2_bytes"] < r["v1_bytes"] for r in group),
        }
    held = [r for r in rows if r["role"] == "held-out"]
    wins = sum(r["v2_bytes"] < r["v1_bytes"] for r in held)
    losses = sum(r["v2_bytes"] > r["v1_bytes"] for r in held)
    n = wins+losses
    sign_p = min(1.0, 2*sum(math.comb(n, k) for k in range(min(wins, losses)+1))/2**n)
    rng, bootstrap = random.Random(603), []
    for _ in range(20000):
        sample = rng.choices(held, k=len(held))
        bootstrap.append(sum(r["v2_bytes"] for r in sample)/sum(r["v1_bytes"] for r in sample))
    bootstrap.sort()
    held_ratio = sum(r["v2_bytes"] for r in held)/sum(r["v1_bytes"] for r in held)
    report = {
        "groups": groups,
        "held_out_primary_v2_div_v1": held_ratio,
        "held_out_primary_pass": held_ratio < 1,
        "held_out_sign_test_two_sided_p": sign_p,
        "sign_test_caveat": "Descriptive only: assumes independent equally weighted file outcomes; "
                            "convenience sampling and related sources weaken that assumption.",
        "paired_file_bootstrap": {
            "replicates": 20000, "seed": 603, "ratio_percentiles_2_5_97_5":
                [bootstrap[int(.025*(len(bootstrap)-1))], bootstrap[int(.975*(len(bootstrap)-1))]],
            "caveat": "File-level resampling sensitivity, not a population-wide confidence claim.",
        },
        "worst_v1_relative": {
            key: max(rows, key=lambda r: r["v1_bytes"]/r[key]) for key in fields[3:]
        },
        "development_diagnosis": diagnosis(),
        "promotion": "retain v1-context; do not promote v2" if held_ratio >= 1 else "primary endpoint passed",
    }
    save_json(ROOT/"analysis.json", report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
