"""Export an existing research workspace without relicensing external payloads."""
import argparse
import hashlib
import json
import os
from pathlib import Path

CAMPAIGNS = (
    "grammar-benchmark", "context-benchmark", "native-benchmark",
    "prose-benchmark", "framed-benchmark", "scaling-benchmark",
)
TEXT = {".py", ".c", ".md", ".json", ".jsonl", ".csv", ".log"}
EXTERNAL = {"corpus", "books", "archives", "baselines",
            "baselines-library-check", "sources", "bin", "verification"}


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def export(source, destination):
    source, destination = source.resolve(), destination.resolve()
    if source == destination:
        raise ValueError("source and destination must differ")
    paths = [p for p in source.iterdir() if p.is_file()]
    omitted_directories = []
    for campaign in CAMPAIGNS:
        for directory, children, names in os.walk(source / campaign):
            for name in list(children):
                if name in {"tools", "__pycache__"}:
                    omitted_directories.append(
                        (Path(directory) / name).relative_to(source).as_posix())
                    children.remove(name)
            paths.extend(Path(directory) / name for name in names)
    roots = [(str(source), "$WORKSPACE"), (str(Path.home()), "$HOME")]
    replacements = []
    for root, label in roots:
        root = root.removeprefix("\\\\?\\")
        for variant in (root, root.replace("\\", "/"), root.replace("\\", "\\\\")):
            replacements.append((variant.encode(), label.encode()))
    published, omitted = [], []
    for path in sorted(paths):
        relative = path.relative_to(source)
        parts = set(relative.parts[1:-1])
        selected = path.suffix in TEXT
        if parts & EXTERNAL:
            selected = path.suffix == ".json"
        if path.suffix == ".txt" and path.name.startswith("verification-"):
            selected = True
        entry = {"path": relative.as_posix(), "bytes": path.stat().st_size,
                 "sha256": digest(path)}
        if not selected:
            entry["reason"] = (
                "External dataset or compressed/restored copy; acquire separately"
                if parts & (EXTERNAL - {"bin", "verification"})
                or path.suffix in {".txt", ".bin", ".br", ".zst", ".restored"}
                else "Generated binary, profiler dump, or duplicate delivery bundle"
            )
            omitted.append(entry)
            continue
        data = path.read_bytes()
        for old, new in replacements:
            data = data.replace(old, new)
        if data != path.read_bytes() and path.suffix in {".c", ".py"}:
            raise ValueError(f"source requires review before path redaction: {relative}")
        target = destination / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists() and target.read_bytes() != data:
            raise FileExistsError(target)
        target.write_bytes(data)
        entry["published_bytes"] = len(data)
        entry["published_sha256"] = hashlib.sha256(data).hexdigest()
        entry["local_paths_redacted"] = entry["sha256"] != entry["published_sha256"]
        published.append(entry)
    report = {
        "schema": 1,
        "policy": "Original source bytes retained; local path prefixes in records "
                  "redacted. Numerical results are not changed.",
        "published_files": published,
        "excluded_artifacts": omitted,
        "excluded_tool_or_cache_directories": sorted(omitted_directories),
    }
    target = destination / "publication-manifest.json"
    if target.exists():
        raise FileExistsError(target)
    target.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(f"published_files={len(published)}")
    print(f"excluded_artifacts_with_hashes={len(omitted)}")
    print(f"local_path_redactions={sum(p['local_paths_redacted'] for p in published)}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    arguments = parser.parse_args()
    export(arguments.source, arguments.destination)
