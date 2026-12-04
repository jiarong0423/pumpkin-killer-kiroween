#!/usr/bin/env node
'use strict';
// SANDBOX SIMULATION, DATA ONLY, NO RENDERING. Two REAL pages (scripts/page_harness.js) play a room through the in-memory hub of
// scripts/test_page_relay_pair.js (same message shapes as scripts/pk_relay.py, including the item fields skill and heal and their filter).
// Every turn the page whose turn it is presses a random sequence of the toolbar buttons (normal, double, heavy, heal, ultimate, shield)
// through the real handlers, then throws with a random angle (25..80) and power (12..MAX_POWER) through releaseAndThrow().
// Checks per press: the press changed something the player can see (selection, armed heal, a toast, a badge, the ultimate or shield state).
// Checks per throw: both pages agree on every unit's hp and both teams' item charges; the hub saw no error and no round-hash mismatch;
// a double sends one action and lands two shells on both pages; a heal adds the same hp on both pages.
// Seeded: episode e uses seed = seed-base + e for heroes, team size, presses, angles, powers and the pages' Math.random. Same seed, same result.
//   node scripts/sim_room_items.js --from 0 --count 50 --out logs_local/room_items/chunk_0.json
//   node scripts/sim_room_items.js --replay 71234          (one episode, every step printed)
//   node scripts/sim_room_items.js --report logs_local/room_items/chunk_*.json
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const argv = process.argv.slice(2), opt = (k, d) => { const i = argv.indexOf('--' + k); return i >= 0 && argv[i + 1] !== undefined ? argv[i + 1] : d; };
const { loadPage } = require('./page_harness');

if (argv.includes('--report')) { report(argv.slice(argv.indexOf('--report') + 1).filter(a => !a.startsWith('--'))); process.exit(0); }

// ---- the hub and pump of test_page_relay_pair.js, taken from that file so both stay one implementation; the action allowlist gains skill/heal with pk_relay.py's filter
const pairSrc = fs.readFileSync(path.join(__dirname, 'test_page_relay_pair.js'), 'utf8');
const start = pairSrc.indexOf('class Hub {'), end = pairSrc.indexOf('const landing = P =>');
if (start < 0 || end < 0) { console.error('ERROR test_page_relay_pair.js layout changed: class Hub / const landing not found'); process.exit(2); }
let hubSrc = pairSrc.slice(start, end);
const ALLOW_OLD = "['type', 'round', 'phase', 'unit', 'kind', 'angle', 'power', 'start', 'claimed_landing', 'dirX', 'target', 'die', 'bounce'].forEach(k => { if (k in m) out[k] = m[k]; });";
if (hubSrc.split(ALLOW_OLD).length !== 2) { console.error('ERROR hub action allowlist not found exactly once'); process.exit(2); }
hubSrc = hubSrc.replace(ALLOW_OLD, "['type', 'round', 'phase', 'unit', 'kind', 'angle', 'power', 'start', 'claimed_landing', 'dirX', 'target', 'die', 'bounce', 'skill', 'heal'].forEach(k => { if (k in m) out[k] = m[k]; });"
  + " if (out.kind !== 'throw' || (out.skill !== 'double' && out.skill !== 'heavy')) delete out.skill; if ((out.kind !== 'throw' && out.kind !== 'ultimate') || out.heal !== true) delete out.heal;");
const { Hub, pump, makePair } = new Function('loadPage', hubSrc + '\nreturn { Hub, pump, makePair };')(loadPage);

const HEROES = ['skeleton', 'wizard', 'bat', 'knight', 'reaper', 'bride', 'hunchback', 'hag'];
const BUTTONS = ['normal', 'double', 'heavy', 'heal', 'ultimate', 'shield'];
function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
const pick = (r, a) => a[Math.floor(r() * a.length)];
const round1 = x => Math.round(x * 10) / 10;

function seedPage(P, seed) { P.eval('Math.random = (' + rng.toString() + ')(' + (seed >>> 0) + ');'); }
function snap(P) {
  return P.eval(`JSON.stringify({ sel: selectedSkill, heal: relayPendingHeal ? relayPendingHeal.round : null, toasts: floatTexts.length, fresh: floatTexts.filter(f => !f.age).length,
    ch: skillChargesOf("left"), ult: !!ultArmed.player, def: !!defendMode, turn,
    active: Array.from(document.querySelectorAll ? document.querySelectorAll(".skill-btn.active") : []).map(b => b.id).join(","),
    hp: unitsOf("left").map(u => Math.round(u.hp * 10) / 10) })`);
}
function press(P, b) {
  if (b === 'ultimate') return P.eval('toggleUltimate()');
  if (b === 'shield') return P.eval('toggleShieldDefend()');
  return P.eval('selectSkill(' + JSON.stringify(b) + ')');
}
function unitsState(P, side) { return JSON.parse(P.eval('JSON.stringify(unitsOf("' + side + '").map(u => ({ id: u.id, hp: Math.round(u.hp * 10) / 10 })))')); }
function charges(P, team) { return JSON.parse(P.eval('JSON.stringify(skillCharges.' + team + ')')); }

function episode(seed, verbose) {
  const r = rng(seed);
  const n = pick(r, [1, 1, 2, 3]);
  const heroA = pick(r, HEROES), heroB = pick(r, HEROES);
  const out = { seed, n, heroA, heroB, presses: 0, noResponse: [], throws: 0, items: { double: 0, heavy: 0, heal: 0 }, ult: { press: {}, thrown: 0, sent: 0 }, desync: [], errors: [], hubErrors: [], outOfSync: [], rounds: 0, winner: null };
  let pair;
  try { pair = makePair(heroA, heroB, n); } catch (e) { out.errors.push('setup: ' + String(e.message || e).slice(0, 200)); return out; }
  const { hub, A, B } = pair;
  seedPage(A, seed * 2 + 1); seedPage(B, seed * 2 + 2);
  const pages = [A, B];
  for (let step = 0; step < 80; step++) {
    if (A.get('gameOver') || B.get('gameOver')) break;
    const P = pages.find(p => p.get('turn') === 'player' && p.eval('isHumanTurn()'));
    if (!P) { try { pump(hub, pages); } catch (e) { out.errors.push('pump idle: ' + String(e.message).slice(0, 200)); break; } if (!pages.some(p => p.get('turn') === 'player')) { out.errors.push('no page has the turn at step ' + step); break; } continue; }
    const Q = P === A ? B : A, mine = P === A ? 'red' : 'white';
    // presses
    const k = Math.floor(r() * 4);
    for (let i = 0; i < k; i++) {
      const b = pick(r, BUTTONS);
      P.eval('floatTexts.forEach(f => { f.age = Math.max(f.age || 0, 0.001); })');   // a toast shown or refreshed by this press has age 0 afterwards
      const before = snap(P);
      try { press(P, b); } catch (e) { out.errors.push('press ' + b + ': ' + String(e.message).slice(0, 160)); continue; }
      const after = snap(P);
      if (b === 'ultimate') { const t = P.eval('(floatTexts.filter(f => !f.age).map(f => f.text).join("|")) || ""'); const key = P.get('currentHero') + ':' + (t || (JSON.parse(after).ult ? 'armed' : 'silent')); out.ult.press[key] = (out.ult.press[key] || 0) + 1; }
      out.presses++;
      const bs = JSON.parse(before), as = JSON.parse(after);
      if (before === after && !as.fresh) out.noResponse.push({ step, button: b, already: bs.sel === b, state: bs });
      if (verbose) console.log('step', step, mine, 'press', b, before === after ? 'NO RESPONSE' : 'ok', after);
    }
    // throw
    const angle = 25 + Math.floor(r() * 56), power = 12 + Math.floor(r() * (P.get('MAX_POWER') - 11));
    const ultReady = P.eval('!!(ultArmed.player && energy.player >= 3 && ultUsed.player < 2)');
    const sel = P.get('selectedSkill'), healArmed = P.eval('!!(relayPendingHeal && relayPendingHeal.round === roundNum)');
    const chBefore = charges(P, 'player'), hpBefore = unitsState(P, 'left');
    const sentBefore = hub.log.filter(m => m.type === 'action').length;
    try {
      P.eval('setAngleOf("left", ' + angle + '); isCharging = true; chargeStart = -1000; chargePower = ' + power + '; releaseAndThrow()');
      for (let i = 0; i < 400 && hub.log.filter(m => m.type === 'action').length === sentBefore && P.get('projectiles').length === 0; i++) { hub.flush(); P.eval('hitStop = 0; updatePhysics(0.01)'); }   // the throw animation releases the shell
      pump(hub, pages); pump(hub, pages);
    } catch (e) { out.errors.push('throw step ' + step + ': ' + String(e.message).slice(0, 200)); break; }
    out.throws++;
    const sent = hub.log.filter(m => m.type === 'action').slice(sentBefore);
    if (sent.length > 1) out.desync.push({ step, what: 'more than one action sent for one throw', n: sent.length });
    const a = sent[0];
    if (ultReady) { out.ult.thrown++; if (a && a.kind === 'ultimate') out.ult.sent++; else out.desync.push({ step, what: 'ultimate armed but not sent as ultimate', hero: P.get('currentHero'), kind: a && a.kind }); }
    if (sel === 'double' && chBefore.double > 0) { out.items.double++; if (!a || a.skill !== 'double') out.desync.push({ step, what: 'double not sent' }); }
    if (sel === 'heavy' && chBefore.heavy > 0) { out.items.heavy++; if (!a || a.skill !== 'heavy') out.desync.push({ step, what: 'heavy not sent' }); }
    if (healArmed && chBefore.heal > 0) { out.items.heal++; if (!a || a.heal !== true) out.desync.push({ step, what: 'heal not sent' }); }
    // agreement: hp and charges, mirrored
    const PL = unitsState(P, 'left'), PR = unitsState(P, 'right'), QL = unitsState(Q, 'left'), QR = unitsState(Q, 'right');
    const hpKey = s => s.map(u => u.hp).join(',');
    if (hpKey(PL) !== hpKey(QR) || hpKey(PR) !== hpKey(QL)) out.desync.push({ step, what: 'hp differs', P: [PL, PR], Q: [QL, QR] });
    const cP = JSON.stringify(charges(P, 'player')), cQ = JSON.stringify(charges(Q, 'ai')), cP2 = JSON.stringify(charges(P, 'ai')), cQ2 = JSON.stringify(charges(Q, 'player'));
    if (cP !== cQ || cP2 !== cQ2) out.desync.push({ step, what: 'charges differ', P: [cP, cP2], Q: [cQ, cQ2] });
    if (verbose > 1) console.log('  hub tail', hub.log.slice(-5).map(m => m.type + ':' + (m.kind || '') + ':' + (m.skill || '') + ':' + (m.heal || '')).join(' '), 'seen', hub.seen.slice(-8).map(x => x.m.type + ':' + (x.m.skill || '')).join(' '));
    if (verbose) console.log('step', step, mine, 'throw angle', angle, 'power', power, 'skill', sel, 'heal', healArmed, 'sent', JSON.stringify(a && { kind: a.kind, skill: a.skill, heal: a.heal }), 'hp', hpKey(PL), '|', hpKey(PR));
    if (out.desync.length > 5) break;
  }
  out.rounds = A.get('roundNum');
  out.winner = A.get('gameOver') || null;
  out.hubErrors = hub.errors.slice(0, 10);
  out.outOfSync = hub.outOfSync.slice(0, 10);
  return out;
}

function report(files) {
  const tot = { episodes: 0, presses: 0, throws: 0, double: 0, heavy: 0, heal: 0, noResponse: 0, desync: 0, errors: 0, hubErrors: 0, outOfSync: 0 };
  const noResp = {}, examples = { noResponse: [], desync: [], errors: [], hubErrors: [], outOfSync: [] }, prints = [];
  for (const f of files.sort()) {
    const c = JSON.parse(fs.readFileSync(f, 'utf8')); prints.push(c.fingerprint);
    for (const e of c.episodes) {
      tot.episodes++; tot.presses += e.presses; tot.throws += e.throws; tot.double += e.items.double; tot.heavy += e.items.heavy; tot.heal += e.items.heal;
      tot.noResponse += e.noResponse.length; tot.desync += e.desync.length; tot.errors += e.errors.length; tot.hubErrors += e.hubErrors.length; tot.outOfSync += e.outOfSync.length;
      e.noResponse.forEach(x => { const key = x.button + (x.already ? ' (already selected)' : '') + ' charges=' + JSON.stringify(x.state.ch) + ' turn=' + x.state.turn; noResp[key] = (noResp[key] || 0) + 1; if (examples.noResponse.length < 8) examples.noResponse.push({ seed: e.seed, ...x }); });
      ['desync', 'errors', 'hubErrors', 'outOfSync'].forEach(k => e[k].forEach(x => { if (examples[k].length < 8) examples[k].push({ seed: e.seed, x }); }));
    }
  }
  const fp = crypto.createHash('sha256').update(prints.join('\n')).digest('hex').slice(0, 16);
  console.log(JSON.stringify({ totals: tot, noResponseByButton: Object.entries(noResp).sort((a, b) => b[1] - a[1]).slice(0, 20), examples, fingerprint: fp }, null, 1));
}

if (argv.includes('--replay')) { const r = episode(+opt('replay', 0), true); console.log(JSON.stringify(r, null, 1)); process.exit(r.desync.length || r.errors.length || r.outOfSync.length ? 1 : 0); }

const FROM = +opt('from', 0), COUNT = +opt('count', 10), BASE = +opt('seed-base', 71000), OUT = opt('out', '');
const t0 = Date.now(), episodes = [];
for (let e = FROM; e < FROM + COUNT; e++) episodes.push(episode(BASE + e, false));
const fingerprint = crypto.createHash('sha256').update(JSON.stringify(episodes)).digest('hex').slice(0, 16);
const chunk = { from: FROM, count: COUNT, seedBase: BASE, seconds: (Date.now() - t0) / 1000, fingerprint, episodes };
if (OUT) { fs.mkdirSync(path.dirname(OUT), { recursive: true }); fs.writeFileSync(OUT + '.tmp', JSON.stringify(chunk)); fs.renameSync(OUT + '.tmp', OUT); }
const bad = episodes.filter(e => e.desync.length || e.errors.length || e.outOfSync.length).length;
console.log('sim_room_items from', FROM, 'count', COUNT, 'seconds', chunk.seconds, 'fingerprint', fingerprint, 'bad_episodes', bad, 'no_response_presses', episodes.reduce((s, e) => s + e.noResponse.length, 0));
process.exit(0);
