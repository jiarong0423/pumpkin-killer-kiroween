# Computer seats in a room with a white host (fixed 2026-11-30)

Found by the seeded room monkey (seed 3, step 140: "relay claimed landing differs", both pages keeping equal health). A computer filler seat runs in the host page. When the host sits on white, that page is mirrored, and the filler mixed the page frame (positions, targets, wind) with world values (direction and enemy side from the team colour) and sent page coordinates as world coordinates. Its throw left from the wrong side, its aim fell back to the lowest power (18), and the receiving pages saw a claimed landing that did not match their own flight.

Fix (`index.html`, `maybeTriggerFillerTurn`): direction and enemy side come from the unit's side on this page; the start, the claimed landing and the direction (throw and move) are turned into world values with `localPerspective` before they go to the relay. With a red host the page frame is the world frame, so nothing changes there. Pinned by a check in `scripts/test_page_relay_pair.js` (it fails on the old code).

| File | What |
|---|---|
| `seed3_room_monkey_diag_before_fix.log` | Instrumented room monkey seed 3 before the fix: every filler send (`DIAGSEND`) and the two warnings with the receiver's view |
| `before_fix_filler_white_host.json` | Fixed scenario `redteam/evidence/sim_20261126/feature_rt/filler_white_host.mjs` (host on white, 2v2, computer fill, 8 filler throws) on the build before the fix: wrong world direction, "differs" warnings, health still equal |
| `after_fix_filler_white_host.json` | The same scenario after the fix: 8 of 8 throws from a mirrored host page start on their own world side and fly toward the enemy, no "differs" line, equal health, normal powers |

The scenario needs a page build that logs `DIAGSEND` lines (an instrumented copy made for this check); the shipped page does not log them.
