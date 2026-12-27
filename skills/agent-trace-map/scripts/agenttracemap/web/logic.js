// Decisions that must not be quietly wrong. No DOM here, so tests can run them.
export const LATE = 20 * 60;    // one collection missed: say so
export const DEAD = 35 * 60;    // too old to call anything live

export const ago = s => s < 90 ? 'just now' : s < 5400 ? `${Math.round(s / 60)} min ago` : s < 129600 ? `${Math.round(s / 3600)} hours ago` : `${Math.round(s / 86400)} days ago`;

// An agent is working there, yet nothing has been recorded for this long: the record feed is behind.
export const BEHIND = 20 * 60;

/** What the page may claim, given the data, the collector's last report, the clock, and whether the server answered.
 *  A snapshot (one saved file) claims nothing about now. */
export function freshness(map, status, now, reachable = true) {
  const age = Math.max(0, now - map.collected), problems = [...(map.problems || [])];
  if (map.snapshot) return { age, live: false, problems };
  const live = age < DEAD;
  if (!reachable) problems.unshift('This page cannot reach its server, so nothing here is updating.');
  if (status && !status.ok && status.at >= map.collected) problems.push(`The last collection failed ${ago(now - status.at)}.`);
  if (!live) problems.push(`This is old data, collected ${ago(age)}. It does not show who is working now.`);
  else if (age > LATE) problems.push('The latest collection is late.');
  if (live) for (const [m, v] of Object.entries(map.machines)) {
    if (v.live === false) problems.push(`${v.name[0].toUpperCase() + v.name.slice(1)} did not answer, so live status there is not known.`);
    else if (v.live && map.collected - v.newest > BEHIND && map.nodes?.some(n => n.m === m && n.s === 'working')) problems.push(`Records from ${v.name} are ${Math.round((map.collected - v.newest) / 60)} minutes behind, so its latest calls are missing here.`);
  }
  return { age, live, problems };
}

/** Status to draw for one agent. Old data never shows as working or recent. */
export const stateOf = (node, live) => live ? node.s : 'unknown';

/** How many calls one line stands for, so that every view has a readable number of lines. */
export const unit = (total, lines = 1000) => Math.max(1, total / lines);

// --- time lapse ---
export const RUN = 42;                                     // seconds for one play-through
export const pace = steps => Math.min(1000, RUN * 1000 / steps);   // milliseconds per step; short histories play faster
const FADE = [1, .7, .5, .35, .25];                        // how an agent dims over the steps after it last worked

/** Make a time lapse easy to draw: for each step, who did what. Agent keys are page ids. */
export function unpack(l) {
  const steps = l.t.map((start, i) => {
    const c = new Map(), rich = new Map(), worked = new Set(); let total = 0;
    for (const [a, m, r, ...flat] of l.f[i]) {
      const id = l.ids[a], o = {};
      for (let j = 0; j < flat.length; j += 2) { o[l.kinds[flat[j]]] = flat[j + 1]; total += flat[j + 1]; }
      c.set(id, o); if (r) rich.set(id, r); if (m || flat.length) worked.add(id);
    }
    return { start, end: l.t[i + 1] ?? l.collected, c, rich, worked, total, edges: l.e[i].map(([a, b, n]) => [l.ids[a], l.ids[b], n]) };
  });
  const totals = steps.map(s => s.total).filter(Boolean).sort((a, b) => a - b), kinds = {};
  for (const s of steps) for (const o of s.c.values()) for (const k in o) kinds[k] = (kinds[k] || 0) + o[k];
  return { steps, kinds, size: l.size, born: new Map(l.ids.map((id, i) => [id, l.born[i]])), collected: l.collected,
    busy: totals[Math.floor(totals.length * .9)] || 1, mostEdge: Math.max(1, ...steps.flatMap(s => s.edges.map(e => e[2]))) };
}

/** How brightly to draw an agent at step i: null before it first did something, 1 while working, then fading. */
export function glow(lapse, id, i) {
  if (!(lapse.born.get(id) <= i)) return null;
  for (let j = 0; j < FADE.length && i - j >= 0; j++) if (lapse.steps[i - j].worked.has(id)) return FADE[j];
  return .18;
}

// --- without the tool calls ---
/** Places for the circles when no tool boxes hold them: agents that message each other come together, groups stay near each other, nothing overlaps.
 *  nodes: {i, x, y, r, g}, edges: [a, b, messages], box: {x0, x1, y0, y1}. The same input always gives the same places. -> Map(i -> [x, y]) */
export function gather(nodes, edges, { x0, x1, y0, y1 }) {
  const w = x1 - x0, h = y1 - y0, cx = (x0 + x1) / 2, cy = (y0 + y1) / 2, near = Math.sqrt(w * h / Math.max(1, nodes.length)), P = [...nodes].sort((a, b) => a.i < b.i ? -1 : 1);
  const span = (k, lo, len) => { const v = P.map(p => p[k]), a = Math.min(...v), b = Math.max(...v); return x => lo + len * (b > a ? .1 + .8 * (x - a) / (b - a) : .5); };
  const fx = span('x', x0, w), fy = span('y', y0, h);
  P.forEach((p, j) => { P[j] = { i: p.i, g: p.g, r: p.r, x: fx(p.x) + j % 7 * .01, y: fy(p.y) + j % 5 * .01, n: 0 }; });
  const at = new Map(P.map(p => [p.i, p])), L = edges.map(([a, b, n]) => [at.get(a), at.get(b), Math.log1p(n)]).filter(([a, b]) => a && b && a !== b), most = Math.max(1, ...L.map(l => l[2]));
  for (const [a, b] of L) { a.n++; b.n++; }
  const keep = p => { p.x = Math.min(x1 - p.r, Math.max(x0 + p.r, p.x)); p.y = Math.min(y1 - p.r, Math.max(y0 + p.r, p.y)); };
  const push = (heat, gap) => {
    let hit = 0;
    for (let i = 0; i < P.length; i++) for (let j = i + 1; j < P.length; j++) {
      const a = P[i], b = P[j], dx = b.x - a.x || .01, dy = b.y - a.y || .01, d = Math.hypot(dx, dy), room = a.r + b.r + gap;
      if (d > room + near * 3) continue;
      let m = heat * near * near * .05 / Math.max(d - a.r - b.r, near * .2);
      if (d < room) { m += (room - d) / 2; hit++; }
      const s = a.r * a.r + b.r * b.r, u = 2 * b.r * b.r / s, v = 2 - u;   // the smaller one gives way
      a.x -= dx / d * m * u; a.y -= dy / d * m * u; b.x += dx / d * m * v; b.y += dy / d * m * v;
    }
    P.forEach(keep); return hit;
  };
  for (let t = 0; t < 220; t++) {
    const heat = 1 - t / 220, mid = {};
    for (const [a, b, n] of L) {
      const dx = b.x - a.x, dy = b.y - a.y, d = Math.hypot(dx, dy) || 1, m = heat * (d - a.r - b.r - 24) * (.3 + .7 * n / most) / Math.min(a.n, b.n) * .6 / d, u = b.n / (a.n + b.n);
      if (m > 0) { a.x += dx * m * u; a.y += dy * m * u; b.x -= dx * m * (1 - u); b.y -= dy * m * (1 - u); }
    }
    for (const p of P) { const c = mid[p.g] ||= [0, 0, 0]; c[0] += p.x; c[1] += p.y; c[2]++; }
    for (const p of P) { const c = mid[p.g]; p.x += heat * ((c[0] / c[2] - p.x) * .03 + (cx - p.x) * .012 * h / w); p.y += heat * ((c[1] / c[2] - p.y) * .03 + (cy - p.y) * .012); }
    push(heat, 8);
  }
  for (let t = 0; t < 300 && push(0, 8); t++);
  return new Map(P.map(p => [p.i, [p.x, p.y]]));
}
