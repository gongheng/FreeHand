// The pace at which streamed text is drawn (app.js), on a clock of its own: frames come sixty a second and a draw
// takes as long as the case says.
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const app = fs.readFileSync(process.argv[3], "utf8");
const FRAME = 1000 / 60;

function page(cost) {
  const clock = { now: 0, next: null };
  const context = vm.createContext({
    view: { paced: new Set(), replaying: false },
    calm: () => false, nearBottom: () => false, toBottom() {}, syncLatest() {},
    getSelection: () => ({ isCollapsed: true }),
    performance: { now: () => clock.now },
    requestAnimationFrame: (run) => { clock.next = run; return 1; },
  });
  vm.runInContext(app.slice(app.indexOf("const PACE ="), app.indexOf("function closeBlocks(")), context);
  const drawn = [], ended = [];
  const text = context.paced({ isConnected: true, closest: () => null, contains: () => false },
    (raw) => { drawn.push({ raw, at: clock.now }); clock.now += cost; }, () => ended.push(clock.now));
  // the next frame the browser gives, false once none was asked for
  const frame = () => {
    const run = clock.next;
    if (!run) return false;
    clock.next = null;
    clock.now = (Math.floor(clock.now / FRAME + 1e-9) + 1) * FRAME;
    run(clock.now);
    return true;
  };
  return { context, clock, text, drawn, ended, frame };
}

const cases = {
  quick_draws() {
    const p = page(0.5);
    p.context.feed(p.text, "word ".repeat(600));
    for (let i = 0; i < 60; i += 1) p.frame();
    assert.equal(p.drawn.length, 60, "a draw that costs little is made on every frame");
  },

  slow_draws() {
    const p = page(12);
    p.context.feed(p.text, "word ".repeat(600));
    for (let i = 0; i < 120; i += 1) p.frame();
    const share = p.drawn.length * 12 / p.clock.now;
    assert.ok(share <= 0.26, `drawing took ${Math.round(share * 100)}% of the time`);
    assert.ok(p.drawn.length >= 30, "and the text still moves many times a second");
    const lengths = p.drawn.map((d) => d.raw.length);
    assert.deepEqual(lengths, [...lengths].sort((a, b) => a - b), "each draw shows more than the last");
  },

  slow_draws_end() {
    const p = page(12);
    const raw = "word ".repeat(40);
    p.context.feed(p.text, raw);
    let frames = 0;
    while (p.frame()) frames += 1;
    assert.ok(frames < 400, "the frames stop once all of it is drawn");
    assert.equal(p.drawn.at(-1).raw, raw, "what has arrived is all drawn while the stream waits");
    p.context.closePaced(p.text);
    while (p.frame()) frames += 1;
    assert.equal(p.ended.length, 1, "and the block is finished off once");
  },
};

cases[process.argv[2]]();
console.log("ok");
