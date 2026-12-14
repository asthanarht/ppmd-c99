"""Package current evidence without replacing older studies or bundling the corpus."""
import argparse
import hashlib
import json
import shutil
import zipfile
from pathlib import Path

from benchmark_scaling import ROOT, OUT

LIMIT = 64 * 1024 * 1024


def build_zip(destination, paths):
    inventory = []
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_STORED) as archive:
        for path in sorted(set(paths)):
            data = path.read_bytes()
            name = path.relative_to(ROOT).as_posix()
            archive.writestr(name, data)
            inventory.append({"path": name, "bytes": len(data),
                              "sha256": hashlib.sha256(data).hexdigest()})
        archive.writestr(destination.stem + ".inventory.json", json.dumps(inventory, indent=2) + "\n")
    assert destination.stat().st_size < LIMIT
    with zipfile.ZipFile(destination) as archive:
        assert archive.testzip() is None
        assert len(archive.namelist()) == len(inventory) + 1
        for entry in inventory:
            data = archive.read(entry["path"])
            assert len(data) == entry["bytes"]
            assert hashlib.sha256(data).hexdigest() == entry["sha256"]
    return {"file": destination.name, "bytes": destination.stat().st_size,
            "sha256": hashlib.sha256(destination.read_bytes()).hexdigest(),
            "members": len(inventory)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    names = (
        "context_v1_native.c", "context_v1_framed.c", "context_v1.py",
        "generate_scaling_sources.py", "context_scaling_core.c",
        "context_scaling_framed.c", "context_scaling_stream.c",
        "test_scaling.py", "benchmark_scaling.py", "audit_scaling.py",
        "benchmark_framed.py", "prepare_framed_corpus.py",
        "native_context.py", "native_v1.py", "package_scaling.py",
        "scaling_plan.md", "scaling_findings.md", "SCALING_README.md",
        "framed_spec.md",
    )
    kit = [ROOT / name for name in names]
    kit.append(ROOT / "prose-benchmark" / "bin" / "context_v1.dll")
    kit.extend(OUT.glob("*.json"))
    kit.extend(OUT.glob("*.csv"))
    for subdir in ("trials", "tmp", "freeze-sources", "verification"):
        kit.extend(path for path in (OUT / subdir).rglob("*") if path.is_file()
                   and path.suffix not in (".encoded", ".decoded", ".pyc"))
    kit.extend(path for path in (OUT / "bin").iterdir()
               if path.suffix in (".exe", ".dll"))
    for name in ("corpus-manifest.json", "corpus-members.json", "measurement-freeze.json"):
        kit.append(ROOT / "framed-benchmark" / name)
    results = [build_zip(args.output / "context-scaling-code-results.zip", kit)]
    sweep = [OUT / "archives" / f"frame-{kib}-t12.bin" for kib in (512, 1024, 2048, 4096)]
    other = [OUT / "archives" / (name + ".bin") for name in
             ("frame-128-t1", "frame-128-t12", "continuous-t1")]
    results.append(build_zip(args.output / "context-scaling-sweep-archives.zip", sweep))
    results.append(build_zip(args.output / "context-scaling-control-stream-archives.zip", other))
    for source, name in ((ROOT / "scaling_findings.md", "context-scaling-findings.md"),
                         (OUT / "scoreboard.csv", "context-scaling-scoreboard.csv")):
        shutil.copyfile(source, args.output / name)
    (args.output / "context-scaling-delivery.json").write_text(json.dumps(results, indent=2) + "\n")
    print(json.dumps(results, indent=2))


if __name__ == "__main__":
    main()
