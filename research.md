# Keyed innovations: a falsifiable lossless codec for JSON logs

## 1. Bottleneck: which prediction is missing?

**Target:** byte-exact JSON Lines. **Hypothesized winning subpopulation:** interleaved telemetry from recurring entities, with two or more integer counters driven by the same event. This distinction matters: authentication messages and access logs are JSON logs too, but need not have this structure.

Suppose device 7 last reported `(1000, 9000, 4000)`. After intervening records from other devices it reports `(1013, 9013, 4014)`. Its innovations are `(13, 13, 14)`. Once the first `13` is known, the other *changes* can be described by `(0, 1)`. Neither the decimal substrings nor the absolute counter levels need be similar. The useful context is the intersection of two relationships: **previous row for this entity** and **another field in this row**.

**Modeling versus coding.** For a true source distribution $P$ and a model $Q$, expected ideal coding length is $H(P)+D_{\mathrm{KL}}(P\Vert Q)$ in bits. Improving the bit writer cannot remove the divergence term. If $C$ is an available context and $Z$ is an omitted predictor, the ideal gain from knowing $Z$ is $H(Y\mid C)-H(Y\mid C,Z)=I(Y;Z\mid C)$. A bounded byte-context model can leave that information unused when the previous related row is distant and decimal carries change several byte positions. This is a mechanism, **not** a proof of an intrinsic plateau in Zstd, Brotli, or LZMA2: a full byte prefix already contains the history. Nor is there one entropy gap for all JSON logs.

**Quantitative hypothesis.** Let one leader change $U$ be uniform on $b$ bits. Let each of $f$ followers change by $U+E_j$ modulo $2^b$, with independent errors and known previous entity state. Each follower is marginally uniform; given the leader its uncertainty is exactly $H(E_j)$. The gain over coding all changes independently is

$$
\frac{\sum_{j=1}^f [b-H(E_j)]}{\ell}
\quad\text{bits per original input byte,}
$$

where $\ell$ is mean record length in bytes. At $b=21$, three followers, error probabilities $(1/32,15/16,1/32)$ for $(-1,0,+1)$, and $\ell\approx118.24$, the ideal headroom is **0.523 bits/input byte**. This compares two specified models, not the codec against an unknown Shannon limit. The benchmark uses ordinary signed differences rather than wraparound; the formula is exact for the modular thought experiment, not a promised archive size.

## 2. Three competing hypotheses

| Candidate | What the decoder learns | Distinct prediction |
|---|---|---|
| **A. Record grammar** | One production made of literal byte spans interleaved with integer slots; each slot has an independent magnitude stream. | If surface syntax dominates, the grammar should capture most of the gain even when counter movements are shuffled. |
| **B. Categorical context mixture** | Four byte-probability experts: field/byte position; preceding residual byte; previous same-entity residual byte at that position; and the full current leader change as a categorical context. Mix their sequence probabilities with equal initial weights. Use keyed temporal changes as input and bounded, decoder-synchronized count tables. | Repeated categorical contexts or a small residual alphabet should let the mixture improve on independent temporal prediction. An unseen, high-cardinality leader is its stress case. |
| **C. Keyed innovation lifting** | A bounded entity cache and a directed, acyclic choice of arithmetic predictors across fields. Predict a follower's change by a previously reconstructed field's change. | On shared shocks, cross-field **change** differences should beat both temporal differences and same-row **level** differences; destroying only the shock alignment should remove that advantage. |

These are competing explanations, not claims that grammars, differencing, or cross-channel prediction are new. Relevant prior art includes [CLP for JSON logs](https://docs.yscope.com/clp/main/), [Sprintz](https://arxiv.org/abs/1808.02515), and [FLAC inter-channel decorrelation](https://www.rfc-editor.org/rfc/rfc9639.html). The research claim here is about the *combination and its measurable incremental gain*, not priority.

## 3. Reviewer #2: kill two

| Candidate | Ratio opportunity and failure case | Decode versus encode; RAM | Does the description pay for itself? |
|---|---|---|---|
| **A** | Reusing $T$ literal bytes across $r$ rows avoids $8(r-1)T$ literal bits versus verbatim, **before** slot coding and metadata. Strong against raw; not a new advantage over a generic codec that already predicts punctuation. Independent slots cannot exploit the modeled $f[b-H(E)]$ shared-shock bits/row. | Linear scan and emission both ways. One stencil plus block-local column buffers, $O(N+rk)$ space for a block of $N$ input bytes and $k$ slots. | Pay for all literals, lengths, group widths, and framing. A single changing opaque string can prevent stencil reuse. **Eliminate as the research winner; retain as a control.** |
| **B** | Its incremental gain over a reference model is the sum of $\log_2(Q_{\rm mix}(y_t)/Q_{\rm ref}(y_t))$ divided by input bytes. With four experts the ideal mixture costs at most 2 bits more than its best whole-sequence expert; that does not make any expert good. At 1,024 IID uniform 21-bit leaders, the next full-leader context has at most $1023/2^{21}$ probability of a prior match in the block. The categorical expert does not generalize “copy this new magnitude.” | Both sides evaluate/update four distributions per symbol; linear with fixed alphabet, but decoder does model work on every byte. Four tables of 4,096 contexts × 256 two-byte counts cost **8 MiB**, before tags or entity history. | No transmitted count table if updates, rescaling, and eviction are deterministic. Cold starts still cost real coded bits. **Eliminate for this experiment**, not for small-alphabet logs. Adding an arithmetic-copy expert would import the central idea of C. B was not benchmarked. |
| **C** | Up to the conditional-information opportunity in phase 1 under its assumptions. Unrelated changes, unseen keys, and cache collisions destroy it. High-magnitude outliers also raise the packing cost of their whole group. | Encoder tries keys and field parents; decoder executes one selector per field without search. Fixed 256-row cache, at most **24 KiB of int64 values** in a packed implementation, plus block buffers. Python object RAM is larger. | Charge a selector per slot, key index, literal stencil, every group width, padding, and frame. Choose the shorter **actual byte sequence** or store raw. **Retain.** |

There is no Shannon violation: for a fixed history and predictor tree the integer map is triangular and invertible. It changes what a cheap, factorized code can predict, not joint entropy. A raw escape caps expansion at the file and frame overhead; it does **not** guarantee good compression on the escaped data.

## 4. KIC1 architecture

**Block construction and data structures.** Read up to 1,024 newline-terminated chunks and 262,144 source bytes per block; a line longer than the byte cap is split. The encoder scans bytes without parsing and reserializing JSON. Quoted strings are skipped with escapes intact. Canonical decimal signed-int64 tokens outside strings become slots. Floats, exponents, `-0`, out-of-range integers, and all other bytes stay literal. This is a lossless lexical transform, not a JSON validator. Use the model only if every chunk has the same vector of literal spans and 1–12 slots. Different whitespace, key order, line endings, or opaque strings are never normalized. A stencil mismatch makes this implementation store the whole block raw.

For each trial key slot $q$ among the first four numeric slots (or all slots if fewer), use a fresh 256-entry direct-mapped cache. Entry `tag mod 256` holds a previous row; its key field is the full signed tag. A miss or tag mismatch supplies an all-zero previous row. Compute $d_j=x_j-p_j$ from that row. The key is always absolute. Each other slot $j$ selects one residual for the entire block:

| Selector byte | Residual sent | Decoder reconstructs $x_j$ as |
|---|---|---|
| `0` | $x_j$ | residual |
| `1` | $d_j$ | $p_j+e$ |
| `2+i` | $x_j-x_i$ | $x_i+e$ |
| `2+k+i` | $d_j-d_i$ | $p_j+(x_i-p_i)+e$ |

Here $e$ denotes the residual and $i<j$, $i\ne q$. Read the key from its absolute column before reconstructing any field; the key need not be slot zero. Replace the cached row only after reconstructing the entire current row. The directed parent constraint prevents cycles. For a fixed key, parent **values** do not depend on how their columns were encoded, so minimizing each column's actual payload length independently minimizes the whole modeled block for that key. Test all candidate keys, then take raw on a size tie. Use exact arithmetic: an int64 subtraction can require 65 signed bits, and a difference of two such changes can require 66.

**Exact wire format.** No trained dictionary, external compressor, implicit platform endianness, or checksum. Integers in headers are unsigned little-endian.

| Order | Contents |
|---|---|
| File | ASCII `KIC1`; zero or more blocks; single byte `FF`; physical EOF. |
| Block | `mode:u8, N:u32, P:u32`, then exactly `P` payload bytes; `1 <= P <= N <= 262144`. Mode `00`: `P=N` verbatim bytes. Mode `01`: modeled payload below. |
| Model prefix | `r:u16, k:u8, q:u8`, then `k` selector bytes in original slot order. Then `k+1` literal spans, each `length:u32, bytes[length]`. Then `k` residual columns in original slot order. |
| Residual column | Divide the `r` residuals into groups of 32; the last contains exactly the remaining `m` values. Map $e\ge0$ to $2e$, otherwise to $-2e-1$. Emit `w:u8`, the bit length of the group's maximum mapped value (0–66). Emit exactly $\lceil mw/8\rceil$ bytes: value 0 in the low `w` bits, then value 1, and so on, least-significant byte first; unused high bits zero. Width zero has no data bytes. |
| Restoration | Alternate literal spans with canonical ASCII decimal reconstructed integers; append the last span on each row. Reject invalid dimensions, selectors, widths, padding, lengths, integer overflow, trailing data, and truncation. No integrity guarantee against valid-looking bit flips. |

If $T$ is the total literal-span size, the modeled payload length is **exactly** $8+5k+T+\sum_g(1+\lceil m_gw_g/8\rceil)$ bytes, summing over every group of every column. Select it only if shorter than $N$. The common frame is 9 bytes; the file costs 5 additional bytes including its terminator. This is the break-even rule, not an entropy estimate.

**Complexity.** With $a=\min(k,4)$ candidate keys, compression is $O(N+a r k^2)$ per block; decompression is $O(N+rk)$, including output. Both use $O(N+rk+256k)$ auxiliary space in this buffered reference implementation with fixed-width source values. With format caps, both times are linear in total input/output size. Search is entirely encoder-side. A native encoder can score groups using widths without materializing every trial payload; the Python code favors clarity instead.

## 5. Falsification and measurements

**Test design.** Seed 2027, 4,096 rows, 32 interleaved devices, four counters with independent large initial offsets. On each row one uniform 21-bit shock drives all counters; three have independent rare unit errors. For the matched negative control, shuffle each follower's increments **within its own device**. This preserves entity order, starting offsets, per-device/per-field increment multisets, and final counters, but breaks row-level alignment. Both inputs happen to have the same byte length. A second synthetic control varies opaque trace strings. An unmodified public access-log prefix tests the loss of stencil coverage.

**Complete archive sizes, bytes; smaller is better.** `No lift` has the same key search, absolute, temporal, and same-row level predictors, framing, and packing. The only disabled selector is the change-of-change predictor. Baselines each see the whole original byte stream as one file, not pretransformed data. Reported baseline sizes are the best of Zstd 1.5.7 levels 3/9/19/22 (one-shot frames), XZ/LZMA2 presets 6/9/9-extreme (CRC64), and Brotli 1.2.1 qualities 5/9/11. External codecs were used only to measure competitors.

| Input | Original | Structure only | Levels allowed | Temporal allowed | No lift | **KIC1 full** | Zstd | XZ/LZMA2 | Brotli |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Coupled counters | 484,324 | 102,421 | 100,877 | 55,413 | 55,413 | **27,393** | 67,319 | 69,564 | 67,598 |
| Matched shuffle | 484,324 | 102,421 | 100,877 | 55,413 | 55,413 | **55,097** | 67,246 | 69,820 | 67,745 |
| Opaque trace strings | 356,352 | 356,393 | 356,393 | 356,393 | 356,393 | **356,393** | 69,345 | 71,916 | 70,718 |
| Public NGINX prefix | 238,963 | 238,977 | 238,977 | 238,977 | 238,977 | **238,977** | 6,455 | 6,096 | 6,339 |

**What survived.** On the coupled input, allowing the proposed predictor saved **28,020 bytes**, from 0.9153 to **0.4525 bits per original byte**. All four blocks chose the device as key and the first counter's innovation as parent for all three followers. On the matched shuffle the incremental saving was only **316 bytes**, or **0.0052 bits/input byte**. Beating Zstd even on the shuffle is not evidence for the lifting hypothesis: the no-lift model already does that. Illustrative CPython 3.12.10 ARM64 speeds on the coupled fixture were **2.10 MiB/s encode, 17.65 MiB/s decode**, medians of three in-memory runs after one warm-up, measured in original bytes. These are prototype speeds, not a speed win over native codecs.

**What failed.** The NGINX prefix was stored as one raw block; changing nonnumeric values defeated the common stencil. The generic compressors produced archives **roughly 37–39 times smaller**. Thus there is evidence of a shared-change opportunity in the constructed workload and direct counterevidence to proposing KIC1 as a general JSON-log replacement. No real telemetry win, state-of-the-art result, or invention priority has been established.

**Reproduce.** The companion `keyed_innovations.py` needs Python 3.11+ and no dependencies. `pack`/`unpack` stream blocks; `bench` holds its input in memory and checks byte-for-byte reconstruction for every ablation. Output file paths must not already exist.

```powershell
python .\keyed_innovations.py
python .\keyed_innovations.py bench .\my-log.jsonl
python .\keyed_innovations.py sample coupled .\coupled.jsonl
python .\keyed_innovations.py pack .\coupled.jsonl .\coupled.kic
python .\keyed_innovations.py unpack .\coupled.kic .\restored.jsonl
```

Public fixture: first 1,024 lines, with original line endings, of [`elastic/examples`' NGINX JSON log](https://github.com/elastic/examples/tree/master/Common%20Data%20Formats/nginx_json_logs), Git blob `52e5e22da5ecd7e89e85921d69549e1ee82a95a4`. No fixture files or baselines are needed to run the synthetic benchmark.

**Next go/no-go experiment:** freeze this version, obtain telemetry from at least three independent counter-producing services, and keep whole services/days together rather than randomly splitting rows. Report raw-block coverage, full-minus-no-lift savings, and complete byte counts versus the best generic baseline **and a structured-log competitor**. A suggested continuation gate is a pooled gain of at least 0.1 bits/input byte over no-lift and a smaller archive than the best generic baseline on at least two of three unseen services. Failure means reject the practical hypothesis for those workloads, not retune on the test set.
