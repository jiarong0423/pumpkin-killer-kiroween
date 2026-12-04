#!/usr/bin/env node
'use strict';
// Every control, every phase, by the numbers (owner 2026-12-05: "test everything once, numeric analysis: does each press respond, and is the value right").
// The REAL page (scripts/page_harness.js, a Node vm with a stub DOM: no rendering, no real clicks) plays local matches against the computer:
// 1v1, 2v2 and 3v3, at easy / normal / hard, random heroes. In four phases (start screen, my turn, the computer's turn, after the match)
// it presses a seeded random set of the page's controls through their own handlers (the inline onclick code of index.html, the start and
// coin buttons' onclick, the hero thumbnails, the scenes) and records, per press, whether anything the player sees changed:
// game values (selection, items, ultimate, shield, energy, hp, hero, level, settings, language), element values (hidden, text, class,
// disabled) and new toasts. Nothing is assumed to be "fine": every silent press is counted and listed with its state.
// Value checks after every press and every throw: no NaN, hp in [0, max], item charges never negative or above the start and never
// rising, energy in [0, 3], volumes in [0, 1], the computer's level one of easy/normal/hard, the level the match uses equal to the one
// chosen before it started, and the computer's hits per throw by level and team size.
//   node scripts/sim_all_controls.js --from 0 --count 30 [--seed-base 81000] --out FILE      (one chunk, atomic write)
//   node scripts/sim_all_controls.js --replay N                                               (one episode, printed)
//   node scripts/sim_all_controls.js --report FILE...                                         (merged tables and a combined fingerprint)
// Episode i: team [1,2,3][i % 3], level [easy,normal,hard][floor(i / 3) % 3], seed seed-base + i. Same arguments, same output.
const fs = require('fs'), path = require('path'), crypto = require('crypto');
const argv = process.argv.slice(2), opt = (k, d) => { const i = argv.indexOf('--' + k); return i >= 0 && argv[i + 1] !== undefined ? argv[i + 1] : d; };
if (argv.includes('--report')) { const rest = argv.slice(argv.indexOf('--report') + 1).filter(a => !a.startsWith('--')); report(rest); process.exit(0); }
const { loadPage } = require('./page_harness');
const HTML = fs.readFileSync(path.join(__dirname, '..', 'index.html'), 'utf8');
const HEROES = ['skeleton', 'wizard', 'bat', 'knight', 'reaper', 'bride', 'hunchback', 'hag'], LEVELS = ['easy', 'normal', 'hard'];

// ---- the controls, read from the markup (nothing hand-picked) plus the ones wired in script
function inlineControls() {
  const head = HTML.slice(0, HTML.indexOf('<script'));
  const re = /<(button|input|select|div|span|a)\b([^>]*?)\bon(click|input|change)="([^"]*)"/g, out = [];
  let m; while ((m = re.exec(head))) { const id = (/\bid="([^"]+)"/.exec(m[2]) || [])[1] || ''; out.push({ name: (id || m[4]).slice(0, 48), id, code: m[4], input: m[3] !== 'click' }); }
  return out;
}
const CONTROLS = inlineControls().concat(
  [{ name: 'start-go', id: 'start-go', code: "(document.getElementById('start-go').onclick || function(){})()" },
   { name: 'daily-btn', id: 'daily-btn', code: "(document.getElementById('daily-btn').onclick || function(){})()" },
   { name: 'coin-call-heads', id: 'coin-call-heads', code: "(typeof document.getElementById('coin-call-heads').onclick === 'function' ? document.getElementById('coin-call-heads').onclick() : 0)" },
   { name: 'coin-call-tails', id: 'coin-call-tails', code: "(typeof document.getElementById('coin-call-tails').onclick === 'function' ? document.getElementById('coin-call-tails').onclick() : 0)" },
   { name: 'settings-backdrop', id: 'settings-backdrop', code: 'closeSettings()' },
   { name: 'scene-next', id: '', code: "(typeof selectScene === 'function' && typeof curIdx === 'function' ? selectScene(curIdx() + 1, true) : (() => { throw new TypeError('scene board: selectScene is not a function here (block-local in showStartScreen, the stub DOM cannot build the board)'); })())" }],
  HEROES.map(h => ({ name: 'thumb:' + h, id: '', code: "selectPickedHero('" + h + "')" })));
// Where each control sits in the markup (its ancestors' ids and classes) and which ids start with the hidden attribute
const TREE = (() => {
  const head = HTML.slice(HTML.indexOf('<body'), HTML.indexOf('<script', HTML.indexOf('<body')));
  const VOID = new Set(['br', 'img', 'input', 'meta', 'link', 'hr', 'source', 'wbr', 'area', 'col', 'embed', 'param', 'track']);
  const re = /<(\/?)([a-zA-Z][a-zA-Z0-9-]*)\b([^>]*?)(\/?)>/g, stack = [], byCode = new Map(), hiddenAttr = {};
  let m; while ((m = re.exec(head))) {
    const close = m[1] === '/', tag = m[2].toLowerCase(), attrs = m[3];
    if (close) { for (let k = stack.length - 1; k >= 0; k--) if (stack[k].tag === tag) { stack.length = k; break; } continue; }
    const id = (/\bid="([^"]+)"/.exec(attrs) || [])[1] || '', cls = (/\bclass="([^"]+)"/.exec(attrs) || [])[1] || '';
    if (id) hiddenAttr[id] = /(^|\s)hidden(\s|=|$)/.test(attrs);
    const oc = (/\bon(?:click|input|change)="([^"]*)"/.exec(attrs) || [])[1];
    if (oc !== undefined) byCode.set(oc, { ids: stack.map(x => x.id).filter(Boolean).concat(id ? [id] : []), classes: stack.map(x => x.cls).join(' ') + ' ' + cls });
    if (!VOID.has(tag) && m[4] !== '/') stack.push({ tag, id, cls });
  }
  return { byCode, hiddenAttr };
})();
const CSS_HIDDEN = /\bhero-selector\b/;   // index.html: #bottom-dock .hero-selector { display: none !important; } (the in-dock hero switch is never shown)
CONTROLS.forEach(c => { const t = TREE.byCode.get(c.code); c.ancestors = t ? t.ids : (c.id ? [c.id] : []); c.cssHidden = !!(t && CSS_HIDDEN.test(t.classes)); c.startScreen = c.ancestors.includes('start-screen') || ['start-go', 'daily-btn', 'scene-next'].includes(c.name) || /^thumb:/.test(c.name); if (/^coin-call/.test(c.name)) c.ancestors = ['coin-toss', 'coin-call', c.id]; if (c.name === 'settings-backdrop') c.ancestors = ['settings-backdrop']; });
const ENDERS = new Set(['reset-btn', 'force-end-btn']);   // they end the match: pressed only in the last phase of an episode
const WATCH_IDS = Array.from(new Set(CONTROLS.map(c => c.id).filter(Boolean).concat(['instruction-pill', 'settings-sheet', 'help-panel', 'help-overlay', 'first-hint', 'start-screen', 'coin-toss', 'coin-overlay', 'supply-slot', 'badge-double', 'badge-heavy', 'badge-heal', 'badge-shield', 'turn-indicator', 'angle-display', 'power-display'])));

function rng(seed) { let a = seed >>> 0; return () => { a = (a + 0x6D2B79F5) >>> 0; let t = a; t = Math.imul(t ^ (t >>> 15), t | 1); t ^= t + Math.imul(t ^ (t >>> 7), t | 61); return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }
const pick = (r, a) => a[Math.floor(r() * a.length)];
function shuffle(r, a) { const b = a.slice(); for (let i = b.length - 1; i > 0; i--) { const j = Math.floor(r() * (i + 1)); [b[i], b[j]] = [b[j], b[i]]; } return b; }

const SNAP = `(() => { const prim = v => (v === null || ['string', 'number', 'boolean'].includes(typeof v)) ? v : undefined;
  const el = {}; ${JSON.stringify(WATCH_IDS)}.forEach(id => { const e = document.getElementById(id); const o = {}; ['hidden', 'textContent', 'innerText', 'className', 'disabled', 'value'].forEach(k => { let v; try { v = prim(e[k]); } catch (_) {} if (v !== undefined) o[k] = v; }); try { const d = prim(e.style && e.style.display); if (d !== undefined) o.display = d; } catch (_) {} try { const cl = e.classList && prim(e.classList.value); if (cl) o.cls = cl; } catch (_) {} if (Object.keys(o).length) el[id] = o; });
  const units = (typeof allUnits === 'function' ? allUnits() : []).map(u => [Math.round(u.hp * 10) / 10, u.maxHp, u.profile || '']);
  return JSON.stringify({ game: { matchStarted, gameOver, turn, selectedSkill, skillCharges, ultArmed, energy, ultUsed, defendMode: !!defendMode, knightPlacing: !!knightPlacing, moveMode: !!moveMode,
    currentHero, pickedHero, supply: JSON.parse(JSON.stringify(supply)), drops: drops.length, dropCount, levels: seats.level, seatKinds: [seats.left, seats.right], settings: settingsState, lang: I18N.getLang(), units, projectiles: projectiles.length },
    el, toasts: floatTexts.filter(f => !f.__old).map(f => String(f.text)) }); })()`;

function checkValues(s, startCharges, prevCharges, where, out) {
  const g = s.game, bad = what => { if (out.valueProblems.length < 40) out.valueProblems.push({ where, what }); out.valueProblemCount++; };
  if (/NaN|Infinity/.test(JSON.stringify(g))) bad('NaN or Infinity in the game values');
  g.units.forEach(([hp, max]) => { if (!(hp >= 0 && hp <= max)) bad('hp out of range ' + hp + '/' + max); });
  ['player', 'ai'].forEach(t => ['double', 'heavy', 'heal'].forEach(k => { const v = g.skillCharges[t][k]; if (!(v >= 0) || v > startCharges[t][k]) bad(t + ' ' + k + ' charge ' + v + ' outside 0..' + startCharges[t][k]); if (prevCharges && v > prevCharges[t][k]) bad(t + ' ' + k + ' charge rose ' + prevCharges[t][k] + ' -> ' + v); }));
  ['player', 'ai'].forEach(t => { if (!(g.energy[t] >= 0 && g.energy[t] <= 3)) bad(t + ' energy ' + g.energy[t]); });
  if (!(g.settings.effectsVolume >= 0 && g.settings.effectsVolume <= 1) || !(g.settings.musicVolume >= 0 && g.settings.musicVolume <= 1)) bad('volume out of range ' + g.settings.effectsVolume + ' / ' + g.settings.musicVolume);
  if (!LEVELS.includes(g.settings.aiLevel) || !['easy', 'normal', 'hard', 'smart'].includes(g.levels.right)) bad('level ' + g.settings.aiLevel + ' / ' + g.levels.right);
}

function episode(i, seedBase, verbose) {
  const team = [1, 2, 3][i % 3], level = LEVELS[Math.floor(i / 3) % 3], seed = seedBase + i, r = rng(seed);
  const out = { i, seed, team, level, hero: null, presses: [], valueProblems: [], valueProblemCount: 0, errors: [], aiThrows: 0, aiHits: 0, myThrows: 0, supplyGot: 0, supplyUsed: 0, dropsMax: 0, levelAtStart: null, levelInMatch: [], rounds: 0, winner: null };
  let P;
  try { P = loadPage({ team, seed: seed * 7 + 1, storage: { pk_ui_settings: JSON.stringify({ aiLevel: level }) } }); } catch (e) { out.errors.push('load: ' + String(e.message).slice(0, 200)); return out; }
  const ev = c => P.eval(c);
  ev(`${JSON.stringify(WATCH_IDS)}.forEach(id => { const e = document.getElementById(id); const set = new Set(); e.classList = { add: (...c) => c.forEach(x => set.add(x)), remove: (...c) => c.forEach(x => set.delete(x)), toggle: (c, f) => { const on = f === undefined ? !set.has(c) : !!f; if (on) set.add(c); else set.delete(c); return on; }, contains: c => set.has(c), get value() { return Array.from(set).sort().join(' '); } }; })`);   // the stub's classList forgets: give the watched elements one that remembers
  let now = 0, nextId = 1; const pending = new Map(), lastFired = [];
  P.context.__now = () => now;   // a fake clock with working clearTimeout: a timer fires only when its delay has passed, a cleared one never fires
  P.timers.splice(0);
  ev(`(() => { const h = ${JSON.stringify(TREE.hiddenAttr)}; Object.keys(h).forEach(id => { const e = document.getElementById(id); if (typeof e.hidden !== 'boolean') e.hidden = h[id]; }); return true; })()`);   // the stub DOM starts with the markup's hidden attributes
  P.context.setTimeout = (fn, ms) => { const id = nextId++; if (typeof fn === 'function' && !/^function updateStartGate/.test(String(fn))) pending.set(id, { fn, due: now + (+ms || 0) }); return id; };
  P.context.clearTimeout = id => { pending.delete(id); };
  const drain = (dtMs = 0) => { now += dtMs; let fired = 0;
    for (let guard = 0; guard < 200; guard++) {
      let best = null; for (const [id, x] of pending) if (x.due <= now && (!best || x.due < best[1].due || (x.due === best[1].due && id < best[0]))) best = [id, x];
      if (!best) break; pending.delete(best[0]); fired++;
      lastFired.push({ at: now, fn: String(best[1].fn).replace(/\s+/g, ' ').slice(0, 160), turn: ev('turn') }); if (lastFired.length > 6) lastFired.shift();
      try { best[1].fn(); } catch (e) { out.errors.push('timer: ' + String(e.message).slice(0, 160)); }
    }
    return fired; };
  const ready = () => ev("!gameOver && turn === 'player' && isHumanTurn() && !projectiles.length && !isCharging");
  function pump(maxSteps) {   // timers and physics until it is my turn or the match is over
    for (let k = 0; k < maxSteps; k++) {
      if (ev('!!gameOver')) return 'over';
      if (k > 2 && ready()) return 'mine';
      const n = drain(20);
      if (ev('projectiles.length > 0 || turn === "busy" || turn === "ai" || !!diceRoll')) ev('hitStop = 0; updatePhysics(0.02)');
      else if (!n) { ev('updatePhysics(0.02)'); }
      if (ev("document.getElementById('coin-toss').hidden === false && document.getElementById('coin-call').hidden === false && typeof document.getElementById('coin-call-heads').onclick === 'function'")) { try { ev("document.getElementById('coin-call-heads').onclick()"); } catch (_) {} }
    }
    return 'stuck';
  }
  let startCharges = null, prevCharges = null, turnPresses = [];
  function visible(c) {
    if (c.cssHidden) return 'css hidden';
    if (c.startScreen && ev('matchStarted')) return 'start screen gone';
    for (const id of c.ancestors) if (ev('document.getElementById(' + JSON.stringify(id) + ').hidden === true')) return 'hidden: ' + id;
    return '';
  }
  function press(phase, c) {
    const why = visible(c);
    if (why) { out.presses.push({ phase, control: c.name, team, result: 'not visible', why }); return null; }
    ev('floatTexts.forEach(f => { f.__old = true; })');
    const before = ev(SNAP); let threw = null;
    const code = c.input ? c.code.replace(/this\.value/g, String(Math.floor(r() * 101))) : c.code;
    try { ev(code); } catch (e) { threw = String(e.message).slice(0, 160); }
    const after = ev(SNAP), b = JSON.parse(before), a = JSON.parse(after);
    const gameChanged = JSON.stringify(b.game) !== JSON.stringify(a.game), elChanged = JSON.stringify(b.el) !== JSON.stringify(a.el);
    const harness = threw && /cloneNode|is not a function|is not iterable/.test(threw);   // the stub DOM has no templates or real nodes: not a game error, listed apart
    if (c.name === 'supply-slot' && b.game.supply.player && !a.game.supply.player) { out.supplyUsed++; if (startCharges && startCharges.player[b.game.supply.player] !== undefined) { startCharges.player[b.game.supply.player]++; if (prevCharges) prevCharges = JSON.parse(JSON.stringify(prevCharges)), prevCharges.player[b.game.supply.player]++; } }   // a supply pickup of an item adds one charge
    turnPresses.push(c.name);
    const row = { phase, control: c.name, team, result: harness ? 'harness' : threw ? 'threw' : gameChanged ? 'value' : elChanged ? 'element' : a.toasts.length ? 'toast' : 'nothing' };
    if (a.toasts.length) row.toasts = a.toasts.slice(0, 3);
    if (gameChanged || elChanged) row.changed = Object.keys(a.game).filter(k => JSON.stringify(a.game[k]) !== JSON.stringify(b.game[k])).concat(Object.keys(Object.assign({}, a.el, b.el)).filter(k => JSON.stringify(a.el[k]) !== JSON.stringify(b.el[k])).map(k => '#' + k)).slice(0, 8);
    if (threw) row.error = threw;
    if (row.result === 'nothing') row.state = { turn: b.game.turn, matchStarted: b.game.matchStarted, gameOver: b.game.gameOver, sel: b.game.selectedSkill, ch: b.game.skillCharges.player, ult: b.game.ultArmed.player, energy: b.game.energy.player, ultUsed: b.game.ultUsed.player, hero: b.game.currentHero, level: b.game.settings.aiLevel, def: b.game.defendMode, knight: b.game.knightPlacing };
    out.presses.push(row);
    if (startCharges) { checkValues(a, startCharges, prevCharges, phase + ' after ' + c.name, out); prevCharges = a.game.skillCharges; }
    if (verbose) console.log(phase, c.name, row.result, (row.toasts || []).join('|'), row.error || '');
    return a;
  }
  const pool = phase => CONTROLS.filter(c => !ENDERS.has(c.id) && !(phase !== 'start' && (c.name === 'start-go' || c.name === 'daily-btn')));
  try {
    // the page's ready step (index.html, after the dictionaries load: I18N.init, I18N.apply, updateShieldButton, initStartScreen, applySettings, showStartScreen). It is a promise callback, and this run is
    // synchronous, so it never ran before 2026-12-05 05:40: start-go, daily-btn, friends-btn and the lobby were not wired, and the stored level was not applied. Run it here, on the fake clock.
    out.ready = [];
    for (const step of ['I18N.init("en")', 'I18N.apply(document)', 'updateShieldButton()', 'initStartScreen()', 'applySettings()', 'showStartScreen()']) { try { ev(step); out.ready.push(step + ' ok'); } catch (e) { const m = String(e.message).slice(0, 120); out.ready.push(step + ' ' + (/cloneNode|is not a function|is not iterable/.test(m) ? 'harness: ' : 'ERROR: ') + m); if (!/cloneNode|is not a function|is not iterable/.test(m)) out.errors.push('ready ' + step + ': ' + m); } }
    if (ev("document.getElementById('start-go').onclick !== startMatch")) out.errors.push('start-go is not wired to startMatch after the ready step');
    if (ev('settingsState.aiLevel') !== level) { out.valueProblems.push({ where: 'load', what: 'the stored level ' + level + ' was not loaded: settingsState.aiLevel = ' + ev('settingsState.aiLevel') }); out.valueProblemCount++; }
    // phase: the start screen (the level was chosen in settings before loading; presses may change it, the match must use the last one)
    for (const c of shuffle(r, pool('start')).slice(0, 4 + Math.floor(r() * 10))) press('start', c);
    out.hero = ev('pickedHero'); out.levelAtStart = ev('settingsState.aiLevel');
    if (!ev('matchStarted')) ev("document.getElementById('start-go').onclick && document.getElementById('start-go').onclick()");   // a start-go or daily-btn press above may have started it already: a person cannot press start twice (the start screen hides)
    if (!ev('matchStarted')) { ev('startMatch()'); }
    if (!ev('matchStarted')) { out.errors.push('the match did not start'); return out; }
    startCharges = JSON.parse(ev('JSON.stringify(skillCharges)')); prevCharges = startCharges;
    ev('var __thr = { player: 0, ai: 0 }; var __oe = executeThrow; executeThrow = function (team) { if (!remoteApplying) __thr[team === "ai" ? "ai" : "player"]++; __thr.last = { team: String(team), args: arguments.length, follow: !!relayDoubleFollow, sel: selectedSkill }; return __oe.apply(this, arguments); };');
    let hadSupply = false;
    ev('var __q = null; var __oq = queueAiThrow; queueAiThrow = function () { __q = { turn: turn, active: activeSide(), round: roundNum, stun: !!(ai.stun || ai.stunNow) }; return __oq.apply(this, arguments); };');
    ev('var __ev = []; ["advanceAfterAttack", "executeThrow", "triggerAITurn", "tryAiDefend", "resolveRound", "routeAfterTurn", "rotateAfterTurn", "aiAttackNow", "queueAiThrow", "startDiceRoll"].forEach(function (n) { try { var o = eval(n); if (typeof o !== "function") return; var w = function () { __ev.push({ t: __now(), f: n, turn: turn, round: roundNum, ai: ai.id, args: Array.prototype.slice.call(arguments, 0, 2).map(String).join(",").slice(0, 30), sel: selectedSkill, proj: projectiles.length, late: lateHits, follow: !!relayDoubleFollow }); if (__ev.length > 40) __ev.shift(); return o.apply(this, arguments); }; eval(n + " = w"); } catch (_) {} });');
    ev('var __rot = []; var __or = rotateAfterTurn; rotateAfterTurn = function (team) { __rot.push({ t: __now(), team: String(team), round: roundNum }); return __or.apply(this, arguments); };');
    let rotSeen = 0;
    const rotCheck = where => { const rot = JSON.parse(ev('JSON.stringify(__rot)')); for (let k = Math.max(1, rotSeen); k < rot.length; k++) if (rot[k].team === rot[k - 1].team) { out.valueProblems.push({ where, what: 'the ' + rot[k].team + ' turn ended twice in a row (one throw, two turn advances)', ends: rot.slice(Math.max(0, k - 2), k + 1), events: JSON.parse(ev('JSON.stringify(__ev.slice(-22))')) }); out.valueProblemCount++; } rotSeen = rot.length; };
    out.levelInMatch.push(ev('levelFor("right")'));
    if (out.levelInMatch[0] !== out.levelAtStart) { out.valueProblems.push({ where: 'match start', what: 'level chosen ' + out.levelAtStart + ' but the match uses ' + out.levelInMatch[0] }); out.valueProblemCount++; }
    for (let turnNo = 0; turnNo < 60; turnNo++) {
      const leftHp0 = JSON.parse(ev('JSON.stringify(unitsOf("left").map(u => u.hp))'));
      const aiThrowsBefore = ev('__thr.ai');
      // the computer's turn: press while it plays
      let state = 'x';
      for (let k = 0; k < 4000; k++) {
        if (ev('!!gameOver')) { state = 'over'; break; }
        if (k > 2 && ready()) { state = 'mine'; break; }
        if (ev("turn === 'ai' || turn === 'busy'") && r() < 0.004) for (const c of shuffle(r, pool('theirTurn')).slice(0, 1 + Math.floor(r() * 2))) press('theirTurn', c);
        drain(20); ev('hitStop = 0; updatePhysics(0.02)');
        const sp = ev('!!supply.player'); if (sp && !hadSupply) out.supplyGot++; hadSupply = sp; out.dropsMax = Math.max(out.dropsMax, ev('dropCount'));
        if (ev("document.getElementById('coin-toss').hidden === false && document.getElementById('coin-call').hidden === false && typeof document.getElementById('coin-call-heads').onclick === 'function'")) { try { ev("document.getElementById('coin-call-heads').onclick()"); } catch (_) {} }
      }
      out.aiThrows = ev('__thr.ai');
      if (out.aiThrows > aiThrowsBefore) { const leftHp1 = JSON.parse(ev('JSON.stringify(unitsOf("left").map(u => u.hp))')); if (leftHp1.some((h, j) => h < leftHp0[j])) out.aiHits++; }
      if (state === 'over') break;
      if (state !== 'mine') { out.errors.push('stuck waiting for my turn at turn ' + turnNo + ': ' + ev("JSON.stringify({ turn, p: projectiles.length, dice: !!diceRoll, over: gameOver })")); break; }
      out.levelInMatch.push(ev('levelFor("right")'));
      rotCheck('my turn ' + turnNo);
      const shotTimers = Array.from(pending.values()).filter(x => /executeThrow|clearSkillSelection|selectedSkill|fire\(\)/.test(String(x.fn)));   // the harness clearTimeout does nothing, so only timers that shoot or change the chosen item count
      if (shotTimers.length) { out.valueProblems.push({ where: 'my turn ' + turnNo, what: 'my turn began while ' + shotTimers.length + ' shot/selection timer(s) of the previous turn still wait', at: JSON.parse(ev('JSON.stringify({ turn, active: activeSide(), aiArmed: !!ai.armed, aiAnim: ai.animState, round: roundNum, q: typeof __q === "undefined" ? null : __q })')), lastFired: lastFired.slice(), events: JSON.parse(ev('JSON.stringify(__ev.slice(-22))')), timers: shotTimers.map(x => ({ inMs: x.due - now, fn: String(x.fn).replace(/\s+/g, ' ').slice(0, 140) })) }); out.valueProblemCount++; }
      // my turn: presses, then a throw
      turnPresses = [];
      for (const c of shuffle(r, pool('myTurn')).slice(0, 2 + Math.floor(r() * 6))) { press('myTurn', c); if (ev('!!gameOver')) break; }
      if (ev('!!gameOver')) break;
      ev('if (typeof toggleSettings === "function") toggleSettings(false); if (typeof toggleHelp === "function") toggleHelp(false); if (knightPlacing) toggleUltimate(); if (defendMode && !knightPlacing) toggleShieldDefend(); if (moveMode) moveMode = false;');
      if (!ready()) { const st = pump(3000); if (st !== 'mine') { if (st === 'over') break; out.errors.push('not my turn after the presses: ' + st); break; } }
      const angle = 25 + Math.floor(r() * 56), power = 12 + Math.floor(r() * (ev('MAX_POWER') - 11));
      const sel = ev('selectedSkill'), ch0 = JSON.parse(ev('JSON.stringify(skillCharges.player)'));
      try {
        ev('setAngleOf("left", ' + angle + '); isCharging = true; chargeStart = -1000; chargePower = ' + power + '; releaseAndThrow()');
        const thrBefore = ev('__thr.player');
        for (let k = 0; k < 800 && ev('__thr.player') === thrBefore; k++) { drain(10); ev('hitStop = 0; updatePhysics(0.01)'); }   // the throw animation releases the shell and then takes the item charge (a shell still flying from before does not count)
        if (ev('__thr.player') === thrBefore && !ev('!!gameOver')) out.errors.push('my throw never left the hand at turn ' + turnNo);
      } catch (e) { out.errors.push('throw: ' + String(e.message).slice(0, 160)); break; }
      out.myThrows++;
      const ch1 = JSON.parse(ev('JSON.stringify(skillCharges.player)'));
      if ((sel === 'double' || sel === 'heavy') && ch0[sel] > 0 && ch1[sel] !== ch0[sel] - 1) { out.valueProblems.push({ where: 'throw ' + turnNo, what: sel + ' chosen with ' + ch0[sel] + ' left, after the throw ' + ch1[sel], pressesThisTurn: turnPresses.slice(), hero: ev('currentHero'), team, detail: JSON.parse(ev('JSON.stringify({ last: __thr.last, left: unitsOf("left").map(u => [u.profile || "", u.animState, !!u.onRelease, Math.round((u.animProgress || 0) * 100) / 100, Math.round(u.hp)]), active: activeSide(), turn })')), timersPending: P.timers.length, selNow: ev('selectedSkill') }); out.valueProblemCount++; }
      const s = JSON.parse(ev(SNAP)); checkValues(s, startCharges, prevCharges, 'after throw ' + turnNo, out); prevCharges = s.game.skillCharges;
    }
    // phase: after the match (or at the turn cap), then the controls that end a match
    for (const c of shuffle(r, pool('over')).slice(0, 3 + Math.floor(r() * 6))) press(ev('!!gameOver') ? 'over' : 'capped', c);
    startCharges = null; prevCharges = null;   // reset and force-end start over: a new match may refill the items
    for (const c of CONTROLS.filter(c => ENDERS.has(c.id))) press('end', c);
  } catch (e) { out.errors.push('episode: ' + String(e.message).slice(0, 200)); }
  out.rounds = ev('roundNum'); out.winner = ev('gameOver || null');
  out.levelInMatch = Array.from(new Set(out.levelInMatch));
  if (out.levelInMatch.length > 1) { out.valueProblems.push({ where: 'match', what: 'the computer level changed during the match: ' + out.levelInMatch.join(' -> ') }); out.valueProblemCount++; }
  return out;
}

if (argv.includes('--replay')) { const e = episode(+opt('replay', 0), +opt('seed-base', 81000), true); console.log(JSON.stringify(Object.assign({}, e, { presses: e.presses.length }), null, 1)); process.exit(e.errors.length || e.valueProblemCount ? 1 : 0); }
const FROM = +opt('from', 0), COUNT = +opt('count', 30), SEEDBASE = +opt('seed-base', 81000), OUT = opt('out', '');
const t0 = Date.now(), eps = [];
for (let i = FROM; i < FROM + COUNT; i++) eps.push(episode(i, SEEDBASE));
const fp = crypto.createHash('sha256').update(JSON.stringify(eps)).digest('hex').slice(0, 16);
const chunk = { from: FROM, count: COUNT, seedBase: SEEDBASE, seconds: (Date.now() - t0) / 1000, fingerprint: fp, controls: CONTROLS.length, episodes: eps };
if (OUT) { fs.writeFileSync(OUT + '.tmp', JSON.stringify(chunk)); fs.renameSync(OUT + '.tmp', OUT); }
console.log('sim_all_controls from ' + FROM + ' count ' + COUNT + ' seconds ' + chunk.seconds + ' fingerprint ' + fp + ' errors ' + eps.reduce((s, e) => s + e.errors.length, 0) + ' value_problems ' + eps.reduce((s, e) => s + e.valueProblemCount, 0) + ' presses ' + eps.reduce((s, e) => s + e.presses.length, 0));
process.exit(0);

function report(files) {
  const table = {}, nothingEx = {}, errors = [], values = [], prints = [], hits = {}, tot = { episodes: 0, presses: 0, nothing: 0, threw: 0, harness: 0, errors: 0, valueProblems: 0, myThrows: 0, aiThrows: 0, supplyGot: 0, supplyUsed: 0, episodesWithDrops: 0 };
  for (const f of files.sort()) {
    const c = JSON.parse(fs.readFileSync(f, 'utf8')); prints.push(c.fingerprint);
    for (const e of c.episodes) {
      tot.episodes++; tot.errors += e.errors.length; tot.valueProblems += e.valueProblemCount; tot.myThrows += e.myThrows; tot.aiThrows += e.aiThrows; tot.supplyGot += e.supplyGot; tot.supplyUsed += e.supplyUsed; if (e.dropsMax > 0) tot.episodesWithDrops++;
      e.errors.forEach(x => { if (errors.length < 15) errors.push({ i: e.i, x }); });
      e.valueProblems.forEach(x => { if (values.length < 25) values.push({ i: e.i, team: e.team, level: e.level, x }); });
      const hk = e.team + 'v' + e.team + ' ' + e.level; hits[hk] = hits[hk] || { aiThrows: 0, aiHitTurns: 0 }; hits[hk].aiThrows += e.aiThrows; hits[hk].aiHitTurns += e.aiHits;
      for (const p of e.presses) {
        tot.presses++; if (p.result === 'nothing') tot.nothing++; if (p.result === 'threw') tot.threw++; if (p.result === 'harness') tot.harness++; if (p.result === 'not visible') tot.notVisible = (tot.notVisible || 0) + 1;
        const k = p.control + ' | ' + p.phase; const row = table[k] = table[k] || { pressed: 0, value: 0, element: 0, toast: 0, nothing: 0, threw: 0, harness: 0, 'not visible': 0 }; row.pressed++; row[p.result]++;
        if (p.changed) { const ck = row.changedKeys = row.changedKeys || {}; p.changed.forEach(x => { ck[x] = (ck[x] || 0) + 1; }); }
        if (p.result === 'nothing' || p.result === 'threw') { const ex = nothingEx[k] = nothingEx[k] || []; if (ex.length < 3) ex.push({ i: e.i, team: e.team, state: p.state, error: p.error }); }
      }
    }
  }
  const fp = crypto.createHash('sha256').update(prints.join('\n')).digest('hex').slice(0, 16);
  const silent = Object.entries(table).filter(([, v]) => v.nothing || v.threw).sort((a, b) => (b[1].nothing + b[1].threw) - (a[1].nothing + a[1].threw)).map(([k, v]) => ({ control: k, ...v, examples: nothingEx[k] }));
  Object.values(hits).forEach(h => { h.hitTurnsPerAiTurnWithThrow = h.aiThrows ? Math.round(h.aiHitTurns / h.aiThrows * 1000) / 1000 : null; });
  console.log(JSON.stringify({ totals: tot, silentOrThrew: silent, valueProblems: values, errors, computerByTeamAndLevel: hits, table, fingerprint: fp }, null, 1));
}
