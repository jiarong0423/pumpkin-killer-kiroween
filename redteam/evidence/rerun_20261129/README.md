# Re-run of the public numbers on the release tree (2026-11-29)

Tree: `git archive e4204ed` of the public repository (the commit on GitHub), run one process at a time on the owner's Mac by `heavy_run.py` (copy here), with a per-process memory guard: the same file lists and skip rule as `scripts/run_full_suite.sh`, one process per test, a 300 s limit per test (1,200 s for the parity grid); the job stopped twice on runner guards and was resumed, so the records come from three resumed runs of the same runner (`runs_e4204ed.jsonl`, `ended` field). Two test variants added by the reviewer were skipped (`SKIP` lines in `runs_e4204ed.jsonl`).

| Claim in README / JUDGES | Result | File |
|---|---|---|
| `zsh scripts/run_full_suite.sh` gives 205 PASS, 0 FAIL, 14 skipped local-socket tests | 205 PASS, 0 FAIL; the 14 local-socket tests pass one by one | `runs_e4204ed.jsonl` (one record per process); `full_suite_e4204ed.log` is the same records in the `run_full_suite.sh` line format |
| Page vs engine flight parity, 67,456 shots | `shots per direction 67456`, `page/engine + mirror mismatches 0` (full grid, 503 s) | `parity_full_grid_e4204ed.txt` |
| Computer hit rates | easy 0.141, normal 0.319, hard 0.486; two runs, same output hash | `hit_rates_rel_1.txt`, `hit_rates_rel_2.txt` |
| Public-view learning check | mean miss 362.1 px (rounds 1–5) → 290.3 px (rounds 6–10); two runs, same output hash | `eval_learning_rel_1.txt`, `eval_learning_rel_2.txt` |
| Seeded properties | all 6 properties passed | `properties_rel.txt` |

`python3 -B scripts/check_public_numbers.py --parity ... --suite-log ... --hit-rates ... --learning ...` with these files checks the quoted numbers against the public text.

Note: on 2026-11-29 22:3x the 221 local export paths in `runs_e4204ed.jsonl` were replaced by `<export of e4204ed>` (release boundary) and `SHA256SUMS` was recomputed; nothing else in the records changed.
