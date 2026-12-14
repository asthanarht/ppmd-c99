# Controlled frame-size and continuous-stream results

**The first winning tested parallel size is 512 KiB.** On the exact
56,077,044-byte corpus, it produces **15,220,251 bytes**, beating Brotli-11 by
42,739 bytes (0.2800%) and Zstd-19 by 250,592 bytes (1.6198%). All four requested
parallel sizes beat both references. The smallest measured archive is the
4 MiB configuration: **14,287,264 bytes**, 6.3928% below Brotli and 7.6504%
below Zstd. These are complete physical files, not entropy estimates.

The continuous single-worker stream is **14,605,686 bytes**. It beats both
references, but is **318,422 bytes (2.2287%) larger than 4 MiB framing**.
Removing all external boundaries did not minimize size under this frozen model.

## Measurements

Three interleaved repetitions per configuration, 21 encode/decode pairs and 42
fresh native processes. Ratio is original/archive bytes. Throughput is median
end-to-end wall throughput in decimal MB/s; RAM is maximum native-process
lifetime peak working set across trials, in decimal MB. Encode/decode RAM is
reported separately. File I/O, allocation, CRC, process/thread startup and
shutdown are included. External SHA256 checks are outside the timed interval.

| Configuration | Workers | Physical archive B | Ratio | Encode MB/s | Decode MB/s | Encode peak MB | Decode peak MB |
|---|---:|---:|---:|---:|---:|---:|---:|
| 128 KiB control | 1 | 16,899,379 | 3.318290 | 3.196 | 3.381 | 15.909 | 16.065 |
| 128 KiB control | 12 | 16,899,379 | 3.318290 | 14.742 | 20.153 | 154.325 | 154.763 |
| 512 KiB | 12 | 15,220,251 | 3.684371 | 21.456 | 17.438 | 168.387 | 167.420 |
| 1 MiB | 12 | 14,711,812 | 3.811702 | 14.142 | 15.034 | 181.748 | 182.903 |
| 2 MiB | 12 | 14,431,695 | 3.885687 | 15.598 | 14.614 | 190.570 | 189.067 |
| 4 MiB | 12 | 14,287,264 | 3.924967 | 12.850 | 15.436 | 237.502 | 239.452 |
| Continuous stream | 1 | 14,605,686 | 3.839398 | 4.009 | 4.161 | 32.289 | 32.285 |
| Retained Brotli -q 11 | -- | 15,262,990 | 3.674054 | -- | -- | -- | -- |
| Retained Zstd -19 | -- | 15,470,843 | 3.624692 | -- | -- | -- | -- |

Reference archive sizes and hashes were verified. Their throughput and RAM were
**not remeasured** in this campaign. No historical baseline timings are mixed
into the current table. The Zstd reference is the previously retained
single-worker archive, not the slightly larger multi-worker archive.

### Crossover

Negative differences mean the new physical archive is smaller.

| Configuration | Delta vs Brotli B | Smaller than Brotli | Delta vs Zstd B | Smaller than Zstd |
|---|---:|---:|---:|---:|
| 128 KiB | +1,636,389 | -10.7213% | +1,428,536 | -9.2337% |
| 512 KiB | -42,739 | 0.2800% | -250,592 | 1.6198% |
| 1 MiB | -551,178 | 3.6112% | -759,031 | 4.9062% |
| 2 MiB | -831,295 | 5.4465% | -1,039,148 | 6.7168% |
| 4 MiB | -975,726 | 6.3928% | -1,183,579 | 7.6504% |
| Continuous | -657,304 | 4.3065% | -865,157 | 5.5922% |

**512 KiB is the first tested crossover for both references, not a proof of the
globally smallest winning frame size.** No sizes between 128 and 512 KiB were
tested; size need not be monotonic under arbitrary partitions. In this grid,
parallel archive sizes decrease monotonically, but continuous mode reverses
some of that gain. All requested parallel configurations remain faster than the
continuous single-worker configuration in the observed medians. That is not a
same-frame-size parallel speedup measurement.

## What changed, and what did not

The probability model remains frozen: orders 4, 3, 2, 1, 0; count-derived symbol
weights `2*c - 1`; the same exclusion/escape rules, count aging, context capacity,
integer arithmetic interval, and termination/guard bits. No grammar, raw
fallback, dictionary tuning, LRU implementation or model-capacity increase was
introduced.

Generated adapters raise only the input/frame size policy to 4 MiB, widen stream
position/pending counters, provide bounded byte-I/O callbacks, and count the
existing capacity-triggered clears. All twelve tracked model/prediction/
interval function bodies match the historical source after CRLF normalization.
The historical source files remain unchanged.

Framed version 2 retains the old wire framing, with a higher chunk ceiling.
Continuous version 3 uses a 64-byte header, one uninterrupted arithmetic payload
and a checked 32-byte footer. Its 64 KiB buffers are **I/O buffers, not model
frames**: both probability state and arithmetic interval survive every refill.
See `scaling_plan.md`, `framed_spec.md` and `SCALING_README.md` for wire layouts
and commands. The old version-1 decoder does not accept these experimental
container versions.

### External boundaries versus intrinsic capacity clears

The earlier corpus has **428 frames**, not 438: one initial empty model and
427 external frame transitions. This distinction also matters for continuous
mode. The frozen implementation uses a global context-table clear when
`count + 5 > 262144`, retaining the four-byte history; it does not use LRU
eviction. Counts also retain their original aging threshold of 32768.

| Configuration | Independently initialized models | External frame transitions | Capacity-triggered clears |
|---|---:|---:|---:|
| 128 KiB | 428 | 427 | 0 |
| 512 KiB | 107 | 106 | 0 |
| 1 MiB | 54 | 53 | 0 |
| 2 MiB | 27 | 26 | 1 |
| 4 MiB | 14 | 13 | 1 |
| Continuous | 1 | 0 | 3 |

Encoder and decoder counters agree in every trial. The continuous run has no
externally imposed resets, but **three intrinsic table clears**. Therefore,
"continuous" does not mean an unlimited 56 MB model history.

The smaller 4 MiB result shows why fewer cold starts alone cannot predict size.
Long-lived empirical counts can become stale as the source distribution changes;
finite table clears also occur at different positions under different
partitions. These are mechanisms permitted by the frozen model, **not an
experimentally isolated attribution** of the 318,422-byte difference. This
campaign changes boundaries and observes the outcome; it does not separately
ablate nonstationarity, capacity clearing, and arithmetic termination.

### This is not just saving headers

With F frames, physical length is `72 + 32*F + sum(inner_block_bytes)`.
Each inner block already includes a 32-byte header, so fixed headers total
`72 + 64*F`; termination and padding remain in the arithmetic payload.
For 128 versus 512 KiB, fixed headers shrink from 27,464 to 6,920 bytes:
only **20,544 bytes**, or **1.2235%** of the 1,679,128-byte improvement.
The remainder is the changed coded payload and its termination/padding.

The 4 MiB configuration has 968 fixed-header bytes. Continuous mode has only
96, yet still loses to it in total size; metadata cannot explain that reversal.

## Timing uncertainty and RAM interpretation

Hardware: Snapdragon X1E80100, 12 logical processors, Windows ARM64; Zig 0.14.1,
C99 `-O3` release builds. The machine is shared, with no CPU affinity, clock
locking or cache flush. All trials, including slow ones, are retained.

| Configuration | Encode observed range MB/s | Decode observed range MB/s |
|---|---:|---:|
| 128 KiB, 1 worker | 3.189-3.242 | 3.372-3.415 |
| 128 KiB, 12 workers | 13.703-26.291 | 13.912-21.459 |
| 512 KiB, 12 workers | 16.665-27.681 | 16.910-24.795 |
| 1 MiB, 12 workers | 13.560-14.750 | 13.742-15.849 |
| 2 MiB, 12 workers | 15.331-21.106 | 14.013-26.012 |
| 4 MiB, 12 workers | 5.141-13.790 | 12.197-15.911 |
| Continuous, 1 worker | 3.950-4.022 | 4.130-4.221 |

The 4 MiB encoder's 5.141 MB/s trial is not discarded. These large parallel
timing spreads make speed rankings provisional; no significance claim is made
for differences between parallel frame sizes. Four MiB framing also leaves only
14 jobs for 12 workers, reducing scheduling granularity, but the experiment
does not isolate that effect from shared-machine variation.

Peak RAM is `GetProcessMemoryInfo.PeakWorkingSetSize` for the completed native
process before its handle is closed, not sampled host-Python memory. It includes
resident code, model pages and native buffers. It is not model-only bytes or
peak virtual commit. Continuous mode used approximately 32.29 MB, and 4 MiB
parallel mode peaked at approximately 239.45 MB. The old 15.94 MB single-worker
number was a small-frame process measurement, not proof that the full context
model's resident footprint could never grow.

## Reproducibility and evidence

Input SHA256:
`4d5d4124660191520581a86122061f2a8b78b4f2552e2ad308e1bf29aef30436`

Brotli reference SHA256:
`4abc09f7e8240ccaea099d7e4a252357dd88ce21aec4cc0dcfca07641a29edfe`

Zstd reference SHA256:
`93422cf8c5b5f6d612e8762962289894779a93db938745392db79aa826f99305`

The same corpus contains 32 complete supplied Gutenberg bodies, each once,
across eight languages. It is English-dominated (50,005,881 of 56,077,044 bytes).
This is the exact prior corpus, **not a new held-out generalization sample**.
Do not derive a corpus-wide p-value by treating its frames as independent books.

Every trial restores the exact input length and SHA256; repeated encodes are
byte-identical. The 1- and 12-worker 128 KiB controls are identical to one
another and retain the prior archive's entire frame/footer body. Only the outer
version/header CRC differs from the old version-1 file. Independent first,
middle and last block re-encodes agree for each framed configuration, using
the original frozen DLL where the block fits its 1 MiB policy.

Release and UBSan suites cover boundary sizes, corruption, threading and
capacity-reset behavior. A separate 2 MiB Python comparison changes only
in-memory size guards: its arithmetic payload equals the continuous payload,
and ARM64/x64 continuous archives agree. The evidence and byte hashes are
retained, not substituted with estimated entropy.

One harness issue occurred: a stage logger's `name` parameter collided with
the trial's `name` keyword after the first complete trial had been saved.
Only that logger argument was renamed. The codec binaries, settings and timed
measurement code did not change; the saved trial was retained, not repeated or
discarded. Both freeze manifests, the amendment and the original harness source
are included. Earlier reference-test/tooling corrections also remain in the
stage journal and logs.

`scaling-benchmark/tmp/stages.jsonl` preserves stages; `trials/*.json` preserves
all raw measurements; `scoreboard.csv` and `analysis.json` preserve derived
numbers. All seven physical `.bin` archives are supplied in two evidence ZIPs.
The code kit contains C sources, generated adapters and generator, ARM64
executables, correctness binaries, Python tests/harnesses, documentation,
metadata and verification samples. ZIP inventories contain per-member hashes.
Extract all bundles into the same root as the earlier corpus/reference bundles.
The unchanged full corpus and baseline archives are not duplicated here.

## Conclusion

The framing penalty is substantially recoverable without changing the model:
**512 KiB crosses both reference sizes; 4 MiB gives the smallest tested archive**.
Continuous streaming works with bounded memory, but it is neither the smallest
nor the fastest configuration. These results establish a useful engineering
tradeoff on this exact corpus, not a new general compression breakthrough or
proof that native decode throughput matches Brotli/Zstd.
