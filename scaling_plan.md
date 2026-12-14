# Controlled frame/history scaling

Same exact 56,077,044-byte `framed-benchmark/corpus/multilingual-complete.txt`.
Reference archives are the existing Brotli-11 15,262,990 B and single-worker
Zstd-19 15,470,843 B artifacts; verify hashes and physical sizes, do not retune.

Configurations: 128 KiB with 1 and 12 workers as same-run controls; 512, 1024,
2048 and 4096 KiB with 12 workers; genuinely continuous model **and arithmetic
state** with one worker. Three fresh native processes per direction/configuration,
randomized interleaved trial order, no concurrent measurements. Median complete
file throughput includes I/O, allocation, CRC and startup/shutdown. RAM is native
process lifetime peak working set, excluding the orchestrator. Retain all trials,
archives, SHA256 checks, model reset counts and timestamped stages.

The original model has a **global table clear**, not LRU eviction:
before processing a byte, `count + 5 > 262144` clears the contexts while retaining
the four-byte history. Counts still age at total 32768. Neither behavior changes.
The continuous mode removes only externally imposed frame resets. Instrument
the original clear and report it separately from frame boundaries. The previous
128 KiB corpus had 428 frames: one initial empty model and 427 frame transitions.

Generated boundary adapters preserve the original source files and verify
byte-for-byte function-body equality for model updates, prediction and arithmetic
interval/renormalization functions. Widen bit/pending counters and add optional
byte I/O callbacks; do not change interval precision, probabilities, exclusions,
count aging, table capacity or reset policy. Validate data-path equivalence.

Framed experiment format is version 2 (same CTX1 prefix, byte 4 = 2), with the
previous framing layout and a 4 MiB frame ceiling. The inner header layout is
unchanged, but old decoders reject blocks above their 1 MiB policy cap.

Continuous format is version 3: 64-byte header, one uninterrupted arithmetic
payload, and 32-byte checked footer. Both context and interval states persist
across 64 KiB I/O buffers. Header fields are little-endian: CTX1 (0), version=3
(4), order=4 (5), header length=64 (6, u16), original bytes (8, u64), meaningful
bits (16, u64), original CRC32 (24, u32), zero bytes 28..59, header CRC32 over
0..59 (60). Footer: END3 (0), size=32 (4), original bytes (8, u64), payload bytes
(16, u64), payload CRC32 (24), footer CRC32 over 0..27 (28). Legacy 32 zero guard
bits and padding remain. Encoding backpatches the header in a seekable output.
Only fixed-size I/O buffers plus one bounded model are resident. Stream model
allocation is initialized at the saturated capacity, not at full file length.

Require body/header/footer lengths, EOF, raw/payload CRCs, guard bits and zero
padding. Counter safety bounds original size below UINT64_MAX/128. No raw mode,
grammar or optional parameter optimization.

Report the first **tested** frame size below each reference, or explicitly no
crossover. Do not assume archive size is monotonic in frame size or claim an
exact global minimum between the requested grid points. These overlapping
workloads do not establish another generalization p-value.
