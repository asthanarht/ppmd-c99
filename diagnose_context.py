"""Development-only diagnostic; entropy figures are explanatory, never archive scores."""
import collections
import json
import math
from pathlib import Path

import context_v1 as v1
from benchmark_contexts import ROOT, save_json, sha


class ProbabilityAudit:
    def __init__(self):
        self.bits = 0.0
        self.intervals = 0

    def interval(self, start, end, total):
        self.bits += math.log2(total/(end-start))
        self.intervals += 1


def main():
    name = "nginx-1024.jsonl"
    manifest = json.loads((ROOT/"manifest.json").read_text())
    row = next(r for r in manifest["inputs"] if r["file"] == name)
    if row["role"] != "development":
        raise ValueError("diagnosis must not consume held-out data")
    path = ROOT/"corpus"/name
    if sha(path) != row["sha256"]:
        raise ValueError("source changed")
    data = path.read_bytes()
    model, audit = v1.ContextModel(), ProbabilityAudit()
    resets = 0
    for symbol in data:
        resets += len(model.tables)+v1.ORDER+1 > v1.MAX_CONTEXTS
        model.process(audit, symbol)
    report = {
        "file": name, "reset_count": resets, "probability_bits": audit.bits,
        "probability_intervals": audit.intervals,
        "final_contexts": len(model.tables),
        "final_symbol_records": sum(len(t) for t, _ in model.tables.values()),
        "empirical_conditional_entropy": {},
    }
    for order in (4, 8):
        contexts = collections.defaultdict(collections.Counter)
        for i in range(order, len(data)):
            contexts[data[i-order:i]][data[i]] += 1
        costs = {
            key: sum(n*math.log2(sum(table.values())/n) for n in table.values())
            for key, table in contexts.items()
        }
        report["empirical_conditional_entropy"][str(order)] = {
            "contexts": len(contexts), "bits": sum(costs.values()),
            "top": [{"history_hex": k.hex(), "history_repr": repr(k),
                     "bits": costs[k], "observations": sum(contexts[k].values()),
                     "symbols": dict(contexts[k])}
                    for k in sorted(costs, key=costs.get, reverse=True)[:8]],
        }
    save_json(ROOT/"diagnosis.json", report)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
