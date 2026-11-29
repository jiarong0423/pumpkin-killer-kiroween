// Local 2v2: scripted host (red, necromancer) and scripted guest (white, pumpkin guard), computer in the other seats.
// Part 1: an MCP agent joins by room code only and the lobby label of that seat is read.
// Part 2: both thrown/placed ultimates are used (energy is set to 3 on both pages, a test shortcut) and after every settled throw
// the two pages are compared: health of every unit, number of wall points, "differs" console lines.  node ult_check.mjs OUT_DIR
import { spawn } from 'child_process'; import fs from 'fs'; import path from 'path';
import * as L from '../sim_20261126/feature_rt/lib.mjs';
import os from 'os';
// own browser: only the live site resolves (the shared helper allows 127.0.0.1 only)
const mine = [];
process.on('exit', () => { for (const [proc, dir] of mine) { try { proc.kill('SIGKILL'); fs.rmSync(dir, { recursive: true, force: true }); } catch (_) {} } });
async function liveChrome(slot) {
  const port = 8980 + slot * 3 + 40; const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'pk-live-'));
  const proc = spawn('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome', ['--headless=new', '--remote-debugging-port=' + port, '--user-data-dir=' + dir, '--no-first-run', '--mute-audio', '--disable-background-networking', '--disable-component-update', '--autoplay-policy=no-user-gesture-required', '--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE pumpkin.jace0423.com', '--window-size=1400,900', 'about:blank'], { stdio: 'ignore' });
  mine.push([proc, dir]);
  for (let i = 0; i < 150; i++) { try { if ((await fetch(`http://127.0.0.1:${port}/json/version`)).ok) return { port, proc }; } catch (_) {} await L.sleep(100); }
  throw new Error('chrome did not start');
}
const OUT = path.resolve(process.argv[2]); fs.mkdirSync(OUT, { recursive: true });
const PY = fs.existsSync('/opt/anaconda3/bin/python3') ? '/opt/anaconda3/bin/python3' : 'python3';
const res = { checks: {}, problems: [], samples: [] };
const ok = (k, v, detail) => { res.checks[k] = { pass: !!v, detail }; if (!v) res.problems.push(k + (detail !== undefined ? ': ' + JSON.stringify(detail).slice(0, 300) : '')); };
const LIVE = 'https://pumpkin.jace0423.com';   // one test room on the live site; same checks as the local run
let sid = null;
async function rpc(payload) {
  const headers = { 'Content-Type': 'application/json', Accept: 'application/json, text/event-stream', 'MCP-Protocol-Version': '2025-03-26' };
  if (sid) headers['Mcp-Session-Id'] = sid;
  const r = await fetch(LIVE + '/mcp', { method: 'POST', headers, body: JSON.stringify(payload) });
  sid = r.headers.get('mcp-session-id') || sid; const body = await r.text();
  const data = body.includes('data:') ? body.split('\n').filter(l => l.startsWith('data:')).pop().slice(5) : body;
  return data.trim() ? JSON.parse(data) : {};
}
const tool = async (name, args) => { const r = await rpc({ jsonrpc: '2.0', id: 3, method: 'tools/call', params: { name, arguments: args } }); const t = (r.result?.content || []).map(c => c.text || '').join(''); try { return JSON.parse(t); } catch { return { raw: t }; } };
const MY = "(() => { try { return isHumanTurn() && !isCharging && !diceRoll && !moveMode && turn !== 'busy' && relayPlaying && !gameOver && !projectiles.length && !relayInbox.length; } catch (_) { return false; } })()";
const THROW = "(() => { const side = activeSide(); setAngleOf(side, 45 + Math.random() * 20); startCharging(); if (!isCharging) return 'no-charge'; chargeStart = performance.now() - 700; chargePower = 55 + Math.random() * 30; releaseAndThrow(); return 'thrown'; })()";
// state in world terms, so both pages are comparable
const STATE = "(() => { const hp = allUnits().map(u => localPerspective.worldUnitId(u.id) + '=' + Math.round(u.hp * 10) / 10).sort().join(); const seat = relaySnap().seat; const redWall = seat === 'white' ? aiKnightPts : knightPts; const whiteWall = seat === 'white' ? knightPts : aiKnightPts; return { hp, whiteWall: whiteWall.map(p => Math.round(localPerspective.x(p.x))).sort(), redWall: redWall.length, flying: projectiles.length, inbox: relayInbox.length, dice: !!diceRoll, round: roundNum, over: String(gameOver) }; })()";
const players = [{ name: 'Host', team: 'red', hero: 'reaper' }, { name: 'Guest', team: 'white', hero: 'knight' }];
try {
  await L.sleep(1500);
  for (let i = 0; i < 2; i++) { const q = players[i]; q.p = await L.openPage(await liveChrome(i), { name: q.name, seed: 61 + i, dev: L.DEV.desk, storage: { pk_name: q.name, pk_team_n: '2', pk_hint_seen: '1' } });
    await q.p.go(LIVE + '/index.html?lang=en&team=2'); }
  const [H, G] = players;
  await H.p.ev("lobbyStart('Host', { create: true }); 1"); await H.p.until("/^[A-Z0-9]{6}$/.test(document.getElementById('lobby-code').textContent)", 'code');
  const room = await H.p.ev("document.getElementById('lobby-code').textContent");
  await G.p.ev(`lobbyStart('Guest', { code: '${room}' }); 1`); await G.p.until('!!relaySeatId && !!lobbyState', 'joined'); await L.sleep(700);
  for (const q of players) { await q.p.ev("window.__lv = () => LobbyModel.view(lobbyState, relaySeatId); 1"); if ((await q.p.ev('__lv().myTeam')) !== q.team) { await q.p.ev(`(() => { const v = __lv(); lobbyCellAction(v.teams['${q.team}'].find(c => c.action === 'switch'), v); })()`); await L.sleep(700); } }
  await H.p.ev("for (const id of ['lobby-allow-ai','lobby-allow-agent']) { const e = document.getElementById(id); if (!e.checked) e.click(); } 1"); await L.sleep(800);
  // part 1: room-code agent label
  await rpc({ jsonrpc: '2.0', id: 1, method: 'initialize', params: { protocolVersion: '2025-03-26', capabilities: {}, clientInfo: { name: 'ult-check', version: '1' } } });
  await rpc({ jsonrpc: '2.0', method: 'notifications/initialized' });
  const joined = await tool('join_room', { room, seat: 'red', units: 2, claim: 1, heroes: ['hag'], name: 'CodeBot' });
  await L.sleep(2500);
  const labels = await H.p.ev("[...document.querySelectorAll('#lobby .lobby-cell')].map(li => li.textContent).filter(t => t.includes('CodeBot'))");
  ok('room_code_agent_joined', joined.ok === true, joined);
  ok('room_code_agent_label_not_human', labels.length > 0 && labels.every(t => !/Human/.test(t)), labels);
  await H.p.shot(path.basename(OUT) + '_lobby_codebot.png');
  await tool('leave_room', {}); await L.sleep(1500);
  // part 2: ultimates
  for (const q of players) { await q.p.ev(`lobbyPicks = ['${q.hero}']; lobbyRender(); document.getElementById('lobby-lock').click(); 1`); await q.p.until('__lv().myLocked', q.name + ' locked'); }
  await H.p.ev("fillOpenSlotsWithAi((v => ({ red: v.free.red, white: v.free.white }))(__lv())); 1"); await L.sleep(2500);
  await H.p.until("!document.getElementById('lobby-start').disabled", 'start enabled', 60000); await H.p.ev("document.getElementById('lobby-start').click(); 1");
  for (const q of players) await q.p.until("relayPlaying && matchStarted && document.getElementById('lobby').hidden", q.name + ' started', 60000);
  const used = { Host: 0, Guest: 0 }; let last = '', lastAt = Date.now(), t0 = Date.now(), wallSeen = null, flameMax = { Host: 0, Guest: 0 };
  while (Date.now() - t0 < 8 * 60000) {
    for (const q of players) {
      const other = q === H ? G : H;
      if (!(await q.p.ev(MY).catch(() => false))) { q.since = null; continue; }
      if (q.since == null) q.since = Date.now(); if (Date.now() - q.since < 1500) continue;
      if (used[q.name] < 2) {
        await q.p.ev('energy.player = 3; 1'); await other.p.ev('energy.ai = 3; 1'); await L.sleep(300);
        if (q === H) { await q.p.ev('toggleUltimate(); 1'); res.armed = (res.armed || 0) + ((await q.p.ev('ultArmed.player')) ? 1 : 0); used.Host++; await q.p.ev(THROW); }
        else {
          await q.p.ev('toggleUltimate(); knightPlaceAt(380, 400); knightPlaceAt(500, 400); knightPlaceAt(620, 400); 1'); used.Guest++; await L.sleep(1200);
          const a = await G.p.ev(STATE), b = await H.p.ev(STATE); wallSeen = wallSeen || { guest: a.whiteWall, host: b.whiteWall };
          await q.p.ev(THROW);
        }
      } else await q.p.ev(THROW);
      q.since = null;
    }
    for (const q of players) { const n = await q.p.ev("projectiles.filter(p => p.weapon === 'proj_flame').length").catch(() => 0); flameMax[q.name] = Math.max(flameMax[q.name], n); }
    const a = await H.p.ev(STATE), b = await G.p.ev(STATE);
    const quiet = !a.flying && !b.flying && !a.inbox && !b.inbox && !a.dice && !b.dice;
    const sig = JSON.stringify([a, b]);
    if (sig !== last) { last = sig; lastAt = Date.now(); }
    else if (quiet && Date.now() - lastAt > 900) {
      const prev = res.samples[res.samples.length - 1];
      if (!prev || prev.sig !== sig) res.samples.push({ sig, round: a.round, same: a.hp === b.hp && a.redWall === b.redWall && JSON.stringify(a.whiteWall) === JSON.stringify(b.whiteWall), host: a, guest: b });
    }
    if (a.over !== 'null' && b.over !== 'null') break;
    if (Date.now() - lastAt > 90000) { res.problems.push('nothing changed for 90 s'); break; }
    await L.sleep(150);
  }
  await L.sleep(2000);
  const a = await H.p.ev(STATE), b = await G.p.ev(STATE);
  res.final = { host: a, guest: b };
  ok('both_ultimates_used', used.Host >= 1 && used.Guest >= 1, used);
  ok('necro_flames_seen_on_both', flameMax.Host >= 3 && flameMax.Guest >= 3, flameMax);
  ok('knight_wall_same_on_both', !!wallSeen && wallSeen.guest.length > 0 && JSON.stringify(wallSeen.guest) === JSON.stringify(wallSeen.host), wallSeen);
  const bad = res.samples.filter(x => !x.same);
  ok('settled_states_agree', res.samples.length >= 4 && bad.length === 0, { samples: res.samples.length, differing: bad.length, first: bad[0] && { round: bad[0].round, host: bad[0].host, guest: bad[0].guest } });
  ok('final_health_agrees', a.hp === b.hp, { host: a.hp, guest: b.hp });
  const differs = players.flatMap(q => q.p.differs);
  ok('no_differs_lines', differs.length === 0, differs.slice(0, 6));
  for (const q of players) { const e = await q.p.allErrors(); if (e.length) res.problems.push(q.name + ' page error ' + String(e[0]).slice(0, 200)); }
} catch (e) { res.problems.push('harness: ' + e.message.slice(0, 400)); }
for (const x of res.samples) delete x.sig;
fs.writeFileSync(path.join(OUT, 'summary.json'), JSON.stringify(res, null, 1));
console.log(JSON.stringify(res.checks)); console.log(res.problems.length ? 'ULT FAIL ' + res.problems.join(' | ') : 'ULT PASS');
process.exit(res.problems.length ? 1 : 0);
