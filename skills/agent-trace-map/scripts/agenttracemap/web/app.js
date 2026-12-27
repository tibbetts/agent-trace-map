import { ago, freshness, gather, glow, pace, stateOf, unit, unpack } from './logic.js';

let C = {}, GROUPS = {}, LIGHT = new Set();   // from the data: color, name, and which colors need dark text
const KIND = { data: ['Databases', 'and servers'], git: ['Git and', 'GitHub'], read: ['Read and', 'search files'], tests: ['Tests, builds', 'and checks'],
  apps: ['Mail, chat', 'and docs'], scripts: ['Run', 'scripts'], web: ['Web and', 'browser'], edit: ['Write and', 'edit files'],
  agents: ['Message or', 'start agents'], other: ['Skills, plans', 'and other'] };
const PERIOD = { '15m': 900, '1h': 3600, '24h': 86400 };
const BASE = 1400, TOP = 272, HT = 1476, BAR = { x: 560, y: 286, w: 280, h: 34 }, TY = 1620, TH = 34;
let W = BASE;   // the picture gets wider on a laptop, so that all of it fits the window's height
const $ = id => document.getElementById(id), svg = $('map');
const el = (tag, attrs = {}, parent, text) => { const e = document.createElementNS('http://www.w3.org/2000/svg', tag); for (const k in attrs) e.setAttribute(k, attrs[k]); if (text != null) e.textContent = text; parent?.append(e); return e; };
const h = (tag, props = {}, ...kids) => { const e = Object.assign(document.createElement(tag), props); e.append(...kids); return e; };
const f = x => x.toFixed(1), sum = o => Object.values(o).reduce((a, b) => a + b, 0), num = n => n.toLocaleString('en-US');
// A page made for others gives all its times in UTC, because local ones would show where its maker is.
const zone = () => map.utc ? { timeZone: 'UTC' } : {};
const clock = t => new Date(t * 1000).toLocaleTimeString([], { hour: 'numeric', minute: '2-digit', ...zone() });
const day = (t, o = {}) => new Date(t * 1000).toLocaleDateString([], { month: 'short', day: 'numeric', ...o, ...zone() });
const year = t => day(t, { month: undefined, day: undefined, year: 'numeric' });
const since = () => day(map.start, { month: 'long', ...(year(map.start) === year(Date.now() / 1000) ? {} : { year: 'numeric' }) });
const machine = m => map.machines[m]?.name || 'an unknown machine', several = () => Object.keys(map.machines).length > 1;
const when = t => map.utc && map.collected - t > 7 * 86400 ? day(t) : (day(t, { year: 'numeric' }) === day(Date.now() / 1000, { year: 'numeric' }) ? clock(t) : `${day(t)}, ${clock(t)}`) + (map.utc ? ' UTC' : '');

let R = null;   // the time lapse being shown, or null when live: { ...unpack(), name, i, playing }
let map, status, by, reachable = true, win = '15m', group = null, sel = null, hover = null, bare = false, free = null, boxes = {}, view = { k: 1, x: 0, y: 0 };
const root = el('g', {}, svg), layers = Object.fromEntries(['ghost', 'mesh', 'rich', 'calls', 'frame', 'nodes', 'labels'].map(k => [k, el('g', k === 'nodes' || k === 'labels' || k === 'frame' ? {} : { fill: 'none', 'stroke-linecap': 'round' }, root)]));

const step = () => R.steps[R.i];
const calls = n => (R ? step().c.get(n.i) : n.c[win]) || {}, rich = n => (R ? step().rich.get(n.i) : n.rich[win]) || 0;
const shown = n => (!group || n.g === group) && (!R || R.born.get(n.i) <= R.i);
const edges = () => R ? step().edges : map.edges.filter(e => e[2][win]).map(([a, b, c]) => [a, b, c[win]]);
const isAll = () => !R && win === 'all';

/** On a laptop, fit from the bar at the top to the tool boxes in the window's height by spreading the circles sideways. */
function layout() {
  const top = $('stage').getBoundingClientRect().top + scrollY, wide = innerWidth > 900, w = $('stage').clientWidth;
  const room = Math.max(420, innerHeight - top - 8);
  W = wide ? Math.round(Math.min(2300, Math.max(BASE, HT * w / room))) : BASE;
  BAR.x = (W - BAR.w) / 2;
  svg.setAttribute('viewBox', `0 ${TOP} ${W} ${HT}`); svg.style.maxHeight = wide ? `${room}px` : '';
  // Without the tool boxes the circles have the whole height. Once placed they stay, until an agent is new or the shape changes.
  if (bare && (free?.W !== W || map.nodes.some(n => !free.at.has(n.i)))) free = { W, at: gather(map.nodes.map(n => ({ i: n.i, g: n.g, r: n.r, x: n.x0 * W / BASE, y: n.y0 })), map.edges.map(([a, b, c]) => [a, b, c.all || 0]), { x0: 14, x1: W - 14, y0: BAR.y + BAR.h + 60, y1: TOP + HT - 30 }) };
  for (const n of map.nodes) [n.x, n.y] = bare ? free.at.get(n.i) : [n.x0 * W / BASE, n.y0];
  place(view);
}
const focus = () => hover || sel;

function strand(x0, y0, x1, y1, a, b) { const d = y1 - y0; return `M${f(x0)},${f(y0)}C${f(x0)},${f(y0 + d * a)} ${f(x1)},${f(y1 - d * b)} ${f(x1)},${f(y1)}`; }
const spread = (n, k) => Array.from({ length: k }, (_, j) => ({ n, t: k > 1 ? (j / (k - 1) - .5) * 2 : 0 }));

function draw() {
  const ns = map.nodes, total = {}, live = freshness(map, status, Date.now() / 1000, reachable).live;
  for (const k in KIND) total[k] = 0;
  for (const n of ns) if (shown(n)) for (const k in calls(n)) total[k] += calls(n)[k];
  const all = sum(total);
  words(all, live); layout();   // the texts first: a notice above the picture leaves less room for it
  const u = R ? unit(R.busy, 350) : unit(all, isAll() ? 1000 : 450), fo = focus(), fk = fo?.kind, fn = fo?.node;
  const share = R ? R.kinds : total, whole = sum(share);   // in a time lapse the boxes keep one width throughout
  // tool boxes: fixed order, width by share of calls
  const ks = Object.keys(KIND), gap = 22, minw = 84 * (W / BASE) ** 1.3, free = W - 96 - gap * (ks.length - 1) - minw * ks.length;
  let x = 48; boxes = {};
  for (const k of ks) { const w = minw + (whole ? free * (share[k] || 0) / whole : free / ks.length); boxes[k] = [x, w]; x += w + gap; }
  const old = R?.playing && !matchMedia('(prefers-reduced-motion: reduce)').matches ? [...layers.rich.children, ...layers.calls.children] : [];
  for (const k in layers) layers[k].replaceChildren();
  if (old.length) { const g = el('g', { class: 'fading' }, layers.ghost); g.append(...old); }

  // messages between agents
  const every = edges(), es = every.filter(([a, b]) => by.has(a) && by.has(b) && shown(by.get(a)) && shown(by.get(b))), most = R ? R.mostEdge : Math.max(1, ...every.map(e => e[2]));
  const talk = new Set(es.flatMap(([a, b]) => [a, b]));   // who has such a line
  for (const [a, b, n] of es) {
    const p = by.get(a), q = by.get(b);
    const dx = q.x - p.x, dy = q.y - p.y, on = fo?.mesh || fn && (fn === p || fn === q), s = Math.min(1, n / most);
    el('path', { d: `M${f(p.x)},${f(p.y)}Q${f((p.x + q.x) / 2 - dy * .12)},${f((p.y + q.y) / 2 + dx * .12)} ${f(q.x)},${f(q.y)}`, stroke: '#566173', 'stroke-width': f(1 + 14 * (isAll() ? s : s * .5)), opacity: fo && !on ? .05 : on ? .6 : isAll() ? .2 : .35 }, layers.mesh);
  }
  // messages to and from the person
  const rt = ns.reduce((s, n) => s + (shown(n) ? rich(n) : 0), 0), ru = unit(rt, 420);
  const rs = ns.flatMap(n => shown(n) && rich(n) ? spread(n, Math.min(26, Math.ceil(rich(n) / ru))) : []);
  rs.sort((a, b) => (a.n.x + a.t * a.n.r) - (b.n.x + b.t * b.n.r));
  const rd = new Map();
  rs.forEach((s, i) => { const y0 = BAR.y + BAR.h, x0 = BAR.x + BAR.w * (i + .5) / rs.length; rd.set(s.n, (rd.get(s.n) || '') + strand(x0, y0, s.n.x + s.t * s.n.r * .8, s.n.y - s.n.r * .3, .45, .7)); });
  for (const [n, d] of rd) el('path', { d, stroke: '#3b8069', 'stroke-width': isAll() ? 1.1 : 1.6, opacity: fo && fn !== n ? .05 : fn === n ? .8 : isAll() ? .3 : .5 }, layers.rich);
  // calls
  const cs = [];
  if (!bare) for (const n of ns) {
    if (!shown(n)) continue;
    let top = Object.entries(calls(n)).sort((a, b) => b[1] - a[1]);
    if (fn !== n) top = fk ? top.filter(e => e[0] === fk) : top.slice(0, 3);
    for (const [k, c] of top) for (const s of spread(n, Math.max(1, Math.round(c / u)))) cs.push({ ...s, k });
  }
  const cd = new Map();
  for (const k of ks) {
    const a = cs.filter(s => s.k === k).sort((p, q) => (p.n.x + p.t * p.n.r) - (q.n.x + q.t * q.n.r)), [bx, w] = boxes[k];
    a.forEach((s, i) => { const id = s.n.i + k, o = cd.get(id) || { n: s.n, k, d: '' }; o.d += strand(s.n.x + s.t * s.n.r * .8, s.n.y + s.n.r * .3, bx + 3 + (w - 6) * (i + .5) / a.length, TY, .62, .42); cd.set(id, o); });
  }
  for (const { n, k, d } of cd.values()) { const on = fn === n || fk === k; el('path', { d, stroke: C[n.g], 'stroke-width': isAll() ? 1.05 : 1.4, opacity: fo && !on ? .05 : on ? .75 : isAll() ? .36 : .5 }, layers.calls); }
  // the person and the boxes
  el('rect', { x: BAR.x, y: BAR.y, width: BAR.w, height: BAR.h, fill: '#3b8069' }, layers.frame);
  if (!bare) for (const k of ks) el('rect', { x: f(boxes[k][0]), y: TY, width: f(boxes[k][1]), height: TH, fill: fk === k ? '#111' : total[k] ? '#4a5262' : '#b4b9c2' }, layers.frame);
  // circles
  for (const n of [...ns].sort((a, b) => b.r - a.r)) {
    const lit = R && glow(R, n.i, R.i); if (R && lit === null) continue;
    const s = R ? (lit === 1 ? 'working' : 'past') : stateOf(n, live), used = sum(calls(n)) > 0, faint = !shown(n) || (fk && !calls(n)[fk]) || (fo?.mesh && !talk.has(n.i));
    const g = el('g', { opacity: faint ? .12 : 1 }, layers.nodes);
    const full = s === 'working' || s === 'recent' || isAll();
    el('circle', { cx: n.x, cy: n.y, r: n.r, fill: '#fff' }, g);
    el('circle', { cx: n.x, cy: n.y, r: n.r, fill: C[n.g], stroke: '#fff', 'stroke-width': n.r > 8 ? 2 : 1, 'fill-opacity': R ? lit : full ? 1 : used ? .75 : .3 }, g);
    if (s === 'working' || s === 'recent') el('circle', { class: `ring ${s}`, cx: n.x, cy: n.y, r: n.r + 5 }, g);
    if (!R && live && s === 'unknown') el('text', { x: n.x, y: n.y + Math.max(12, n.r) * .4, 'font-size': Math.max(14, n.r * 1.1), 'font-weight': 700, 'text-anchor': 'middle' }, g, '?');
    if (s === 'working' && !R) el('circle', { class: 'pulse', cx: n.x, cy: n.y, r: n.r + 5 }, g);
    if (fn === n) el('circle', { cx: n.x, cy: n.y, r: n.r + 10, fill: 'none', stroke: '#1b62c4', 'stroke-width': 3, 'vector-effect': 'non-scaling-stroke' }, g);
  }
  $('mesh').setAttribute('aria-pressed', !!sel?.mesh);
  labels(total, live, talk); if (R) replayBar(); if (sel) detail(es.length);
}

/** Labels keep a readable size on any screen; the ones that do not fit are left out, busiest agents first. */
function labels(total, live, talk) {
  const L = layers.labels; L.replaceChildren();
  const px = 1 / (Math.min((svg.clientWidth || 1000) / W, (svg.clientHeight || 1000) / HT) * view.k), state = n => R ? 'past' : stateOf(n, live), fs = Math.max(15.5, 12 * px) / Math.max(1, view.k * .8), taken = [];
  const halo = { stroke: '#fff', 'stroke-width': fs * .28, 'stroke-linejoin': 'round', 'paint-order': 'stroke' };
  const big = Math.min(Math.max(22, 13 * px), 46);
  const right = map.person; el('text', { x: BAR.x + BAR.w + 14, y: BAR.y + 26, 'font-size': big, fill: '#3b8069' }, L, right);
  const pitch = W / 10 / (px * view.k), narrow = pitch < 84, bs = Math.max(15, Math.min(12 * px * view.k, W / 10 / 7.8));   // boxes keep their label size when zoomed
  if (!bare) for (const k in KIND) {
    const [x, w] = boxes[k], c = x + w / 2;
    if (!narrow) { KIND[k].forEach((t, i) => el('text', { x: c, y: TY + TH + bs * (1.25 + i * 1.12), 'font-size': f(bs), 'text-anchor': 'middle' }, L, t)); el('text', { x: c, y: TY + TH + bs * 3.55, 'font-size': f(bs), 'text-anchor': 'middle', fill: '#5c5c5c' }, L, num(total[k])); }
    else el('text', { x: c, y: TY + TH + (Object.keys(KIND).indexOf(k) % 2 ? 23 : 11.5) * px, 'font-size': 10.5 * px, 'text-anchor': 'middle' }, L, SHORT[k]);
  }
  const rank = n => (focus()?.node === n ? 1e6 : 0) + ({ working: 3000, recent: 1000 }[state(n)] || 0) + (R ? 1000 * glow(R, n.i, R.i) : 0) + n.r;
  for (const n of map.nodes.filter(n => shown(n) && (n.named || focus()?.node === n) && (!R || focus()?.node === n || glow(R, n.i, R.i) > .3)).sort((a, b) => rank(b) - rank(a))) {
    const t = n.t, faint = focus() && focus().node !== n && !(focus().kind && calls(n)[focus().kind]) && !(focus().mesh && talk.has(n.i)), st = state(n);
    if (n.lead && n.r < 13 && st !== 'working' && focus()?.node !== n && view.k < 2) continue;
    const parts = t.length * fs * .56 < n.r * 1.8 ? [t] : t.split(/(?<=-)/).reduce((a, w) => { const z = a.at(-1); z && (z + w).length <= 10 ? a[a.length - 1] = z + w : a.push(w); return a; }, []);
    const inner = Math.min(20, n.r * 1.72 / (Math.max(...parts.map(p => p.length)) * .6), n.r * 1.5 / (parts.length * 1.1));
    const pale = (R ? glow(R, n.i, R.i) < .6 : win !== 'all' && !['working', 'recent'].includes(st)) || LIGHT.has(n.g);
    if (inner >= Math.max(9.8, 9 * px)) { parts.forEach((p, i) => el('text', { x: n.x, y: f(n.y + (i - (parts.length - 1) / 2) * inner * 1.08 + inner * .35), 'font-size': f(inner), 'text-anchor': 'middle', 'font-weight': 500, fill: pale ? '#191919' : '#fff', opacity: faint ? .3 : 1 }, L, p)); continue; }
    const w = t.length * fs * .54, r = n.r + (st === 'working' || st === 'recent' ? 9 : 4);
    const spots = [[0, r + fs * .85, 'middle'], [r, fs * .35, 'start'], [-r, fs * .35, 'end'], [0, -r - 2, 'middle'], [r * .75, r * .75 + fs * .6, 'start'], [-r * .75, r * .75 + fs * .6, 'end'], [r * .75, -r * .75, 'start'], [-r * .75, -r * .75, 'end']];
    let best;
    for (const [dx, dy, a] of spots) {
      const x = n.x + dx, y = n.y + dy, x0 = a === 'middle' ? x - w / 2 : a === 'start' ? x : x - w, b = [x0 - 2, y - fs * .85, x0 + w + 2, y + fs * .3];
      if (b[0] < 4 || b[2] > W - 4 || taken.some(c => b[0] < c[2] && b[2] > c[0] && b[1] < c[3] && b[3] > c[1])) continue;
      let p = 0;
      for (const m of map.nodes) if (m !== n) { const qx = Math.max(b[0], Math.min(m.x, b[2])), qy = Math.max(b[1], Math.min(m.y, b[3])); if (Math.hypot(qx - m.x, qy - m.y) < m.r) p += m.r * 2 + 6; }
      if (!best || p < best.p - .5) best = { p, x, y, a, b };
    }
    if (!best || (best.p > 30 && st !== 'working' && focus()?.node !== n)) continue;
    taken.push(best.b);
    el('text', { x: f(best.x), y: f(best.y), 'font-size': f(fs), 'text-anchor': best.a, 'font-weight': st === 'working' ? 600 : 400, opacity: faint ? .3 : 1, ...halo }, L, t);
  }
}
const SHORT = { data: 'Data', git: 'Git', read: 'Read', tests: 'Tests', apps: 'Apps', scripts: 'Scripts', web: 'Web', edit: 'Edit', agents: 'Agents', other: 'Other' };

const span = s => { const d = day(s.start, { weekday: 'short', year: 'numeric' }), utc = map.utc ? ' UTC' : '';
  return R.size === 'day' ? d + utc : R.size === 'week' ? `Week from ${d}${utc}` : `${day(s.start, { weekday: 'short' })}, ${clock(s.start)} to ${clock(s.end)}${utc}`; };
const STEP = { quarter: 'in these 15 minutes', hour: 'in this hour', day: 'on this day', week: 'in this week' };
function words(all, live) {
  const now = Date.now() / 1000, F = freshness(map, status, now, reachable), t = map.collected;
  const ms = Object.values(map.machines);
  $('fresh').textContent = `${map.snapshot ? 'Snapshot made' : 'Collected'} ${when(t)}${map.snapshot ? '' : ` (${ago(F.age)})`}. ` + (ms.length > 1 ? `Records run to ${ms.map(v => `${v.newest ? when(v.newest) : 'an unknown time'} from ${v.name}`).join(' and ')}.` : ms[0]?.newest ? `Newest record ${when(ms[0].newest)}.` : 'No records yet.');
  $('problems').hidden = !F.problems.length; $('problems').replaceChildren(...F.problems.map(p => h('p', { textContent: p })));
  const who = map.nodes.filter(n => shown(n) && sum(calls(n))).length, noun = group ? `${GROUPS[group]} ` : '';
  if (R) {
    $('caption').textContent = `${num(all)} tool call${all === 1 ? '' : 's'} by ${who} ${noun}agent${who === 1 ? '' : 's'} ${STEP[R.size]}.`;
    const a = map.nodes.filter(n => shown(n) && step().worked.has(n.i)).sort((p, q) => sum(calls(q)) - sum(calls(p)));
    $('now').replaceChildren(h('h2', { textContent: map.snapshot ? 'This is a replay' : 'This is a replay, not live' }), h('p', { textContent: 'Working or idle status was not saved in the past, so an agent lights up when it has a recorded message or call in the step shown.' }),
      ...(R.playing ? [] : [h('h2', { textContent: `Active in this step (${a.length})` }), ...a.map(n => row(n, `${num(sum(calls(n)))} calls`))]));
    return;
  }
  $('caption').textContent = (isAll() ? `${since()} to ${when(t)}: ` : `${when(t - PERIOD[win])} to ${when(t)}: `) + (all ? `${num(all)} tool call${all === 1 ? '' : 's'} by ${who} ${noun}agent${who === 1 ? '' : 's'}.` : `no ${noun}tool calls recorded.`);
  const list = (title, s) => { const a = map.nodes.filter(n => shown(n) && stateOf(n, live) === s).sort((p, q) => q.last - p.last); return a.length || s === 'working' ? [h('h2', { textContent: `${title} (${a.length})` }), ...a.map(n => row(n))] : []; };
  if (map.snapshot) {
    const a = map.nodes.filter(n => shown(n) && sum(calls(n))).sort((p, q) => sum(calls(q)) - sum(calls(p)));
    $('now').replaceChildren(h('h2', { textContent: 'Most tool calls in this view' }), ...a.slice(0, 15).map(n => row(n, num(sum(calls(n))))), ...(a.length > 15 ? [h('p', { className: 'muted', textContent: `and ${a.length - 15} more` })] : []));
    return;
  }
  $('now').replaceChildren(...(live ? [...list('Working now', 'working'), ...list('Finished or waiting', 'recent')] : [h('h2', { textContent: 'Who is working now is not known' }), h('p', { textContent: 'The data is too old to say.' })]));
}
const title = n => n.lead && n.named ? `${title(by.get(n.lead))} / ${n.t}` : n.t;
function row(n, note) {
  const b = h('button', { className: 'agent', onclick: () => pick({ node: n }) }, h('i'), h('span', { textContent: title(n) }), h('small', { textContent: typeof note === 'string' ? note : n.sw === 'Working' ? (several() ? machine(n.m).replace(/^the /, '') : 'now') : n.sw === 'Waiting for an answer' ? 'waiting' : ago(map.collected - n.last) }));
  b.firstChild.style.background = C[n.g]; return b;
}

function detail(pairs) {
  const d = $('detail'), live = freshness(map, status, Date.now() / 1000, reachable).live;
  d.hidden = !sel; if (!sel) return;
  const close = h('button', { className: 'close', textContent: '×', onclick: () => pick(null) }); close.setAttribute('aria-label', 'Close');
  const label = R ? 'step shown' : { '15m': 'last 15 minutes', '1h': 'last hour', '24h': 'last 24 hours', all: `since ${since()}` }[win];
  const table = rows => { const top = Math.max(...rows.map(r => r[1])); return h('table', {}, ...rows.map(([t, c]) => { const b = h('b'); b.style.width = `${100 * c / top}%`; return h('tr', {}, h('td', {}, t), h('td', {}, b), h('td', { textContent: num(c) })); })); };
  if (sel.mesh) {
    d.replaceChildren(h('header', {}, h('h2', { textContent: 'Messages between agents' }), close),
      h('p', { textContent: `${pairs ? `Lines between ${num(pairs)} pair${pairs === 1 ? '' : 's'} of agents` : 'No lines between any pairs of agents'}, ${label}. A thicker line means more messages.` }));
  } else if (sel.node) {
    const n = sel.node, rows = Object.entries(calls(n)).sort((a, b) => b[1] - a[1]).map(([k, c]) => [KIND[k].join(' '), c]);
    d.replaceChildren(h('header', {}, h('h2', { textContent: title(n) }), close),
      h('p', { textContent: `${R ? (step().worked.has(n.i) ? 'Active in this step' : 'Nothing recorded in this step') : map.snapshot ? `${n.sub ? 'Subagent type' : 'Agent'}` : live ? n.sw : `At ${when(map.collected)}: ${n.sw.toLowerCase()}`}. ${GROUPS[n.g]}${several() ? `, on ${machine(n.m)}` : ''}.` }),
      h('p', { className: 'muted', textContent: `${n.last ? `Last activity ${when(n.last)}` : 'Nothing recorded yet'}. ${num(n.subs)} subagent${n.subs === 1 ? '' : 's'} since ${since()}.` }),
      rows.length ? table(rows) : h('p', { textContent: `No tool calls recorded in the ${label}.` }), ...(rows.length ? [h('p', { className: 'muted', textContent: `Tool calls, ${label}` })] : []));
  } else {
    const k = sel.kind, users = map.nodes.filter(n => shown(n) && calls(n)[k]).sort((a, b) => calls(b)[k] - calls(a)[k]), rest = users.slice(12);
    const link = n => h('button', { className: 'agent', textContent: title(n), onclick: () => pick({ node: n }) });
    d.replaceChildren(h('header', {}, h('h2', { textContent: KIND[k].join(' ') }), close), h('p', { className: 'muted', textContent: `${num(users.reduce((s, n) => s + calls(n)[k], 0))} calls by ${users.length} agent${users.length === 1 ? '' : 's'}, ${label}` }),
      ...(users.length ? [table(users.slice(0, 12).map(n => [link(n), calls(n)[k]]))] : []), ...(rest.length ? [h('p', { className: 'muted', textContent: `and ${rest.length} more` })] : []));
  }
}
function pick(s) { sel = s; hover = null; if (!s) $('detail').hidden = true; draw(); }

// finding what is under the pointer: nearest circle, within a finger's width
function at(e) {
  const m = root.getScreenCTM(), p = new DOMPoint(e.clientX, e.clientY).matrixTransform(m.inverse()), slack = (e.pointerType === 'mouse' ? 5 : 20) / m.a;
  let best, bd = slack;
  for (const n of map.nodes) { if (!shown(n)) continue; const d = Math.hypot(n.x - p.x, n.y - p.y) - n.r; if (d < bd) { bd = d; best = n; } }
  if (best) return { node: best };
  if (!bare && p.y > TY - 8) for (const k in boxes) if (p.x > boxes[k][0] - 8 && p.x < boxes[k][0] + boxes[k][1] + 8) return { kind: k };
  return null;
}
const same = (a, b) => a?.node === b?.node && a?.kind === b?.kind;

function place(v) {
  const k = Math.min(8, Math.max(1, v.k)), keep = (p, size, o) => Math.min(o * (1 - k) + 0, Math.max((o + size) * (1 - k), p));
  view = { k, x: keep(v.x, W, 0), y: keep(v.y, HT, TOP) };
  root.setAttribute('transform', `translate(${view.x},${view.y}) scale(${k})`); svg.classList.toggle('zoomed', k > 1);
}
const zoomAt = (f_, x, y) => { const k = Math.min(8, Math.max(1, view.k * f_)), q = k / view.k; place({ k, x: x - (x - view.x) * q, y: y - (y - view.y) * q }); later(); };
let timer; const later = () => { clearTimeout(timer); timer = setTimeout(draw, 120); };
const inSvg = (x, y) => new DOMPoint(x, y).matrixTransform(svg.getScreenCTM().inverse());
$('in').onclick = () => zoomAt(1.6, W / 2, TOP + HT / 2); $('out').onclick = () => zoomAt(1 / 1.6, W / 2, TOP + HT / 2); $('fit').onclick = () => { place({ k: 1, x: 0, y: 0 }); draw(); };
svg.addEventListener('wheel', e => { if (!e.ctrlKey && !e.metaKey) return; e.preventDefault(); const p = inSvg(e.clientX, e.clientY); zoomAt(Math.exp(-e.deltaY * .01), p.x, p.y); }, { passive: false });
const fingers = new Map(); let moved = 0;
svg.addEventListener('pointerdown', e => { if (!fingers.size) moved = 0; fingers.set(e.pointerId, e); });
svg.addEventListener('pointermove', e => {
  if (!map) return;
  const was = fingers.get(e.pointerId);
  if (!was) { if (e.pointerType === 'mouse') { const a = at(e); svg.style.cursor = a ? 'pointer' : ''; if (!same(a, hover)) { hover = a; draw(); } } return; }
  const p = inSvg(e.clientX, e.clientY), q = inSvg(was.clientX, was.clientY);
  moved += Math.hypot(e.clientX - was.clientX, e.clientY - was.clientY);
  if (fingers.size === 2) { const o = [...fingers].find(([i]) => i !== e.pointerId)[1], c = inSvg(o.clientX, o.clientY); zoomAt(Math.hypot(p.x - c.x, p.y - c.y) / Math.max(1, Math.hypot(q.x - c.x, q.y - c.y)), c.x, c.y); moved = 99; }
  else if (view.k > 1 && moved > 4) { if (e.pointerType === 'mouse') svg.setPointerCapture(e.pointerId); place({ k: view.k, x: view.x + p.x - q.x, y: view.y + p.y - q.y }); }
  fingers.set(e.pointerId, e);
});
const up = e => { const tap = e.type === 'pointerup' && fingers.has(e.pointerId) && moved < 8; fingers.delete(e.pointerId); if (tap && map) { const a = at(e); pick(same(a, sel) ? null : a); } };
svg.addEventListener('pointerup', up); svg.addEventListener('pointercancel', up);
svg.addEventListener('pointerleave', e => { if (e.pointerType === 'mouse' && hover) { hover = null; draw(); } });
svg.addEventListener('touchmove', e => { if (e.touches.length > 1 || view.k > 1) e.preventDefault(); }, { passive: false });
$('bare').onclick = () => {
  bare = !bare; $('bare').setAttribute('aria-pressed', bare); $('with-calls').hidden = bare; $('without-calls').hidden = !bare;
  if (bare && sel?.kind) sel = null, $('detail').hidden = true;
  hover = null; place({ k: 1, x: 0, y: 0 }); if (map) draw();
};
$('mesh').onclick = () => map && pick(sel?.mesh ? null : { mesh: true });
addEventListener('keydown', e => { if (e.key === 'Escape' && sel) pick(null); });
addEventListener('resize', () => map && later());

function buttons() {
  for (const b of $('windows').children) b.setAttribute('aria-pressed', !R && b.dataset.w === win);
  for (const b of $('lapses').children) b.setAttribute('aria-pressed', R?.name === b.dataset.l);
  document.body.classList.toggle('replay', !!R); $('replay').hidden = !R;
}
$('windows').onclick = e => { const w = e.target.dataset.w; if (!w) return; win = w; goLive(); };

// time lapse
let ticker, asked = 0;
function goLive() { asked++; clearTimeout(ticker); R = null; buttons(); if (map) { draw(); } }
function show(i) { R.i = Math.max(0, Math.min(R.steps.length - 1, i)); if (sel?.node && !shown(sel.node)) sel = null, $('detail').hidden = true; draw(); }
function play(on) {
  clearTimeout(ticker); if (!R) return;
  R.playing = on;
  if (on && R.i >= R.steps.length - 1) R.i = 0;
  show(R.i);
  let due = performance.now();
  const tick = () => {
    if (!R?.playing) return;
    if (R.i >= R.steps.length - 1) return play(false);
    show(R.i + 1); due = Math.max(due + pace(R.steps.length), performance.now()); ticker = setTimeout(tick, due - performance.now());
  };
  if (on) { due += pace(R.steps.length); ticker = setTimeout(tick, pace(R.steps.length)); }
}
function replayBar() {
  const s = $('when'), b = $('play');
  $('slider').max = R.steps.length - 1; $('slider').value = R.i; s.textContent = span(step()); $('slider').setAttribute('aria-valuetext', s.textContent);
  b.textContent = R.playing ? 'Pause' : R.i >= R.steps.length - 1 ? 'Play again' : 'Play';
}
$('lapses').onclick = async e => {
  const name = e.target.dataset.l; if (!name || !map) return;
  const mine = ++asked; clearTimeout(ticker); e.target.setAttribute('aria-busy', 'true');
  try {
    const l = await getJSON(`lapse-${name}.json`);
    if (mine !== asked) return;
    R = { ...unpack(l), name, i: 0, playing: false }; hover = null; buttons();
    play(!matchMedia('(prefers-reduced-motion: reduce)').matches);
  } catch { if (mine === asked) $('caption').textContent = 'The time lapse could not be loaded. Try again in a minute.'; }
  finally { e.target.removeAttribute('aria-busy'); }
};
$('play').onclick = () => play(!R.playing); $('live').onclick = goLive;
$('slider').oninput = e => { clearTimeout(ticker); R.playing = false; show(+e.target.value); };
document.addEventListener('visibilitychange', () => { if (document.hidden && R?.playing) play(false); });
function groupButtons() {
  $('groups').replaceChildren(...[null, ...Object.keys(GROUPS)].filter(g => !g || map.nodes.some(n => n.g === g)).map(g => {
    const b = h('button', { onclick: () => { group = group === g ? null : g; if (sel?.node && !shown(sel.node)) sel = null, $('detail').hidden = true; groupButtons(); draw(); } }, ...(g ? [h('i')] : []), `${g ? GROUPS[g] : 'All'} (${map.nodes.filter(n => !g || n.g === g).length})`);
    if (g) b.firstChild.style.background = C[g]; b.setAttribute('aria-pressed', group === g); return b; }));
}

/** One saved file carries its data inside; a served page fetches it. */
const saved = $('saved') && JSON.parse($('saved').textContent);
const getJSON = u => saved ? Promise.resolve(saved[u]) : fetch(u, { cache: 'no-cache', signal: AbortSignal.timeout(20000) }).then(r => { if (!r.ok) throw Error(r.status); return r.json(); });
async function load() {
  try {
    const [m, s] = await Promise.all([getJSON('map.json'), getJSON('status.json')]);
    reachable = true; status = s;
    const first = !map;
    if (!map || m.collected !== map.collected) { map = m; for (const n of m.nodes) n.x0 = n.x, n.y0 = n.y; by = new Map(m.nodes.map(n => [n.i, n])); if (sel?.node) sel = by.has(sel.node.i) ? { node: by.get(sel.node.i) } : null; hover = null; 
      C = Object.fromEntries(m.groups.map(g => [g.k, g.color])); GROUPS = Object.fromEntries(m.groups.map(g => [g.k, g.name])); LIGHT = new Set(m.groups.filter(g => g.light).map(g => g.k));
      if (!(group in GROUPS)) group = null;
      document.title = $('title').textContent = m.title; $('from').textContent = `From ${day(m.start)}`;
      $('since').textContent = since(); $('to-person').textContent = `Messages to and from ${m.person.replace(/^(You$|The )/, w => w.toLowerCase())}`; $('notes').replaceChildren(...m.notes.map(t => h('p', { textContent: t })));
      document.body.classList.toggle('snapshot', !!m.snapshot); if (m.snapshot) $('live').textContent = 'Back to picture'; if (m.snapshot && first) { win = 'all'; buttons(); }
      groupButtons(); if (!sel) $('detail').hidden = true; }
  } catch (e) { reachable = false; if (saved) throw e; }
  if (map) { if (!R?.playing) draw(); } else $('fresh').textContent = 'No data could be loaded. Trying again every minute.';
}
load(); if (!saved) { setInterval(load, 60000); document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); }); }
