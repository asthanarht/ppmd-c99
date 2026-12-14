"""Fetch fixed byte-level inputs; assigns development/holdout roles before scoring."""
import base64
import hashlib
import io
import json
import subprocess
import tarfile
from pathlib import Path

ROOT = Path("context-benchmark")
CORPUS = ROOT/"corpus"
CANTERBURY = (
    "alice29.txt", "asyoulik.txt", "cp.html", "fields.c",
    "grammar.lsp", "lcet10.txt", "plrabn12.txt", "xargs.1",
)
GITHUB = (
    ("python-json-decoder.py", "source", "development", "python/cpython",
     "5e5effeac02551c7732b88c55a870216c526dc52"),
    ("maven-pom.xml", "markup", "development", "apache/maven",
     "5b92ec717c0466f71b4d562c3782f36c8172b954"),
    ("nginx-1024.jsonl", "logs", "development", "elastic/examples",
     "52e5e22da5ecd7e89e85921d69549e1ee82a95a4"),
    ("python-html-parser.py", "source", "held-out", "python/cpython",
     "13c95c34e505c8958444799fbafa83e774669fb1"),
    ("zstd-entropy-common.c", "source", "held-out", "meta/zstd",
     "e2173afb0a8b0c8c070033ac404f830157c27c6a"),
    ("petclinic-pom.xml", "markup", "held-out", "spring-projects/spring-petclinic",
     "0e4628fe12dd286c79f3d0840e95de05208166c0"),
    ("apache-2k.log", "logs", "held-out", "logpai/loghub",
     "dd8a218ed474579f146960846f45a50f55ca0de0"),
    ("hdfs-2k.log", "logs", "held-out", "logpai/loghub",
     "08f7fd73e8cc48ad3fa6a6a7ae97a726a6e66634"),
)


def save(name, data, family, role, origin, selection="whole file"):
    if not 0 < len(data) <= 1 << 20:
        raise ValueError(f"{name}: outside declared 1 MiB format bound")
    path = CORPUS/name
    with path.open("xb") as f:
        f.write(data)
    row = {"file": name, "bytes": path.stat().st_size,
           "sha256": hashlib.sha256(data).hexdigest(),
           "family": family, "role": role, "source": origin, "selection": selection}
    print(json.dumps(row), flush=True)
    return row


def main():
    if (ROOT/"manifest.json").exists():
        raise SystemExit("manifest exists; corpus split is already fixed")
    CORPUS.mkdir(parents=True, exist_ok=True)
    url = "https://corpus.canterbury.ac.nz/resources/cantrbry.tar.gz"
    archive = subprocess.check_output(
        ["curl.exe", "-A", "Mozilla/5.0", "-fsSL", "--max-time", "60", url])
    expected = "f140e8a5b73d3f53198555a63bfb827889394a42f20825df33c810c3d5e3f8fb"
    if hashlib.sha256(archive).hexdigest() != expected:
        raise ValueError("official Canterbury archive digest changed")
    rows = []
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:gz") as tar:
        members = {m.name.rsplit("/", 1)[-1]: m for m in tar if m.isfile()}
        for name in CANTERBURY:
            data = tar.extractfile(members[name]).read()
            family = "prose" if name.endswith(".txt") else (
                "source" if name.endswith((".c", ".lsp")) else "markup")
            rows.append(save(name, data, family, "development", url))
    for name, family, role, repo, sha in GITHUB:
        api = f"repos/{repo}/git/blobs/{sha}"
        obj = json.loads(subprocess.check_output(["gh", "api", api]))
        data = base64.b64decode(obj["content"])
        if hashlib.sha1(b"blob "+str(len(data)).encode()+b"\0"+data).hexdigest() != sha:
            raise ValueError("Git blob digest mismatch")
        selection = "whole file"
        if name == "nginx-1024.jsonl":
            src = io.BytesIO(data)
            data = b"".join(src.readline() for _ in range(1024))
            selection = "first 1024 lines, original line endings"
        rows.append(save(name, data, family, role,
                         f"https://api.github.com/{api}", selection))
    url = "https://www.gutenberg.org/cache/epub/1342/pg1342.txt"
    data = subprocess.check_output(["curl.exe", "-fsSL", "--max-time", "60", url])
    rows.append(save("pride-and-prejudice.txt", data, "prose", "held-out", url))
    document = {
        "protocol": "all eight Canterbury text members plus three supplementary development files; "
                    "six fresh held-out files reserved until v2 freeze",
        "excluded_canterbury_binary": ["kennedy.xls", "ptt5", "sum"],
        "inputs": rows,
    }
    with (ROOT/"manifest.json").open("x", encoding="utf-8") as f:
        json.dump(document, f, indent=2, sort_keys=True)
        f.write("\n")


if __name__ == "__main__":
    main()
