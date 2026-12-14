"""Randomized paired decode timing for three declared representative inputs."""
import json
import random
import statistics
import time

import context_v1
import context_v2
from benchmark_contexts import ROOT, save_json, verify_freeze


def main():
    verify_freeze("v2", "held-out")
    rng, records = random.Random(222), []
    for name in ("nginx-1024.jsonl", "apache-2k.log", "pride-and-prejudice.txt"):
        original = (ROOT/"corpus"/name).read_bytes()
        payloads = {v: (ROOT/"archives"/(name+"."+v+".bin")).read_bytes()
                    for v in ("v1", "v2")}
        modules = {"v1": context_v1, "v2": context_v2}
        samples, orders = {"v1": [], "v2": []}, []
        for version in modules:
            assert modules[version].decompress(payloads[version]) == original
        for _ in range(3):
            order = ["v1", "v2"]
            rng.shuffle(order)
            orders.append(order)
            for version in order:
                start = time.perf_counter()
                decoded = modules[version].decompress(payloads[version])
                elapsed = 1000*(time.perf_counter()-start)
                assert decoded == original
                samples[version].append(elapsed)
        row = {"file": name, "order_each_pair": orders, "samples_ms": samples,
               "median_ms": {v: statistics.median(s) for v, s in samples.items()},
               "warmup_per_version": 1}
        records.append(row)
        print(json.dumps(row), flush=True)
    save_json(ROOT/"paired-timing.json", {
        "seed": 222, "records": records,
        "note": "Three randomized paired repetitions after one warm-up per version; "
                "disk I/O excluded; shared-host timing is noisy.",
    })


if __name__ == "__main__":
    main()
