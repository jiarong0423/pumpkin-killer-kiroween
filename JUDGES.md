# Judges' guide

Every claim here has a path and a command; run commands from the repository root. The game is described in `README.md`; the full, honest account of how Kiro was used is `docs/KIRO_USAGE_20261116.md` (read that first). Note: the public repository is a privacy-cleaned snapshot of the development repository (528+ non-merge development commits, 115+ naming Kiro tasks); all published task briefs, result reports, and `.kiro/` artefacts are preserved here. Numbers below were recounted on 2026-11-26 and the test counts on 2026-11-27; the numbers that cite `redteam/evidence/rerun_20261129/` were re-run on 2026-11-29.

## The Kiro material at a glance

| Topic | What exists | Where | Reproduce |
|---|---|---|---|
| Specs | 32 spec folders with requirements, design and tasks, including the team battle spec | `.kiro/specs/` | `ls .kiro/specs` |
| Steering | 11 steering files (product, tech, rules, structure, assignment, art pipeline, UI aesthetics, UI settings...) | `.kiro/steering/` | `ls .kiro/steering` |
| Hooks | 7 hooks, all `PostFileSave`: constants sync, engine tests on save, orientation freeze on picture save, preload block check, ledger on result save... The hook log shows 176 save-triggered runs of the preload check | `.kiro/hooks/`, `docs/kiro_evidence/raw/hook_runs.log.txt` | `grep -c "hook fired: index.html saved" docs/kiro_evidence/raw/hook_runs.log.txt` |
| Custom agents | 8 agents (builder, tester, researcher, rules-reviewer, asset-inventory, daily-logger, committer, pk-player). Only some have recorded runs; the document says which | `.kiro/agents/` | `ls .kiro/agents` |
| MCP and power | Standard MCP server (stdio and Streamable HTTP `/mcp`) with **7 game tools + 4 room tools = 11 tools total** (`join_room`, `lock_hero`, `leave_room`, `wait_for_turn`), `PageJudgeRelay` (`scripts/page_judge_seat.js` running `index.html` inside Node.js for fair room judging) + Python engine (`claim` seats in 1v1–3v3 rooms, public view only), and a Kiro Power | `scripts/mcp_stdio_server.py`, `scripts/page_judge_seat.js`, `.kiro/settings/mcp.json`, `.kiro/powers/pumpkin-killer-seat/` | `python3 -B scripts/test_mcp_stdio.py` and `python3 -B scripts/test_mcp_invite_page.py` |
| Property-based tests | 6 seeded properties (non-negative damage, determinism, round hashes, weather bounds, flight termination, hero balance bands) + golden vectors shared by JS and Python; Task 179 surfaced 4 failures (2 code/model defects in timeline ordering and simulator balance, plus 2 flawed test assumptions on rounded-hash and fence flight; `docs/kiro_179_result.md`), all fixed in Task 181 (`docs/kiro_181_result.md`) | `scripts/test_properties.js`, `shared/determinism_golden.json` | `node scripts/test_properties.js` |
| Surfaces | Kiro CLI (task briefs through `kiro-cli chat`, later through the Agent Client Protocol with `scripts/kiro_acp_route.py`), the Kiro desktop app once (a hook run), Kiro Crew 0.12.2 (a read-only documentation audit). No record of Kiro Web | `scripts/kiro_route.py`, `scripts/kiro_acp_route.py`, `docs/crew_audit_usage_doc_result.md` | `ls docs/kiro_task_*.md \| wc -l` and `ls docs/kiro_*_result*.md \| wc -l` |

## How Kiro's output was checked

Every Kiro result is a report, not proof. A human-supervised main line re-ran results and recorded 38 verdicts in `docs/kiro_verified.json` (12 verified, 22 partly verified, 3 read-only, 1 not checked); 109 published result reports (195 task briefs) are preserved in `docs/`. Defects found by re-running (see `docs/KIRO_USAGE_20261116.md`): a golden file reported written but missing, a simulator rewrite that dropped 18 tests, a poison model that did not match the page, a deployment README that lost its release steps, a Smart-opponent ordering that made "pick option 1" stronger than the Normal opponent, and a relay turn order that skipped one team's turn from round 2. Safety nets built by Kiro tasks and used in later tasks: a recorded match transcript proven byte-identical before and after a refactor (`docs/transcripts/`), a mutation smoke test, and a numeric UI review (`docs/ui_review_20261116.md`).

## What was measured on the finished build

| Claim | Number | Reproduce or read |
|---|---|---|
| Hit judging (fence down, every power up to the maximum): the page's judgement equals the rule | 425,861 flight steps in six tracks, 0 false hits, 0 missed hits (62,788 steps, 14.7 percent, are area or returning weapons and exempt from the false-hit check) | `docs/hit_coverage_20261119.svg`, `python3 -B scripts/rerun_hit_coverage.py` (heavy, run once) |
| Page flights equal the engine's flights, with wind and weather | 67,456 left-to-right shots (16 wind/weather conditions, 9 distinct flights) equal the Python engine (hit and landing point within 1 px); the same shots right-to-left equal the page's own mirror; 0 mismatches. Not compared: landing points of the two bouncing weapons (knight, hunchback); for the bride's wave only "someone was hit" | `python3 -B scripts/rear_rear_weather_wind.py`, `docs/rear_rear_weather_wind_20261119.json`, re-run 2026-11-29 in `redteam/evidence/rerun_20261129/` |
| Team rules at 1, 2 and 3 units per side | 6,667 matches per size, 20 rule checks, 0 failures. A first run of the same simulation showed 4 failures in one check; all four were a rounding difference at the third decimal in the test's own reference (it summed differently from the engine and the page), and the four seeds pass after the reference was changed to sum the same way | `redteam/evidence/sim_team_full_run2_20261122_summary.txt` |
| Computer opponent levels, hits per throw | easy 0.141, normal 0.319, hard 0.486 (fixed seeds, 4 one-unit matches per hero per level) | `node scripts/test_page_ai_hit_rates.js` |
| Everything | `zsh scripts/run_full_suite.sh` gives `206 PASS, 0 FAIL` (plus the 14 skipped local-socket tests passing individually); all 8 hero ultimates work in rooms (`scripts/test_page_relay_pair.js`: 16 hero pairs between two real pages over an in-memory copy of the relay rules; each of the 7 thrown ultimates fires on both pages and the knight's Shield Wall arrives mirrored; the real relay with Shield Wall and necromancer flames is checked in a local and a live 2v2 room on 2026-11-29, `redteam/evidence/ultimates_20261129/`); 12-second agent turn cap + host-only `end_match` (no contest); container recipe `deploy/Dockerfile.coolify` (`nginx` + `nodejs` + Python) | `zsh scripts/run_full_suite.sh` (re-run 2026-11-30: `redteam/evidence/rerun_20261130/`), `python3 -B -m unittest scripts/test_mcp_invite_page.py scripts/test_page_judge_relay.py scripts/test_llm_mcp_player.py` |

## What was decided by people

The owner decided the game rules, the eight heroes, the one-direction rule (the player is always on the left; a right-seat player in a room gets a mapped point of view, never a flipped picture), the 3 v 3 limit, the category (evolved from an early 4 v 4 / Costume Contest draft recorded in `.kiro/steering/{product,tech,ui_aesthetics}.md` to the final 3 v 3 / Resurrection build), the maximum throw power, which sounds and pictures stay, and every public text. Open questions were settled by independent reviewers arguing from different roles (`docs/ARBITRATION_20261116.md` is the first record) and the owner approved each result. The art is generated by an image model on Colab and disclosed in `docs/ASSET_PROVENANCE.md`; licence confirmations still open are listed there.

## The five criteria

| Criterion | Where to look |
|---|---|
| Potential impact | Zero-login Flash-era artillery resurrection playable in seconds from a QR code on phone or desktop (1v1–3v3), zero-server-LLM-cost BYO-agent multiplayer pattern over `/mcp`, and a reproducible public-view learning check: one scripted agent with no simulator, learning only from `get_history`, cuts its mean miss from 362 px to 290 px over five seeds against a fixed target, most of the drop from one seed (`scripts/eval_agent_learning.py`, offline through the real MCP tool handler); [`README.md`](README.md) |
| Technical implementation | The Kiro table above, the measured table, `docs/KIRO_USAGE_20261116.md`, `.kiro/`, the tests (`scripts/test_*.js`, `scripts/test_*.py`) |
| Design | The start screen, the battle screen and the one-picture layout shared by phones and computers (`scripts/test_phone_viewport.js`); `docs/ui_review_20261116.md` is the earlier layout review |
| Innovation | Deterministic shared rules with a round hash over every unit so every device agrees; a relay that never simulates a match; an MCP seat that gets public information only; an optional online opponent that chooses among options the program computed |
| Presentation | [2:25 Demo Video](https://youtu.be/t84FZvFd4D4), [Live Game](https://pumpkin.jace0423.com), the Devpost page, and [`README.md`](README.md) |

## Reproduce

```sh
for t in scripts/test_*.js; do node "$t"; done
for t in scripts/test_*.py; do python3 -B "$t"; done   # the relay, MCP connection and smoke tests open local sockets
node scripts/record_match_transcript.mjs               # prints "baseline matches" (needs Chrome)
```

_Measurement dates: the hit-judging figures are from the 2026-11-19 build and the 6,667-matches-per-size team simulation from the 2026-11-22 build, both before the later one-throw damage limit. A silent agent seat on the hosted endpoint is released after three minutes without a call._
