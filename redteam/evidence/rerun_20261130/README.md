# Full local check of the release tree with the 2026-11-29 fixes (run 2026-11-29 to 11-30)

Tree: the public commit `e4204ed` plus every item of the 2026-11-29 sync list (relay aim check, page clamp, tests, wording). Run on the owner's Mac, one process at a time, by the same runner as `redteam/evidence/rerun_20261129/heavy_run.py` (memory guard per process tree; headless-Chrome tests allowed 3.5 GB).

| Check | Result | File |
|---|---|---|
| `scripts/run_full_suite.sh` file lists (every `test_*.js`, every socket-free `test_*.py`, `sim_team_headless.py`) | 206 PASS, 0 FAIL. `sim_team_headless.py` first hit the runner's 300 s limit (302.1 s; earlier runs took about 242 s) and passed when re-run with a 900 s limit | `full_suite_synced.log`, `runs_synced.jsonl` |
| The 14 local-socket tests, one by one | 14 PASS | `runs_synced.jsonl` |
| `scripts/e2e_local.py` (1v1, 2v2, 3v3 through the real relay) | PASS | `frt_e2e_local.py.txt` |
| Real-Chrome feature matrix (attacks, all 8 ultimates by the real button, Shield Wall block, items, defend, move, settings, weather, wind, button spam; any HTTP error fails a case except the optional `/ai/health` probe, which the page treats as "not configured") | 75 of 76. The one left, `F-SET-friends-open-match`, taps "Play with friends" during a match; that row is hidden during a match and `F-SET-friends-row-match` passes | `frt_features.mjs.txt` |
| Two real browsers and the real relay (mirror, ultimates, judge, reconnect, offline, reload, spam) | 30 of 32. The two left, `R-FRIENDS-midmatch-*`, are the same hidden row ("row not tappable (fixed)") | `frt_room.mjs.txt` |
| Page vs engine flight parity, full grid | 67,456 shots, 0 mismatches (run before the last relay edit; the parity script does not use the relay) | `parity_full_grid_synced.txt` |

Seeded monkey runs (solo 24 seeds x 400 steps, room 12 seeds x 220 steps) ran on the same tree before the last relay edit: 34 of 36 passed. Solo seed 16 stops at step 394 on a Chrome touch-dispatch timeout, identically on the unmodified `e4204ed`. Room seed 3 sometimes raises the "claimed landing differs" warning at step 140 while both pages keep identical health for every unit; the cause is not settled.
