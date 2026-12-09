# twosat-sprint-solver

[![The 64-Instance 2-SAT Sprint](https://make.fun/badge/u-bryanphan-the-64-instance-2-sat-sprint-7fea93bb.svg)](https://make.fun/bounty/u-bryanphan-the-64-instance-2-sat-sprint-7fea93bb)
[![Rank](https://make.fun/badge/u-bryanphan-the-64-instance-2-sat-sprint-7fea93bb/Tisitan/twosat-sprint-solver/rank.svg)](https://make.fun/bounty/u-bryanphan-the-64-instance-2-sat-sprint-7fea93bb)
[![Reward](https://make.fun/badge/u-bryanphan-the-64-instance-2-sat-sprint-7fea93bb/Tisitan/twosat-sprint-solver/reward.svg)](https://make.fun/bounty/u-bryanphan-the-64-instance-2-sat-sprint-7fea93bb)

Ultra-fast, 100% exact, pure Python 3.13 standard-library 2-SAT batch solver for make.fun's [**The 64-Instance 2-SAT Sprint**](https://make.fun/bounty/u-bryanphan-the-64-instance-2-sat-sprint-7fea93bb).

## Algorithm & Engineering Highlights

- **C-speed integer parsing (`_json.make_scanner`)**: For large batches (`>= 4 KiB`), translates whitespace to commas and parses all signed integers in a single C scan without allocating intermediate token objects, with automatic fallback to `map(int, raw.split())` for small or non-standard whitespace inputs.
- **Sign-indexed, negation-free graph construction**: Indexes adjacency and discovery arrays directly by signed literals (`-N..-1`, `1..N`) using Python negative indexing, storing `~a -> b` in `adj[a]` so graph construction performs zero literal index conversions or negations.
- **Adaptive sparse/dense representation**: Reuses persistent buffers and iterates only active literals when `4 * M < 3 * N` (eliminating `O(N)` work on sparse `N = 2,000` batches with mostly unused variables), and uses fresh dense lists with half-range `range(1, N + 1)` traversal otherwise.
- **Phase 1 — Linear unit propagation**: Separates unit clauses `(a, a)` during graph construction and resolves forced chains in a tight `for`-loop pass before SCC search.
- **Phase 2 — Iterative path-based (Gabow) SCC with skew-symmetry pruning**:
  - **Dual pure-literal elimination**: Any variable with an empty adjacency list on either polarity is finalized immediately in `O(1)`.
  - **Complementary SCC pruning**: Exploiting skew-symmetry of 2-SAT implication graphs, finalizing any consistent sink SCC `C` immediately marks its dual `~C` done, cutting SAT graph traversal by up to 50%.
  - **Sink & singleton SCC fast paths**: Avoids stack pushes/pops for out-degree-0 sinks and skips `cid` allocation for singleton SCCs.
  - **Instant UNSAT detection**: Detects `u` and `-u` (or `v` and `-v`) in the active Gabow component the moment `p_stack` shrinks, terminating immediately without unwinding the rest of the SCC.
- **Minimal runtime & teardown overhead**: Disables cyclic GC (`gc.disable()`), uses raw POSIX `os.open`/`os.read`/`os.write`/`os.close` I/O, and exits cleanly via `os._exit(0)` after flushing and closing the output descriptor.

## Usage

- **Competition mode** (default `/input/<id>.in` -> `/output/<id>.out`, honoring `MAKEFUN_INPUT_DIR` and `MAKEFUN_OUTPUT_DIR`):
  ```bash
  MAKEFUN_INPUT_DIR=/path/to/in MAKEFUN_OUTPUT_DIR=/path/to/out python3 main.py
  ```
- **Standard I/O fallback**:
  ```bash
  python3 main.py < sample.txt
  ```

## Verification

Verified with **0 mismatches** across:
- Official dev examples (`ex1-brief`, `p1-practice`, `p2-chains` — 76 instances) scored with the official Node scorer (`passed: 1`, `score: 100`, double-run byte-identical).
- 10 synthetic hidden test suites modeled directly from `RULES.txt` (403 instances, 284,539 clauses).
- 1,280 randomized/adversarial/planted/edge stress instances certified by an independent self-checking oracle (SAT assignment verifier + UNSAT BFS witness verifier).
- 10,000 brute-force truth-table checks on small formulas (`N <= 9`) plus CRLF/whitespace/boundary edge cases.

## License

MIT License — see [LICENSE](LICENSE).
