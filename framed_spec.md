# CTX1 v1-framed, version 1

The frozen `context_v1_native.c` is included unchanged. Each frame payload is a
complete legacy CTX1 block, byte-for-byte identical to separately encoding that
chunk. Model state resets at frame boundaries; it is never shared between workers.
This intentionally changes whole-file compression relative to a hypothetical
unbounded single model. There is no raw-storage fallback or grammar layer.

All integers are unsigned, little-endian. CRC32 means IEEE CRC32, the same
polynomial and initial/final XOR as the legacy codec. CRC detects accidental
corruption; it does not authenticate data.

## Stream header: 32 bytes

| Offset | Bytes | Value |
|---|---:|---|
| 0 | 4 | ASCII `CTX1` |
| 4 | 1 | Container version: 1 |
| 5 | 1 | Flags: 0 |
| 6 | 2 | Header size: 32 |
| 8 | 4 | Maximum uncompressed chunk size: 1..1,048,576 bytes |
| 12 | 4 | Frame header size: 32 |
| 16 | 12 | Reserved: all zero |
| 28 | 4 | CRC32 of bytes 0..27 |

The legacy format has byte 4 equal to 4 (model order). Thus `CTX1` plus
byte 4 unambiguously distinguishes the two formats. The new CLI rejects legacy
single blocks explicitly; the original `ctx1` decoder remains available.

## Data frame: 32-byte header, then payload

| Offset | Bytes | Value |
|---|---:|---|
| 0 | 4 | ASCII `FRM1` |
| 4 | 4 | Compressed payload length C |
| 8 | 4 | Uncompressed length U |
| 12 | 4 | CRC32 of the entire compressed payload |
| 16 | 8 | Consecutive frame ordinal, starting at zero |
| 24 | 4 | Reserved: zero |
| 28 | 4 | CRC32 of bytes 0..27 |
| 32 | C | Complete unchanged legacy CTX1 block |

Require 1 <= U <= chunk size and 37 <= C <= 12*U+64, with matching
inner original/token lengths. Only the last data frame may be short. The legacy
payload additionally verifies CRC32 of the reconstructed bytes and its exact
bit count, guard bits and zero padding. Validate lengths and header CRC before
reading a payload; no input length controls an unbounded allocation.

## Required end record: 40 bytes, followed by physical EOF

| Offset | Bytes | Value |
|---|---:|---|
| 0 | 4 | ASCII `END1` |
| 4 | 4 | Record size: 40 |
| 8 | 8 | Number of data frames |
| 16 | 8 | Total original bytes |
| 24 | 8 | Sum of compressed payload lengths, excluding framing |
| 32 | 4 | Reserved: zero |
| 36 | 4 | CRC32 of bytes 0..35 |

An empty stream is a header plus a zero-count end record (72 bytes).
Missing footer, incorrect counts, reordered/duplicated frames, trailing bytes,
unknown versions/flags and arithmetic overflow are errors. No seek or whole-file
buffer is necessary. Counters support up to UINT64_MAX total bytes, subject to
filesystem limits; no longer limited to 1 MiB per file.

For F frames, physical size is `72 + 32*F + sum(C)`. Since C includes each
32-byte legacy header, container plus block headers cost `72 + 64*F`, besides
the arithmetic stream and its termination/padding.

## CLI and parallelism

`ctx1f encode|decode [--threads N] [--chunk-kib K] INPUT NEW_OUTPUT`

Default chunk size is 128 KiB, matching the prior study, not selected using new
outcomes. Encoder K is 1..1024; decode reads it from the stream and rejects an
explicit chunk option. Default workers are the online CPU count capped at 16.
An explicit worker count is 1..64. `compress` and `decompress` are aliases.

A fixed ring has one input/output slot per worker. The coordinator reads and
submits in order, waits only when reusing an occupied slot, writes completed
results in ordinal order, and drains at EOF. Workers use private codec/model
allocations. No model lock exists. Per-worker events (Win32) or a short
mutex/condition-variable exchange (pthreads) synchronize only frame handoff.
Memory is O(workers * (model capacity + chunk bound)), independent of file size.
The earlier ~40 MB figure included a Python process and is NOT a per-model
allocation requirement. This study measures the real native CLI peak.

Decode is also parallel; the coordinator validates frame headers and reads
bounded payloads, and workers check payload CRC and decode independently.
CRC work, I/O, allocation, startup and thread joins are included in end-to-end
timings. Multiple workers do not imply linear scaling.

Outputs are exclusive-create, never overwritten. On a parse/codec/I/O/setup failure the new
partial output is closed and removed; all workers are joined before buffers are
freed. An unrecoverable OS synchronization failure exits explicitly without
attempting unsafe buffer cleanup. Such an exit, a process kill or power failure
can leave a partial output: the footer makes
it detectably incomplete, but this is not crash-atomic publication or fsync.
The CLI accepts regular file paths, not stdin/stdout pipes, in this version.
There are no shared context locks, but OS scheduling and the runtime allocator
can still contend. No claim of zero contention throughout the operating system
or of exactly 40 MB per worker is made.

## Build

Windows ARM64 (the existing official portable Zig installation):

```powershell
zig cc -target aarch64-windows-gnu -std=c99 -O3 -Wall -Wextra -Wpedantic -Werror context_v1_framed.c -o ctx1f.exe
```

POSIX with a C99 compiler and pthreads:

```sh
cc -std=c99 -O3 -Wall -Wextra -Wpedantic -Werror -pthread context_v1_framed.c -o ctx1f
```

Keep `context_v1_native.c` alongside the new source. No external codec library
is used. Cross-compilation alone is not evidence that a POSIX binary was run.
