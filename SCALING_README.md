# Frame-size and continuous-stream experiment

These are separate experimental adapters. The old v1/v1-framed sources, binaries
and results remain unchanged. Extract this kit alongside the earlier
v1-framed corpus/evidence bundles, preserving paths.

## Run

```powershell
.\scaling-benchmark\bin\ctx1-scale.exe encode --threads 12 --chunk-kib 512 input.txt output.bin
.\scaling-benchmark\bin\ctx1-scale.exe decode --threads 12 output.bin restored.txt
.\scaling-benchmark\bin\ctx1-stream.exe encode input.txt continuous.bin
.\scaling-benchmark\bin\ctx1-stream.exe decode continuous.bin restored.txt
```

Use chunk sizes 512, 1024, 2048 or 4096 KiB for the requested sweep. The framed
adapter accepts 1..4096 KiB. Decoder chunk sizes come from the file. The
continuous executable is single-threaded, preserves both model and arithmetic
state across 64 KiB I/O buffers, and requires a seekable output for its final
header backpatch. Output paths must be new; errors remove the newly created
partial output. Process termination can still leave a partial file.

The inner probability model, table capacity, aging and original global-clear
policy are frozen. Continuous mode does **not** disable intrinsic capacity
clears. It merely removes frame-imposed resets. Diagnostic `capacity_resets`
counts the original `count + 5 > 262144` rule. The four-byte history survives
such a clear, as before. No grammar, raw fallback, model enlargement or other
parameter optimization is introduced.

The experimental framed header version is 2; the continuous version is 3.
Both start with `CTX1`. Do not send these containers to the old version-1
framed decoder. `scaling_plan.md` gives their layouts. Blocks through 1 MiB
retain original v1 block bytes. Larger blocks use the same inner layout but
exceed the old decoder's size-policy cap.

## Build and verification

`generate_scaling_sources.py` validates both historical source hashes, emits
the new adapters, and checks LF-normalized function-body identity for twelve
prediction/model/arithmetic functions. `math-invariance.json` records those
hashes. The only model-reset addition is a diagnostic counter.

```powershell
python generate_scaling_sources.py
zig cc -target aarch64-windows-gnu -std=c99 -O3 -Wall -Wextra -Wpedantic -Werror context_scaling_framed.c -o scaling-benchmark\bin\ctx1-scale.exe
zig cc -target aarch64-windows-gnu -std=c99 -O3 -Wall -Wextra -Wpedantic -Werror context_scaling_stream.c -o scaling-benchmark\bin\ctx1-stream.exe
zig cc -target aarch64-windows-gnu -std=c99 -O3 -shared context_scaling_core.c -o scaling-benchmark\bin\scaling-core.dll
python -m unittest -v test_scaling
```

The supplied main binaries are native Windows ARM64; the extra x64 continuous
binary is for correctness verification, not the reported throughput. Runtime
execution needs no Python or external compression library.

Windows validation includes release and UBSan suites, original-native identity
through 1 MiB, extended block versus continuous-payload identity through 4 MiB,
random-data table-reset/IO boundaries, 12-worker ordered output, header/payload/
footer corruption, no-overwrite and cleanup behavior. A separate 2 MiB Python
comparison raises only input/output size guards in memory, not frozen files.
The ARM64 and x64 continuous files agree on that input. This is not a security
certification, and CRC32 is not authentication.

## Results and stages

`scaling-benchmark\tmp\stages.jsonl` is the append-only checkpoint journal.
`trials\*.json` retains every timing, command, native process lifetime peak
working set, checksum and reset count. `archives\*.bin` contains every physical
archive. `scoreboard.csv` and `.json` are derived views; `audit.json` validates
them against the actual files. Failed attempts and corrections are recorded.

`freeze.json` pins the exact corpus and baseline archive hashes, C binaries,
source files, settings and randomized trial order. `freeze-initial.json` and
`freeze-amendment.json` retain the logging-only harness correction after the
first saved trial; timed code and codec binaries did not change.

```powershell
python benchmark_scaling.py --freeze-only
python benchmark_scaling.py
python audit_scaling.py
```

Existing verified trials are reused, never silently replaced. The benchmark
uses three fresh processes per direction/configuration and interleaves trials.
It reports median complete-file wall throughput and maximum observed lifetime
peak RAM. File I/O, allocation, CRC and startup/shutdown are included; external
hash checks are not. RAM excludes Python, but includes all native resident
buffers and code. It is not virtual commit or model-only memory.

The supplied freeze/trials describe this completed campaign. For fresh timings
on another machine or with rebuilt binaries, use a **new directory** containing
the source files, binaries and exact corpus/reference files, but no prior freeze
or trial records. Preserve the delivered campaign unchanged. A rebuilt binary
or different platform intentionally fails comparison with the old freeze.

The machine is shared, with no affinity, frequency lock or cache flush. The
baseline byte counts are verified historical references, not newly measured
baseline speeds. This one-corpus experiment does not establish a generalization
p-value or a globally minimal winning frame size. Partitions can produce
nonmonotonic sizes: report the first winning **tested** size only.
