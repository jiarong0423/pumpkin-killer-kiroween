# Pumpkin Killer

**A Flash-era artillery duel, resurrected for the modern browser — phone, computer, and AI agents at one table.** Up to three heroes per side throw across a haunted fence while changing wind (stronger in storms) shifts your shots. Built for **Kiroween 2026 (Resurrection)** with Kiro specs, steering, hooks, custom agents, a Kiro Power (`play` skill), and a standard MCP server (`.kiro/`).

**[▶ Play now: pumpkin.jace0423.com](https://pumpkin.jace0423.com)** · **[🎬 Watch 2:25 Demo Video](https://youtu.be/t84FZvFd4D4)** · **[📋 Judges' Guide](JUDGES.md)**  
*(Zero login — open on phone in landscape or any desktop browser)*

**Why it matters.** Adobe ended Flash Player at the end of 2020, and the easy way to play Flash-era artillery duels went with it. Pumpkin Killer brings that duel back to the browser on phone and computer, and adds a seat an AI agent can take fairly: it gets only the public game state, with no random seed and no ballistic simulator ([protocol](docs/mcp_agent_protocol.md)).

![Pumpkin Killer 8 Playable Heroes](docs/gifs/all_heroes_20261126.gif)

| Live Gameplay | 3 v 3 Start Screen (Landscape Phone) |
|---|---|
| ![Live Gameplay](docs/gifs/gameplay_20261126.gif) | ![3v3 Start Screen](docs/media/ask_5_start_screen_3v3_667x375_current.jpg) |

| Hero Ultimates (1–4) | Hero Ultimates (5–8) |
|---|---|
| ![Hero Ultimates Sheet 1](docs/ult_shots_20261118/ult_sheet_1.jpg) | ![Hero Ultimates Sheet 2](docs/ult_shots_20261118/ult_sheet_2.jpg) |

- **8 heroes** (Skeleton Spearman, Pumpkin Wizard, Bat-cat Assassin, Necromancer, Silver Cross Sister, Ghost Bride, Bell Tower Hunchback, Heavy Pumpkin Guard), each with a distinct weapon arc, status effects, and ultimate (**all 8 hero ultimates work in rooms**: every hero's ultimate fires on both pages in `scripts/test_page_relay_pair.js`; the real relay with Shield Wall and necromancer flames in `redteam/evidence/ultimates_20261129/`).
- **4 battlefields** and **5 weather states** (clear, rain, storm, snow, fog) with shifting wind every round.
- **1 v 1, 2 v 2, and 3 v 3** team matches across desktop browsers, mobile phones (landscape PWA), built-in AI, and external MCP agents (**12-second agent turn cap** + **host-only End Match**).
- **Real AI agents play on the live site.** In a 2v2 on pumpkin.jace0423.com, two AI agents each took a seat through `/mcp` and chose the angle and power of every shot: 25 agent shots, all 25 accepted by the server, no fallback, played to the end with both screens showing the same result. An AI agent has also played from `/mcp` against its author on a real Android phone. For cross-device stability, an automated run on the live site put a real Android phone, a desktop, two scripted MCP clients and two computer seats through two full 3v3 matches with zero desync (`redteam/evidence/sim_20261128/records/live/combos_llm/A_2v2_2web_2agent/`, `redteam/evidence/sim_20261128/records/phone/`, `redteam/evidence/v4_live_phone_mcp_20261126.txt`).

---

## System Architecture

Every device runs the page's own deterministic rules (`index.html`); in a room all devices start from the same match seed, and agent seats are judged by that same page in Node.js (`PageJudgeRelay`). The separate Python engine judges no room — it serves headless tests and MCP play outside a room. Its plain-throw flight is compared with the page, but the Skeleton, Bat-cat, Necromancer, Silver Cross Sister and Hunchback ultimates, the Shield Wall and the offline wind differ from the browser. The relay never simulates a match — it only manages rooms, seats, and ordered action forwarding, while per-round state hashes (`round_hash`) verify that every client stays in lockstep.

```mermaid
flowchart TB
  subgraph Clients["Players & Agents"]
    PH["Phone Browser (PWA, landscape)"]
    PC["Desktop Browser"]
    AG["External AI Agent (Kiro / AI agent / MCP client)"]
  end

  subgraph Edge["Single Container (Docker / Coolify) — nginx :80"]
    NG["nginx Reverse Proxy\nStatic files | /relay | /mcp | /ai"]
    RL["WebSocket Relay\nscripts/pk_relay.py (:8765)\nRooms, seats, seed, ordered log"]
    MH["MCP HTTP Gateway\nscripts/pk_mcp_http.py (:8767)\nStreamable HTTP /mcp + PageJudgeRelay"]
    AI["Optional AI Gateway\nscripts/pk_ai_gateway.py (:8766)\nCapped text opponent"]
  end

  subgraph Engine["Rules: page (browser + Node judge), plus a separate Python engine"]
    JS["Browser Engine + Node PageJudgeRelay\nindex.html + js/ + scripts/page_judge_seat.js"]
    PY["Python Rule Engine (Offline & Public View)\nscripts/mcp_game_server.py + scripts/*_py.py"]
    SH["Single Source of Truth\nshared/*.json (constants, heroes, golden vectors)"]
  end

  PH & PC -- "HTTPS static" --> NG
  PH & PC -- "WebSocket /relay (actions + round_hash)" --> NG --> RL
  AG -- "Streamable HTTP /mcp (public view only)" --> NG --> MH
  AG -. "or local stdio (scripts/mcp_stdio_server.py)" .-> PY
  MH --> JS
  MH --> PY
  MH -- "WebSocket (gateway token)" --> RL
  NG -. "optional /ai" .-> AI
  SH --> JS
  SH --> PY
```

Full architecture diagrams, match sequence flows, deployment details, and known limits: [`docs/ARCHITECTURE_FULL_20261124.md`](docs/ARCHITECTURE_FULL_20261124.md).

---

## Tech Stack

| Layer | Technology | Details |
|---|---|---|
| **Game Client** | Vanilla HTML5 Canvas, ES JavaScript, CSS3, PWA | Zero frontend framework; `1920x1080` canvas with fixed `1/60 s` physics, offline cache (`sw.js`, `manifest.webmanifest`), QR invites (`js/qr_code.js`), i18n (`js/i18n.js`). |
| **Backend & Relay** | Python 3.12, `websockets==15.0.1` | Minimal runtime footprint (`requirements.txt`); in-memory WebSocket relay (`scripts/pk_relay.py`) with 6-char room codes, invite tickets, 120 s reconnect grace, 900 s unstarted-lobby cap, 1800 s idle-room reclaim, and rate/size guards. |
| **AI Agent Interface** | Model Context Protocol (MCP) — stdio & Streamable HTTP | **11 tools** (7 game + 4 room: `join_room`, `lock_hero`, `leave_room`, `wait_for_turn`) via `scripts/mcp_stdio_server.py` (`--room-tools`, configured in `.kiro/powers/pumpkin-killer-seat/mcp.json`), `scripts/pk_mcp_http.py`, and **`PageJudgeRelay`** (`scripts/page_judge_seat.js` running real `index.html` in Node.js); strict public-information isolation (`public_throw()`). |
| **Cross-Runtime Determinism** | Shared JSON + Node.js (tests ran on 26.13) & Python parity | Shared constants, hit masks, and golden vectors (`shared/*.json`) verified identically in JS (`js/determinism.js`) and Python (`scripts/determinism_py.py`), checked live via `round_hash`. |
| **Testing & Simulation** | Node.js, Python `unittest`, Headless Chrome | **220 `test_*` scripts** (`112 JS + 1 MJS + 107 Python`) + `sim_team_headless.py`, seeded property-based tests (`scripts/test_properties.js`). |
| **Deployment** | Docker (`python:3.12-alpine` + `nginx` + `nodejs`), Coolify | Single-container image (`deploy/Dockerfile.coolify`); Nginx on port 80 proxies loopback-only Python/Node services with container healthchecks. |

---

## Play & Quick Start

### 1. Run Locally (Desktop)
```sh
pip install -r requirements.txt
python3 -B scripts/dev_server.py 8080 --with-relay
```
Open `http://127.0.0.1:8080/`. The `--with-relay` flag starts the local WebSocket room relay (requires `websockets`); without it, single-player mode works out of the box.

### 2. Play on Phone or Against a Friend
- **Phone**: Open https://pumpkin.jace0423.com in landscape (every device draws the same screen layout; wider screens are filled at the sides) and optionally install it to your home screen as a full-screen PWA.
- **Multiplayer Room**: Choose **1 v 1**, **2 v 2**, or **3 v 3** on the start screen and press **Play with friends**. After a one-time display name, the **Lobby** opens with a 6-character code, copy-link button, **Join code**, and QR code — friends join in any browser with zero install. Players take red/white places, lock distinct heroes (no duplicate hero on a team), and return to the same lobby for rematches.

### 3. Play with AI or Bring Your Own Agent (MCP)
- **Built-in Computer Opponent**: In single-player matches, empty seats are played by the built-in AI (**Easy**, **Normal**, **Hard**, or **Smart (online)** when the server AI gateway is enabled). The hosted site does not run that gateway (`/ai/health` answers 502), so Smart is not offered there.
- **Lobby AI Fill (Multiplayer)**: With **Computer fills open places** ticked in the lobby, the host's **Start** fills open places with computer seats running in the host's browser at zero server cost (or fill from the terminal via `python3 -B scripts/fill_room.py`).
- **External AI Agent (MCP)**: In the lobby, tick **Allow agents** so any seated player can click **Invite an agent** to generate a one-use ticket with URL, room code, and hosted `/mcp` instructions (full walkthrough in [`docs/HOST_AGENT_HOWTO.md`](docs/HOST_AGENT_HOWTO.md), or connect locally with `python3 -B scripts/make_agent_join_config.py`).
  - Runs with the player's own model account (zero LLM cost to the game host) over Streamable HTTP `/mcp` or local stdio.
  - Supports one-use `invite=` + `lock_hero`, full-team seats, or partial-unit `claim=1..units`; `PageJudgeRelay` judges room turns on the real `index.html` page via Node.js. This is the only judging path for agent seats (room play needs Node.js with global `WebSocket`; tests ran on 26.13). The hosted endpoint seats up to 10 agents at once; further joins wait briefly in order and are then told to try again.
  - Sees only public player information through **7 game tools** (`get_public_state`, `get_roster`, `get_history`, `submit_action`, `end_turn`, `set_notes`, `get_notes`) and **4 room tools** (`join_room`, `lock_hero`, `leave_room`, `wait_for_turn`).

### 4. How a Turn Works
A coin toss decides who goes first. On each unit's turn: pick a skill or item, set your angle (`25°–80°`), read the wind, hold to charge power, and release to throw — or spend your turn rolling a die to move. Direct hits charge your ultimate meter, and breaking the center fence opens lower trajectories. One throw takes at most half of a full health bar from a unit, except one throw in ten (decided from the match seed, the same on every device), so a one-hit knock-out stays possible but rare.

---

## Built with Kiro

The entire `.kiro/` workspace is committed to this repository. Kiro outputs were treated as reports rather than proof, with 38 audited verdicts logged in `docs/kiro_verified.json` (12 verified, 22 partly verified, 3 read-only, 1 not checked); 109 result reports are published in `docs/`:

```mermaid
flowchart LR
  SP[".kiro/specs/ & .kiro/steering/"] --> TB["Structured Task Brief\ndocs/kiro_task_*.md"]
  TB --> K["Kiro CLI / ACP\nWrites code, tests & report"]
  K --> HK[".kiro/hooks/\nPostFileSave checks"]
  K --> V["Main-Line Independent Re-run\nTests & golden vectors"]
  V --> LG["Audit Ledger\ndocs/kiro_verified.json"]
```

### Kiro Features & Skills Used

| Kiro Feature | What Was Built & Used | Location |
|---|---|---|
| **Specs** | 32 spec folders (91 files) with `requirements.md`, `design.md`, and `tasks.md` covering physics PBT, shared constants, MCP standard, team battle, balance sim, i18n, and UI polish | `.kiro/specs/` |
| **Steering** | 11 steering docs defining product scope, architecture, coding rules, single-writer constraints (`index.html`), art pipeline, and UI aesthetics | `.kiro/steering/` |
| **Hooks** | 7 `PostFileSave` hooks automating engine tests, constants sync, preload block freshness, picture orientation freeze, and ledger checks; the hook log records 500 runs across three hooks: the preload check ran on 176 saves of `index.html` and flagged a stale picture list on 25, and the constants check failed 9 times on shared constants the check did not yet list (`docs/kiro_evidence/raw/hook_runs.log.txt`) | `.kiro/hooks/` |
| **Custom Agents** | 8 scoped agents (`builder`, `tester`, `researcher`, `rules-reviewer`, `asset-inventory`, `daily-logger`, `committer`, `pk-player`); `pk-player` is restricted to public MCP tools and won a full match against the built-in computer opponent in Kiro CLI with only those tools (4 v 4 on the Python rule engine, which had no ultimates at the time; round 19; 49 actions accepted, 16 stale-round submissions refused; `docs/kiro_evidence/raw/mcp_pk_player_match.jsonl`) | `.kiro/agents/` |
| **Kiro Power & Skill** | Custom Kiro Power (`pumpkin-killer-seat`) bundling an MCP server config and the **`play` skill** (`.kiro/powers/pumpkin-killer-seat/skills/play/SKILL.md`) for fair agent seat play; installs with `kiro-cli powers install` (`docs/kiro_evidence/raw/powers_install_20261115.txt`) | `.kiro/powers/pumpkin-killer-seat/` |
| **MCP Integration** | Workspace MCP configuration connecting Kiro directly to the game's stdio MCP server | `.kiro/settings/mcp.json` |
| **Property-Based Testing** | 6 seeded property suites checking non-negative damage, determinism, round hashes, weather bounds, flight termination, and hero balance bands (every hero's average win rate between 8 and 80 percent); Task 179 surfaced 4 failures (2 code/model defects in timeline ordering and simulator balance, plus 2 flawed test assumptions on rounded-hash and fence flight; `docs/kiro_179_result.md`), all fixed in Task 181 (`docs/kiro_181_result.md`; after later 1.5× HP and drawn-projectile changes, the Ghost Bride balance lower bound was widened from 20% to 8% rather than buffing the hero) | `scripts/test_properties.js` |
| **Kiro Surfaces** | **Kiro CLI** (`kiro-cli chat` via `scripts/kiro_route.py` and ACP via `scripts/kiro_acp_route.py`) wrote the Python engine, initial relay, MCP server, and early tests, and in a live 2v2 shown in the demo video a Kiro CLI agent plays the whole white team over MCP; **Kiro IDE** wrote the ultimates spec (`.kiro/specs/ultimates-v2/`) from the design notes and the page code, and ran a save-triggered hook; **Kiro Crew 0.12.2** ran a read-only doc audit (`docs/crew_audit_usage_doc_result.md`) | `scripts/kiro_route.py`, `scripts/kiro_acp_route.py` |

Additional AI coding assistants handled later page wiring, team-battle integration, lobby AI fill, hosted MCP, `PageJudgeRelay`, and red-team fixes under the owner's direction; the owner decided every game rule and public text. Kiro outputs were treated as reports rather than automatic proof: `docs/kiro_verified.json` logs **38 audited verdicts** (12 verified, 22 partly verified, 3 read-only, 1 not checked); 109 result reports are published in `docs/`. External adversarial review by two external LLMs tested 45 break-it cases (0 breaks) and surfaced 9 findings verified and fixed with tests ([`docs/llm/llm_findings_verdict_20261126.md`](docs/llm/llm_findings_verdict_20261126.md)).

- Full honest account (including what worked and what did not): [`docs/KIRO_USAGE_20261116.md`](docs/KIRO_USAGE_20261116.md)
- Reviewer & judge evidence index: [`JUDGES.md`](JUDGES.md)

---

## Checked, Not Just Claimed

| What | Result | Evidence / Command |
|---|---|---|
| **Hit judging** (fence standing, breaking and broken; full power range) | 434,633 flight steps, 0 false hits, 0 missed hits (13.4% are area or returning weapons, exempt from the false-hit check; blocked, nearest-touched and capped cases are also exempt from the missed-hit check) | `docs/hit_coverage_20261204.svg` |
| **JS page vs Python engine flight parity** (wind & weather) | 67,456 left-to-right shots (8 heroes, angle 5–85°, power 10–100, 16 wind/weather conditions, which are 9 distinct flights because rain, snow and fog do not change a flight): the page's hit and landing point equal the Python engine's (within 1 px); the same shots fired right-to-left equal the page's own mirror; 0 mismatches. Landing points are not compared for the two bouncing weapons (knight, hunchback), and for the bride's multi-target wave only "someone was hit" is compared. Plain throws only; ultimates are not compared (five thrown ultimates differ in the Python engine). | `python3 -B scripts/rear_rear_weather_wind.py` (re-run on the public commit 2026-11-29: `redteam/evidence/rerun_20261129/`), `docs/rear_rear_weather_wind_20261119.json` |
| **Team engine simulation** | 6,667 matches at each of 1, 2, and 3 units per side, 20 rule checks, 0 failures (2026-11-22 build, before the one-throw damage limit and the 2026-12-04 hit rule) | `redteam/evidence/sim_team_full_run2_20261122_summary.txt` |
| **Built-in AI hit rates** (hits per throw) | Easy `0.155`, Normal `0.325`, Hard `0.516` (fixed seeds, 4 one-unit matches per hero per level; the same numbers on every run) | `node scripts/test_page_ai_hit_rates.js` |
| **Full test suite** | `zsh scripts/run_full_suite.sh` gives `206 PASS, 0 FAIL` (plus the 14 skipped local-socket tests passing individually; recorded 2026-11-30; the one `.mjs` script is not part of the suite) | `zsh scripts/run_full_suite.sh` (re-run 2026-11-30 on the post-`b81b834` code: `redteam/evidence/rerun_20261130_p2/`; earlier runs: `rerun_20261130/` on `0a84535`, `rerun_20261129/` on `e4204ed` with 205 PASS) |
| **MCP agent public-view learning** | One scripted agent with no simulator, learning only from the public `get_history`, cuts its mean miss from 362.1 px (rounds 1–5) to 290.0 px (rounds 6–10) over 5 seeds against a fixed target; most of the drop is one seed (303: 418.3 → 129.8 px). Runs offline through the real MCP tool handler | `python3 -B scripts/eval_agent_learning.py` |
| **Deployed container E2E** | Built and verified locally on 2026-11-24 (`deploy/entrypoint.sh` changed afterwards and the container was not rebuilt locally for those changes): page, relay, `/mcp` initialize, and health checks respond through nginx; late join into a started room is refused; foreign origins are blocked. Node.js and the `PageJudgeRelay` page judge were added to the container recipe on 2026-11-26 (commit `6b009ecb`); that image was not rebuilt locally; on the deployed site an MCP agent joined a live room by code on 2026-11-29 and was shown as an agent seat in the lobby (it left before the match; `redteam/evidence/ultimates_20261129/`) | `redteam/evidence/prepush_docker_run_20261124.txt` (page and health), `redteam/evidence/prepush_docker_e2e_20261124.txt` (relay, `/mcp`, late join, origin) |

Run the test suite:
```sh
zsh scripts/run_full_suite.sh
```
Or run JS and Python tests individually (`for t in scripts/test_*.js; do node "$t"; done` and `for t in scripts/test_*.py; do python3 -B "$t"; done`; relay, MCP, and smoke tests open local sockets).

---

## What Is Inside

| Part | Location |
|---|---|
| **Game client** (HTML5 canvas, `index.html`, modular JS, CSS, PWA) | `index.html`, `js/`, `css/`, `sw.js`, `manifest.webmanifest` |
| **Shared deterministic rules & golden vectors** (seeded starts, wind, dice, coin toss, `round_hash`) | `js/determinism.js`, `scripts/determinism_py.py`, `shared/` |
| **WebSocket room relay** (random codes, invite tickets, ordered replay log, reconnect, team rooms) | `scripts/pk_relay.py`, `js/relay_client.js`, `docs/relay_protocol_20261115.md` |
| **Rule engine, `PageJudgeRelay` & MCP servers** (stdio + Streamable HTTP `/mcp`, 7 game + 4 room tools = 11 total) | `scripts/mcp_game_server.py`, `scripts/mcp_stdio_server.py`, `scripts/page_judge_seat.js`, `scripts/pk_mcp_http.py`, `docs/mcp_agent_protocol.md` |
| **Balance simulators & property-based tests** | `scripts/sim_balance.js`, `scripts/sim_team_headless.py`, `scripts/test_properties.js` |
| **Optional smart-opponent gateway** (server-side, capped daily/budget limits; browser never sees a key) | `scripts/pk_ai_gateway.py`, `shared/ai_models.json` |
| **Container & Coolify deployment** | `deploy/` |

---

## Licence & Provenance

MIT Licence — see [`LICENSE`](LICENSE). Inspired by Flash-era artillery games; third-party licences, audio sources, and generated-art disclosures are documented in [`CREDITS.md`](CREDITS.md) and [`docs/ASSET_PROVENANCE.md`](docs/ASSET_PROVENANCE.md). The MIT licence does not relicense media that has its own terms: the four `assets/audio/sfx/status_{frost,shock,slow,stun}_owner.ogg` files are under the Pixabay Content License (not CC0; no standalone redistribution), and the two Google Flow Music tracks follow Google's terms ([`assets/audio/CREDITS.md`](assets/audio/CREDITS.md)). Opening and hero showcase clips in the demo video were generated with Google Flow, and background battle tracks with Flow Music; all gameplay footage and MCP AI turns are real.

_Measurement dates: the hit-judging figures are from the 2026-12-04 build, which includes the one-throw damage limit; the 6,667-matches-per-size team simulation is from the 2026-11-22 build, before that limit and the 2026-12-04 hit rule. A silent agent seat on the hosted endpoint is released after three minutes without a call._
