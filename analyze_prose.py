"""Execute the preregistered exact inference without post-hoc exclusions."""
import json
import statistics
from fractions import Fraction

from benchmark_contexts import save_json
from benchmark_prose import OUT, archive, sha, sources
from prose_statistics import holm, probability, sign_test, signed_rank


def main():
    manifest = sources()
    rows = json.loads((OUT/"scoreboard.json").read_text())
    if [r["id"] for r in rows] != [r["id"] for r in manifest]:
        raise ValueError("scoreboard differs from preregistered work list")
    for row in rows:
        for label in ("v1", "brotli", "zstd", "xz"):
            record = json.loads((OUT/"results"/(row["id"]+".json")).read_text())
            if archive(row, label).stat().st_size != row[label+"_bytes"] or \
                    sha(archive(row, label)) != record["archives"][label]["sha256"]:
                raise ValueError("archive size/hash mismatch")
    results = []
    for label in ("brotli", "zstd", "xz"):
        differences = [r[label+"_bytes"]-r["v1_bytes"] for r in rows]
        baseline = sum(r[label+"_bytes"] for r in rows)
        result = {"comparator": label, "differences_bytes": differences,
                  "baseline_bytes": baseline, "v1_bytes": sum(r["v1_bytes"] for r in rows),
                  "bytes_saved": sum(differences), "percent_saved": 100*sum(differences)/baseline,
                  "wins": sum(d > 0 for d in differences), "ties": differences.count(0),
                  "losses": sum(d < 0 for d in differences),
                  "median_relative_savings_percent": statistics.median(
                      100*d/r[label+"_bytes"] for d, r in zip(differences, rows)),
                  "signed_rank": signed_rank(differences),
                  "sign_test_two_sided_p": sign_test(differences)}
        results.append(result)
    adjusted = holm([Fraction(r["signed_rank"]["two_sided_p"]["fraction"]) for r in results])
    for result, p in zip(results, adjusted):
        result["holm_adjusted_p"] = probability(p)
        rank = result["signed_rank"]
        result["superiority_passed"] = (p < Fraction(1, 20) and result["bytes_saved"] > 0 and
            Fraction(rank["w_plus"]["fraction"]) > Fraction(rank["w_minus"]["fraction"]))
    subgroups = []
    for field in ("language", "group"):
        for value in sorted({r[field] for r in rows}):
            selected = [r for r in rows if r[field] == value]
            subgroups.append({"field": field, "value": value, "n": len(selected),
                "input_bytes": sum(r["input_bytes"] for r in selected),
                "sizes": {label: sum(r[label+"_bytes"] for r in selected)
                          for label in ("v1", "brotli", "zstd", "xz")}})
    performance = {}
    for direction in ("encode", "decode"):
        timings = [json.loads((OUT/"measurements"/(r["id"]+"."+direction+".json")).read_text())
                   for r in rows]
        performance[direction] = {
            "aggregate_mb_s": sum(r["input_bytes"] for r in rows)/
                sum(t["median_seconds"] for t in timings)/1e6,
            "range_mb_s": [min(t["mb_s"] for t in timings), max(t["mb_s"] for t in timings)],
            "maximum_peak_ram_mb": max(t["memory_after"]["peak_working_set_bytes"] for t in timings)/1e6}
    output = {"documents": len(rows), "input_bytes": sum(r["input_bytes"] for r in rows),
              "languages": sorted({r["language"] for r in rows}),
              "comparisons": results, "descriptive_subgroups": subgroups,
              "native_performance": performance,
              "preregistered_superiority_passed": all(r["superiority_passed"] for r in results)}
    save_json(OUT/"analysis.json", output)
    print(json.dumps(output, indent=2))


if __name__ == "__main__":
    main()
