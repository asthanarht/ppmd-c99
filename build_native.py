"""Build the unchanged C99 codecs with GCC, Clang, or `--cc zig cc`."""
import argparse
import hashlib
import json
import os
import platform
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TARGETS = (
    ("context_native", "context_native.c", "library"),
    ("context_v1", "context_v1_native.c", "library"),
    ("scaling-core", "context_scaling_core.c", "library"),
    ("ctx1", "context_v1_cli.c", "executable"),
    ("ctx1f", "context_v1_framed.c", "threaded"),
    ("ctx1-scale", "context_scaling_framed.c", "threaded"),
    ("ctx1-stream", "context_scaling_stream.c", "executable"),
)


def artifact_paths(directory=None):
    directory = Path(directory) if directory is not None else ROOT / "build"
    library_suffix = ".dll" if os.name == "nt" else (
        ".dylib" if platform.system() == "Darwin" else ".so")
    return {
        name: directory / (name + (library_suffix if kind == "library"
                                  else ".exe" if os.name == "nt" else ""))
        for name, _, kind in TARGETS
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cc", nargs="+", default=[os.environ.get("CC", "cc")])
    parser.add_argument("--output-dir", type=Path, default=ROOT / "build")
    args = parser.parse_args()
    directory = args.output_dir.resolve()
    directory.mkdir(parents=True, exist_ok=True)
    paths = artifact_paths(directory)
    version = subprocess.run(args.cc + ["--version"], check=True,
                             capture_output=True, text=True).stdout.splitlines()[0]
    builds = []
    for name, source, kind in TARGETS:
        command = args.cc + ["-std=c99", "-O3", "-Wall", "-Wextra",
                             "-Wpedantic", "-Werror"]
        if kind == "library":
            command += ["-dynamiclib" if platform.system() == "Darwin" else "-shared"]
            if os.name != "nt":
                command += ["-fPIC"]
        if kind == "threaded" and os.name != "nt":
            command += ["-pthread"]
        command += [str(ROOT / source), "-o", str(paths[name])]
        subprocess.run(command, cwd=ROOT, check=True)
        builds.append({"target": name, "command": command,
                       "sha256": hashlib.sha256(paths[name].read_bytes()).hexdigest()})
        print(f"built={paths[name].name}", flush=True)
    (directory / "build.json").write_text(json.dumps({
        "compiler": version, "platform": platform.platform(),
        "builds": builds,
        "source_sha256": {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in sorted(ROOT.glob("*.c"))},
    }, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
