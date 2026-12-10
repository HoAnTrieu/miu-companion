const assert = require("node:assert/strict");
const {chartPoints, formatSeriesTick, lineSegments} = require("./web/dashboard.js");

const points = [
  {sampled_ms: 1733700000000, temperature_c: 25, humidity_pct: 60, count: 1},
  {sampled_ms: 1733700060000, temperature_c: 27, humidity_pct: 62, count: 1},
];
const shape = chartPoints(points, 400, 120, "temperature_c");
assert.equal(shape.length, 2);
assert.equal(shape[0].x, 0);
assert.equal(shape[1].x, 400);
assert(shape[0].y > shape[1].y, "higher temperature must appear higher");
assert.deepEqual(chartPoints([], 400, 120, "temperature_c"), []);
assert(formatSeriesTick(points[0].sampled_ms, "hour").length > 0);
const interrupted = [
  points[0],
  {sampled_ms: points[0].sampled_ms + 20 * 60000, temperature_c: 30, humidity_pct: 65},
];
assert.equal(lineSegments(interrupted, 400, 120, "temperature_c", 60000).length, 2,
             "offline gap must not be connected by a fabricated measurement");
