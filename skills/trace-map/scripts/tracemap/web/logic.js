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
