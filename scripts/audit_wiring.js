#!/usr/bin/env node
'use strict';
// Wiring audit (owner 2026-12-05: "find what is hidden, check every wire"). Static reading of index.html and css/*.css, plus the loaded page
// (scripts/page_harness.js) to see whether every handler a control calls exists. For every control with an inline handler, and every element
// the script wires by id (getElementById("x").onclick / addEventListener("click")):
//   handler   the functions the inline code calls, and whether each one is a function in the loaded page
//   hidden    how the element starts: hidden attribute in the markup; CSS rules that hide it (display:none / visibility:hidden), by id or class
//   shown by  the script lines that set its hidden flag, or its ancestors' (so you can see the condition that shows it)
//   dead      hidden by an !important CSS rule and no script line changes that rule's class, or a handler that does not exist
// Output: a JSON report on stdout. Exit 1 when a handler is missing or a control can never be shown; 0 otherwise.
//   node scripts/audit_wiring.js > wiring.json
const fs = require('fs'), path = require('path');
const ROOT = path.join(__dirname, '..');
const HTML = fs.readFileSync(path.join(ROOT, 'index.html'), 'utf8');
const CSS = [HTML.slice(0, HTML.indexOf('<body'))].concat(fs.readdirSync(path.join(ROOT, 'css')).filter(f => f.endsWith('.css')).map(f => fs.readFileSync(path.join(ROOT, 'css', f), 'utf8'))).join('\n');
const SCRIPT = HTML.slice(HTML.indexOf('<script>\n    // ===='));
const BODY = HTML.slice(HTML.indexOf('<body'), HTML.indexOf('<script', HTML.indexOf('<body')));
const { loadPage } = require('./page_harness');
const P = loadPage({ team: 1, seed: 1 });

// markup walk: each element's ancestors, attributes
const VOID = new Set(['br', 'img', 'input', 'meta', 'link', 'hr', 'source', 'wbr', 'area', 'col', 'embed', 'param', 'track']);
const re = /<(\/?)([a-zA-Z][a-zA-Z0-9-]*)\b([^>]*?)(\/?)>/g, stack = [], nodes = [];
let m; while ((m = re.exec(BODY))) {
  const close = m[1] === '/', tag = m[2].toLowerCase(), attrs = m[3];
  if (close) { for (let k = stack.length - 1; k >= 0; k--) if (stack[k].tag === tag) { stack.length = k; break; } continue; }
  const id = (/\bid="([^"]+)"/.exec(attrs) || [])[1] || '', cls = ((/\bclass="([^"]+)"/.exec(attrs) || [])[1] || '').split(/\s+/).filter(Boolean);
  const handler = (/\bon(click|input|change)="([^"]*)"/.exec(attrs) || [])[2];
  const node = { tag, id, cls, hiddenAttr: /(^|\s)hidden(\s|=|$)/.test(attrs), handler, ancestors: stack.map(x => ({ id: x.id, cls: x.cls, hiddenAttr: x.hiddenAttr })) };
  nodes.push(node);
  if (!VOID.has(tag) && m[4] !== '/') stack.push(node);
}
// CSS rules that hide something: selector text and whether !important
const hideRules = [];
CSS.replace(/([^{}]+)\{([^{}]*)\}/g, (all, sel, body) => { if (/display\s*:\s*none|visibility\s*:\s*hidden/.test(body)) hideRules.push({ sel: sel.trim().replace(/\s+/g, ' ').slice(0, 160), important: /!important/.test(body) }); return all; });
const rulesFor = n => hideRules.filter(r => r.sel.split(',').some(one => { const last = one.trim().split(/[\s>+~]+/).pop() || ''; return (n.id && last.includes('#' + n.id)) || n.cls.some(c => new RegExp('\\.' + c.replace(/[-]/g, '\\-') + '(?![\\w-])').test(last)); }));
// script lines that set an element's hidden flag (by id), and those that add or remove a class
const lines = SCRIPT.split('\n');
const shownBy = id => { const out = []; const vars = []; SCRIPT.replace(new RegExp('(?:const|let)\\s+(?:[\\w$]+\\s*=\\s*[^,;]+,\\s*)*([\\w$]+)\\s*=\\s*document\\.getElementById\\("' + id + '"\\)', 'g'), (a, v) => { vars.push(v); return a; }); lines.forEach((l, i) => { if (vars.some(v => new RegExp('\\b' + v + '\\.hidden\\s*=').test(l))) out.push((i + 1) + ': ' + l.trim().slice(0, 150)); }); const pat = new RegExp('(getElementById\\("' + id + '"\\)|\\b' + id.replace(/-(\w)/g, (_, c) => c.toUpperCase()) + '\\b)[^;]*\\.hidden\\s*='); lines.forEach((l, i) => { if (pat.test(l) || (l.includes('"' + id + '"') && /\.hidden\s*=/.test(l))) out.push((i + 1) + ': ' + l.trim().slice(0, 150)); }); return out.slice(0, 4); };
const classTouched = c => lines.some(l => new RegExp('classList\\.(add|remove|toggle)\\([^)]*["\']' + c + '["\']').test(l) || new RegExp('className\\s*=.*' + c).test(l));
const fnExists = name => { try { return P.eval('typeof ' + name) === 'function'; } catch (_) { return false; } };

const report = { controls: [], scriptWired: [], missingHandlers: [], neverShown: [], hiddenAtStart: [] };
for (const n of nodes.filter(x => x.handler !== undefined)) {
  const calls = Array.from(new Set((n.handler.match(/\b([A-Za-z_$][\w$]*)\s*\(/g) || []).map(s => s.replace(/\s*\($/, '')))).filter(f => !['if', 'return', 'function'].includes(f));
  const missing = calls.filter(f => !fnExists(f));
  const own = rulesFor(n), anc = n.ancestors.map(a => ({ a, r: rulesFor({ id: a.id, cls: a.cls }) })).filter(x => x.r.length);
  const hiddenBy = [].concat(n.hiddenAttr ? ['hidden attribute on #' + n.id] : [], n.ancestors.filter(a => a.hiddenAttr).map(a => 'hidden attribute on ancestor #' + a.id), own.map(r => 'css ' + r.sel + (r.important ? ' !important' : '')), anc.map(x => 'css on ancestor ' + (x.a.id ? '#' + x.a.id : '.' + x.a.cls.join('.')) + ': ' + x.r.map(r => r.sel + (r.important ? ' !important' : '')).join(' | ')));
  const conditional = r => /hover|focus|\[hidden\]|:not|::/.test(r.sel) || (r.sel.match(/\.[\w-]+/g) || []).some(t => classTouched(t.slice(1)) && !n.cls.includes(t.slice(1)) && !n.ancestors.some(a => a.cls.includes(t.slice(1)) && !classTouched(t.slice(1))));   // a rule that depends on a class the script adds or removes can switch off
  const dead = own.concat(...anc.map(x => x.r)).filter(r => r.important && !conditional(r));
  const row = { control: n.id || n.handler.slice(0, 40), tag: n.tag, handler: n.handler.slice(0, 80), calls, missing, hiddenBy, shownBy: [n.id].concat(n.ancestors.filter(a => a.id && a.hiddenAttr).map(a => a.id)).filter(Boolean).flatMap(id => shownBy(id).map(s => '#' + id + ' ' + s)) };
  if (dead.length) row.alwaysHiddenBy = dead.map(r => r.sel + ' !important');
  report.controls.push(row);
  if (missing.length) report.missingHandlers.push({ control: row.control, missing });
  if (row.alwaysHiddenBy) report.neverShown.push({ control: row.control, handler: row.handler, rule: row.alwaysHiddenBy });
  else if (hiddenBy.length) report.hiddenAtStart.push({ control: row.control, hiddenBy, shownBy: row.shownBy.slice(0, 2) });
}
// elements wired from the script by id
const wired = new Map();
SCRIPT.replace(/getElementById\("([^"]+)"\)\s*(?:\?\.)?\s*(?:\.onclick\s*=|\.addEventListener\(\s*"click")/g, (all, id) => { wired.set(id, (wired.get(id) || 0) + 1); return all; });
SCRIPT.replace(/const (\w+) = document\.getElementById\("([^"]+)"\)[^\n]*\n?[^\n]*?\b\1\.onclick\s*=/g, (all, v, id) => { wired.set(id, (wired.get(id) || 0) + 1); return all; });
for (const [id, k] of wired) { const n = nodes.find(x => x.id === id); report.scriptWired.push({ id, wiredTimes: k, inMarkup: !!n, hiddenAtStart: n ? n.hiddenAttr || n.ancestors.some(a => a.hiddenAttr) : null, shownBy: n ? shownBy(id).slice(0, 2) : [] }); }
report.summary = { inlineControls: report.controls.length, scriptWired: report.scriptWired.length, missingHandlers: report.missingHandlers.length, neverShown: report.neverShown.length, hiddenAtStart: report.hiddenAtStart.length, scriptWiredNotInMarkup: report.scriptWired.filter(x => !x.inMarkup).length };
console.log(JSON.stringify(report, null, 1));
process.exit(report.missingHandlers.length || report.neverShown.length ? 1 : 0);
