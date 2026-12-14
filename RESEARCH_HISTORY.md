# Research history: successful and rejected efforts

This is an evidence index, not a claim that each experiment was successful.
Earlier hypotheses remain as historical records; the later novelty audit
supersedes claims of a new compression principle.

| Stage | Implementation and report | Retained results |
|---|---|---|
| Keyed integer prediction | `keyed_innovations.py`, `research.md` | Synthetic ablations in the script/report; poor generalization to prose |
| Dynamic grammar plus context | `grammar_context.py`, `grammar_prototype.md` | `grammar-benchmark/development.json`, `evaluation.json`, `frozen.json`, `scoreboard.csv` |
| Grammar removal / v1 | `context_v1.py`, `context_findings.md` | `context-benchmark/results`, scoreboards and v1 freeze |
| Aging refinement / v2 | `context_v2.py`, `diagnose_context.py` | `context-benchmark/analysis.json`, diagnosis and paired timing; not promoted |
| C99 optimization | `context_native.c`, `native_context.py`, `native_report.md` | `native-benchmark/measurements`, hotspot reports, initial/pre-cache C snapshots, release/UBSan logs |
| Frozen C99 v1 / prose study | `context_v1_native.c`, `context_v1_cli.c`, `prose_findings.md` | `prose-benchmark`, preregistration, exact statistics, source metadata, architecture/interoperability evidence |
| Parallel framing | `context_v1_framed.c`, `framed_spec.md`, `framed_findings.md` | `framed-benchmark/results`, `trials`, freezes, audits and `tmp` stage/test logs |
| Frame-size sweep / continuous stream | `context_scaling_*.c`, `generate_scaling_sources.py`, `scaling_findings.md` | `scaling-benchmark/trials`, scoreboards, original/amended freezes, corrected harness snapshot and logs |
| Novelty audit | `CONTEXT_NOVELTY_REVIEW.md`, `CONTEXT_README.md`, `novelty_probe.py` | Core identified as known PPM method-D-style modeling |

The scaling harness initially failed in a logging call after saving its first
trial. Its original source and logging-only correction are both retained.
The timed codec and frozen settings did not change; the saved first trial was
not discarded. Other failed test/acquisition attempts likewise remain in logs.

## Final non-ngram invention gate: rejected before implementation

A later candidate used a modular signed-area recurrence. For byte features
`f_i(b) = bit_i(b XOR 32)` and modulus `M = 65536`, it proposed:

```text
A_ij' = (A_ij + U_i*f_j(b) - U_j*f_i(b)) mod M
U_i'  = (U_i + f_i(b)) mod M
```

The area update uses the old `U`. With `z = space`, `a = !`, `b = "`, the
histories `z^k a z^k b z^k` and `z^k b z^k a z^k` have equal contiguous
substring counts through length `k+1`, and equal trailing `k` bytes, but their
`A_01` states are `+1` and `-1`.

This proves only a separation from those bounded contiguous statistics.
Expansion exposes the limitation:

```text
A_ij = sum over r<s of
       (f_i(x_r)*f_j(x_s) - f_j(x_r)*f_i(x_s)) mod M
```

That is a modular projection of the known antisymmetric second-level path
signature (twice signed area), and a weighted all-gap pair statistic. It does
not establish categorical separation from skip-gram representations. Replacing
it with integer reservoir shifts/clipping would also encounter existing work.

The novelty gate therefore failed. **No prototype, Alice archive, timing or
BPC measurement exists for this proposal.** There is no missing successful
"new algorithm" implementation to publish.

Primary references:

- Chevyrev and Kormilitzin, *A Primer on the Signature Method in Machine
  Learning*, section 1.2, equation (12):
  <https://arxiv.org/abs/1603.03788>.
- Kleyko et al., *Integer Echo State Networks*, section III, equation (5):
  <https://arxiv.org/abs/1706.00280>.
- Goyal et al., *DeepZip*, recurrent prediction with arithmetic coding:
  <https://arxiv.org/abs/1811.08162>. Its offline transmitted weights are not
  the same as a causally adapted online readout.

## Reading the evidence

The benchmark directories contain retained textual results, not the complete
external datasets, old binaries or their archives. `publication-manifest.json`
records precisely what was exported, redacted, and excluded. Old reports that
refer to ZIP deliveries describe the original local deliverables, not a claim
that those ZIPs are in this Git repository.
