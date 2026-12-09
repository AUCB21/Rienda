import { mock, test } from "node:test";
import assert from "node:assert/strict";
import { createLaunch, view } from "./launch.ts";

mock.timers.enable({ apis: ["setTimeout", "Date"] });  // a pending start holds a real 200 s timer that would keep node alive
const up = { health: "ready", searxng: "down" }, down = { health: "stopped", searxng: "down" };
const make = (post: Parameters<typeof createLaunch>[0] = async () => ({})) => createLaunch(post);
const noop = () => {};

test("a failing start sets err with its key and clears pend", async () => {
  const l = make(async () => ({ error: "boom" }));
  await l.act(noop, "start:a.sh", "/api/start");
  assert.deepEqual(l.get(), { pend: null, err: { key: "start:a.sh", m: "boom" } });
});

test("a taskkill ERROR output is a failure, SUCCESS output is not", async () => {
  assert.equal(await make(async () => ({ output: "SUCCESS: killed" })).act(noop, "stop", "/api/stop"), "");
  assert.equal(await make(async () => ({ output: "ERROR: not found" })).act(noop, "stop", "/api/stop"), "ERROR: not found");
});

test("a start stays pending until the status says the model is not stopped", async () => {
  const l = make();
  await l.act(noop, "start:a.sh", "/api/start");
  assert.equal(l.get().pend?.key, "start:a.sh");
  l.settle(down); assert.ok(l.get().pend);
  l.settle(up); assert.equal(l.get().pend, null);
  l.settle(up);  // idempotent
  assert.equal(l.get().pend, null);
});

test("sx:up settles when searxng is up", async () => {
  const l = make();
  await l.act(noop, "sx:up", "/api/searxng/start");
  l.settle(up); assert.ok(l.get().pend);
  l.settle({ ...up, searxng: "up" }); assert.equal(l.get().pend, null);
});

test("the 200 s give-up clears pend without an err", async () => {
  const l = make();
  await l.act(noop, "start:a.sh", "/api/start");
  mock.timers.tick(199_000); assert.ok(l.get().pend);
  mock.timers.tick(1_000);
  assert.deepEqual(l.get(), { pend: null, err: { key: "", m: "" } });
});

test("two subscribers see the same state, and act refreshes and returns the error", async () => {
  const l = make(async () => ({ error: "nope" })), a: unknown[] = [], b: unknown[] = [];
  l.subscribe(() => a.push(l.get())); l.subscribe(() => b.push(l.get()));
  let refreshed = 0;
  const m = await l.act(() => refreshed++, "sx:up", "/api/searxng/start");
  assert.equal(m, "nope"); assert.equal(refreshed, 1);
  assert.deepEqual(a, b); assert.equal(a.length, 2);
  assert.equal(a.at(-1), l.get());
});

test("a SearXNG launch is invisible to the model controls, and a model one to SearXNG's", async () => {
  const l = make(async () => ({ error: "boom" }));
  await l.act(noop, "sx:up", "/api/searxng/start");  // fails: its err is the SearXNG one
  assert.deepEqual(view(l.get()), { pend: undefined, err: "", errKey: "sx:up", sxPend: undefined, sxErr: "boom" });
  const p = make(); await p.act(noop, "sx:up", "/api/searxng/start");  // pending
  assert.deepEqual([view(p.get()).pend, view(p.get()).sxPend], [undefined, "sx:up"]);
  await l.act(noop, "start:a.sh", "/api/start");
  assert.deepEqual(view(l.get()), { pend: undefined, err: "boom", errKey: "start:a.sh", sxPend: undefined, sxErr: "" });
});
