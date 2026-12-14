# CTX1: PPM-based lossless text compression

CTX1 is an experimental, standalone C99 compressor for natural-language text.
It combines established prediction by partial matching (PPM) with a custom
checked container, bounded model storage, and parallel processing of independent
frames. It is an engineering implementation of known compression techniques,
not a claim to have invented a new compression principle.

## In plain English

The compressor learns which bytes tend to follow short pieces of text. It first
looks at the previous four bytes. When that context cannot explain the next
byte, it tries shorter contexts. The decoder learns the same statistics while
reconstructing the file, so a separate trained model or grammar does not need
to be shipped.

Brotli and Zstd rely heavily on finding repeated strings and recording where to
copy them from. CTX1 instead spends more work predicting individual bytes.
This can help on some prose, even without long exact repetitions, but the
decoder must perform the prediction work too. Brotli also uses context modeling;
the distinction is the overall modeling strategy, not "prediction versus no
prediction."

The implementation provides independent frames for multi-core encoding and
decoding, plus a single-worker continuous mode. Larger frames let the learned
statistics survive longer. **A 4 MiB frame still uses a four-byte prediction
context; it is not a four-megabyte context or a language-understanding model.**

## Measured result, with its limits

On one frozen 56,077,044-byte multilingual corpus, the 4 MiB / 12-worker
configuration produced a complete **14,287,264-byte** archive:

| Reference | Reference bytes | CTX1 reduction |
|---|---:|---:|
| Brotli -q 11 | 15,262,990 | 6.39% |
| Zstd -19 | 15,470,843 | 7.65% |

These are physical archive sizes including headers and checksums, not entropy
estimates. On the tested Windows ARM64 machine, median encode/decode throughput
was 12.85/15.44 MB/s using 12 workers, with a maximum observed encoder/decoder
process peak of 239.45 MB. Shared-machine timing varied substantially.

The defaults are **not** this winning configuration: the default 128 KiB frames
produced 16,899,379 bytes on the same input, larger than both references.
The benchmarked 4 MiB setting is selected explicitly:

```powershell
.\scaling-benchmark\bin\ctx1-scale.exe encode --threads 12 --chunk-kib 4096 input.txt output.bin
.\scaling-benchmark\bin\ctx1-scale.exe decode --threads 12 output.bin restored.txt
```

Outputs must be new paths. See `SCALING_README.md` for platform/build details
and `scaling_findings.md` for all trials and configurations.

This result does not establish universal superiority, leadership over other
PPM implementations, or production readiness. A comparison with modern PPMd
remains missing. The corpus is English-dominated; source-code/log compression
and speed-critical decompression are not established strengths.

## Technical lineage

The model uses bounded order-4 byte contexts, escape/backoff with prediction
exclusion, method-D-style half-count probability estimation, and integer
arithmetic coding. These mechanisms have substantial prior art:

- [Cleary and Witten, 1984: original PPM](https://doi.org/10.1109/TCOM.1984.1096090).
- [Howard, 1993: PPM method D, section 4.3.2](https://cs.brown.edu/research/pubs/techreports/reports/CS-93-28.html).
- [Teahan: probability estimation, exclusions and count scaling](https://cotty.16x16.com/compress/peppm.htm).

Our contribution is the particular implementation, reproducible measurements,
and integration of these choices. See `CONTEXT_NOVELTY_REVIEW.md` for the
claim-by-claim audit. "PPM method D" identifies an estimator; it does not mean
this format is compatible with Shkarin's PPMd or with 7-Zip archives.

## Short pitch

> CTX1 is an experimental text compressor that combines classic PPM prediction
> with a standalone native implementation and parallel framing. On our frozen
> 56 MB corpus, its 4 MiB configuration produced archives 6.39% smaller than
> Brotli-11 and 7.65% smaller than Zstd-19. It explores a practical
> size-versus-decode-cost tradeoff, not a new compression principle.
