import test from 'node:test'; import assert from 'node:assert/strict';
import { freshness, glow, pace, stateOf, unit, unpack, RUN } from '../skills/agent-trace-map/scripts/agenttracemap/web/logic.js';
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
