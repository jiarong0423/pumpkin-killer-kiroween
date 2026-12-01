# Full-Suite Re-Run on Post-`b81b834` Code (2026-11-30)

Sanitized summary of the full verification run executed on 2026-11-30 (10:10–12:30 CST) against the exact code blobs shipped in public commit `b81b834` (`index.html`, `scripts/pk_relay.py`, `scripts/test_pk_relay_limits.py`, `scripts/test_page_relay_pair.js`, and regenerated `sw.js` cache `pk-b83f20a689`).

| Scope | Result |
|---|---|
| Full batch suite (`scripts/run_full_suite.sh`, incl. `sim_team_headless.py`) | `206 / 206 PASS` |
| Local-socket tests (skipped in batch, run individually) | `14 / 14 PASS` |
| End-to-end local check (`e2e_local.py`) | `PASS` (output hash `2f792252...`) |
| Feature & room browser checks (`features.mjs`, `room.mjs`) | `76 / 76 PASS`, `32 / 32 PASS` |
| Two-player monkey tests (seed 3 × 3 + 11 additional seeds) | `3 / 3 PASS` + `11 / 11 PASS` |

**Scope & caveats:** During the browser monkey/room phases, the local RSS guard initially paused at a 3.5 GB cap (`room.mjs` and `room_03_run1`) and passed after re-running (`room.mjs` under 3.5 GB; two-player monkey runs under a 4.5 GB cap, peak 3,761 MB, 66–71% free system memory). This run did not re-test single-player 24-seed monkey, fine-grid flight parity, real phones, or the live hosted site.

Note: Later edits after `b81b834` modified documentation, 3 source comments in `index.html`, font filenames (`*-v2.woff2` for cache-busting, verified by `scripts/test_fonts.py` and `scripts/test_pwa_files.py`), and `sw.js` (`make_sw_precache.py --check`), without changing game rules or relay logic.
