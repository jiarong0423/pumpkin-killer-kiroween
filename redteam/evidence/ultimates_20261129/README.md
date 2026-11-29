# Ultimates in rooms: evidence copies (frozen 2026-11-29)

Copied from the gitignored `logs_local/verify/` (file times kept in the list below) so the claim "all 8 hero ultimates are relayed in rooms" has evidence inside the repository. `SHA256SUMS` covers the seven data and script files, not this README. The two scripts are frozen copies: they import `../sim_20261126/feature_rt/lib.mjs`, which is in the development repository only, so they run from `redteam/evidence/sim_20261129/` there and not from the public repository. The scripts are copies of `redteam/evidence/sim_20261129/ult_check.mjs` (local relay) and `ult_live.mjs` (live site).

| File | Run | Result |
|---|---|---|
| `ult_1ad3a8c7_summary.json` | local 2v2, dev commit 1ad3a8c7, 2026-11-29 12:05 | 8 of 8 checks pass (MCP agent joins by room code, both ultimates used, necromancer flames on both pages, Shield Wall points equal on both pages, settled states and final health equal) |
| `ult_live_85a5026_summary.json`, `ult_live_85a5026.log` | live site, 2026-11-29 13:29, before the Cloudflare cache purge | FAIL: Shield Wall reached only one page (`host: []`), states differ. Cloudflare still served the older `js/relay_client.js` and `js/hit_report.js` (`GEMINI_POSTPUSH_VERIFY_20261129.md:22`) |
| `ult_live_after_purge_summary.json`, `ult_live_after_purge.log` | live site, 2026-11-29 13:37, after the purge | 8 of 8 checks pass |

The seven thrown ultimates travel as `action` messages with `kind: "ultimate"`; the knight's Shield Wall travels as `knight_wall`. `scripts/test_page_relay_pair.js` (16 hero pairs, two real pages, an in-memory copy of the relay rules) checks since 2026-11-29 that each thrown ultimate fires on both pages and that the Shield Wall arrives mirrored and counts as the ultimate on both pages. The checks in this folder use the real relay (`scripts/pk_relay.py` locally, the deployed site live). Open risk: `js/` and `css/` were still served from the Cloudflare cache (max-age 14400) on 2026-11-29, so a visitor can get an older file until the owner redeploys and purges (ledger `redteam/docs_parity_20261129/ISSUE_LEDGER_docs_parity_20261129.md` row 4).
