# Publication validation

These are correctness and packaging checks, not replacement benchmark runs.
The historical campaign results remain in their original benchmark directories.

| Record | Result |
|---|---|
| `windows-arm64.json`, `windows-arm64.log` | Seven native targets built; 38 tests passed on Windows ARM64 |
| `snapshot-audit.json` | All 561 exported records and 44 original source files matched their recorded hashes in the staged Git tree |
| `linux-ci-initial.json`, `linux-ci-initial.log` | First Linux build and all 38 tests passed; the action runtime deprecation warning is retained |
| `linux-ci.json`, `linux-ci.log` | Second Linux build and all 38 tests passed after pinning supported Node 24 actions |
| `../examples/results.json` | Five physical native archives of original sample text, exact byte counts, SHA256, round trips and explicitly scoped one-shot timings |

The final Linux run validated commit
`f4a13794848c24aef1975ac9d999451048267d08`:
<https://github.com/asthanarht/ppmd-c99/actions/runs/49272184304>.
The subsequent evidence/documentation-only commit does not change codec,
test or workflow sources; its commit message skips an otherwise redundant CI
run. The source revision that was actually executed is recorded, not inferred.

Seven external-corpus/original-layout tests are deliberately not selected by
`run_tests.py`; they are not counted as passes. Original/synthetic sample tests
provide portable checks without redistributing third-party payloads.

The staged-tree audit initially detected ignored baseline JSON records. Ignore
rules were corrected before the initial push, and the complete exported set
was then verified. Git whitespace checking uses `cr-at-eol` because historical
CRLF bytes are deliberately retained for frozen hash compatibility.
