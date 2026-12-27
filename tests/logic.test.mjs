import test from 'node:test'; import assert from 'node:assert/strict';
import { freshness, gather, glow, pace, stateOf, unit, unpack, RUN } from '../skills/agent-trace-map/scripts/agenttracemap/web/logic.js';
const map = (o = {}) => ({ collected: 100000, machines: { desk: { name: 'the desk', live: true, newest: 100000 }, attic: { name: 'the attic', live: true, newest: 100000 } }, ...o });
const ok = { ok: true, at: 100001 }, w = { s: 'working' };
test('fresh data is live and says nothing', () => { const f = freshness(map(), ok, 100300); assert.ok(f.live); assert.equal(f.problems.length, 0); assert.equal(stateOf(w, f.live), 'working'); });
test('one missed run is late but live', () => { const f = freshness(map(), ok, 100000 + 25 * 60); assert.ok(f.live); assert.match(f.problems[0], /late/); });
test('old data never looks live', () => { const f = freshness(map(), ok, 100000 + 36 * 60); assert.ok(!f.live); assert.match(f.problems[0], /old data/); assert.equal(stateOf(w, f.live), 'unknown'); });
test('a failed collection is shown at once', () => assert.match(freshness(map(), { ok: false, at: 100900 }, 100960).problems[0], /failed/));
test('an unreachable server is shown', () => assert.match(freshness(map(), ok, 100060, false).problems[0], /cannot reach/));
test('a silent machine is named', () => assert.match(freshness(map({ machines: { attic: { name: 'the attic', live: false } } }), ok, 100060).problems[0], /The attic did not answer/));
test('unit', () => { assert.equal(unit(10), 1); assert.equal(unit(450000), 450); });
test('records that lag behind working agents are shown', () => {
  const m = map({ machines: { desk: { name: 'the desk', live: true, newest: 100000 - 1500 }, attic: { name: 'the attic', live: true, newest: 100000 - 90000 } }, nodes: [{ m: 'desk', s: 'working' }, { m: 'attic', s: 'quiet' }] });
  const f = freshness(m, ok, 100060); assert.equal(f.problems.length, 1); assert.match(f.problems[0], /the desk are 25 minutes behind/);
});

const lapse = unpack({ collected: 1000, t: [0, 100, 200, 300, 400, 500, 600, 700], ids: ['x', 'y'], kinds: ['read', 'git'], born: [0, 2],
  f: [[[0, 3, 1, 1, 5]], [], [[1, 1, 0]], [], [], [], [], []], e: [[], [], [[0, 1, 4]], [], [], [], [], []] });
test('time lapse unpacks calls, prompts and messages', () => {
  assert.deepEqual(lapse.steps[0].c.get('x'), { git: 5 }); assert.equal(lapse.steps[0].rich.get('x'), 1); assert.deepEqual(lapse.steps[2].edges, [['x', 'y', 4]]);
  assert.equal(lapse.steps[0].end, 100); assert.equal(lapse.steps[7].end, 1000); assert.deepEqual(lapse.kinds, { git: 5 });
});
test('agents appear, light up and fade', () => {
  assert.equal(glow(lapse, 'y', 1), null); assert.equal(glow(lapse, 'y', 2), 1); assert.equal(glow(lapse, 'x', 0), 1);
  assert.ok(glow(lapse, 'x', 1) < 1 && glow(lapse, 'x', 7) < glow(lapse, 'x', 1)); assert.equal(glow(lapse, 'nobody', 3), null);
});
test('a run takes 30 to 60 seconds', () => { assert.ok(RUN >= 30 && RUN <= 60); for (const n of [96, 168, 208]) assert.equal(Math.round(pace(n) * n / 1000), RUN); });
test('a snapshot claims nothing about now, and does not call itself old', () => { const f = freshness(map({ snapshot: 1 }), ok, 9e9); assert.ok(!f.live); assert.equal(f.problems.length, 0); });

test('without tool calls: circles keep apart, stay inside, and those that message come closer', () => {
  const nodes = Array.from({ length: 200 }, (_, i) => ({ i: `n${i}`, g: `g${i % 4}`, x: 100 + i * 37 % 1200, y: 500 + i * 53 % 900, r: 4 + (i * 29 % 100) ** 2 / 200 })), box = { x0: 10, x1: 2000, y0: 400, y1: 1700 };
  const edges = Array.from({ length: 60 }, (_, i) => [`n${i}`, `n${199 - i}`, 1 + i * 7]), at = gather(nodes, edges, box), gap = (a, b) => Math.hypot(at.get(a.i)[0] - at.get(b.i)[0], at.get(a.i)[1] - at.get(b.i)[1]) - a.r - b.r;
  for (const [j, a] of nodes.entries()) {
    const [x, y] = at.get(a.i); assert.ok(x - a.r >= box.x0 - 1e-6 && x + a.r <= box.x1 + 1e-6 && y - a.r >= box.y0 - 1e-6 && y + a.r <= box.y1 + 1e-6);
    for (const b of nodes.slice(j + 1)) assert.ok(gap(a, b) > 0, `${a.i} and ${b.i} overlap`);
  }
  const mean = l => l.reduce((s, x) => s + x, 0) / l.length, by = new Map(nodes.map(n => [n.i, n]));
  assert.ok(mean(edges.map(([a, b]) => gap(by.get(a), by.get(b)))) < mean(nodes.slice(1).map((n, j) => gap(n, nodes[j]))) / 2);
  assert.deepEqual([...gather([...nodes].reverse(), edges, box)].sort(), [...at].sort());
});
test('without tool calls: none, one or only alike agents', () => {
  const box = { x0: 0, x1: 100, y0: 0, y1: 100 }, n = i => ({ i, g: 'a', x: 5, y: 5, r: 10 });
  assert.equal(gather([], [], box).size, 0); assert.deepEqual(gather([n('a')], [['a', 'gone', 3]], box).get('a').map(Math.round), [50, 50]);
  for (const p of gather([n('a'), n('b')], [], box).values()) assert.ok(p.every(Number.isFinite));
});
