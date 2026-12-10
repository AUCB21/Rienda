import assert from "node:assert/strict";
import { test } from "node:test";
import { localUrl, rootUrl } from "./api.ts";

const s = { roots: { out: "C:/Temp/Rienda" }, projects: [{ path: "D:/work/My App", writable: true, trusted: false }] };

test("localUrl drops the drive colon and quotes each segment", () => {
  assert.equal(localUrl("D:/work/My App/a#b.txt"), "/local/D/work/My%20App/a%23b.txt");
});

test("rootUrl maps chat folders and project files, nothing else", () => {
  assert.deepEqual(rootUrl("C:/Temp/Rienda/3/x y.html", s), ["3/x y.html", "/out/3/x%20y.html"]);
  assert.deepEqual(rootUrl("D:/work/My App/src/App.tsx", s), ["My App/src/App.tsx", "/local/D/work/My%20App/src/App.tsx"]);
  assert.equal(rootUrl("D:/work/other/f.txt", s), undefined);
  assert.equal(rootUrl("D:/work/My App", s), undefined);
});
