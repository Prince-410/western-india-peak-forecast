import { test } from "node:test";
import assert from "node:assert/strict";
import handler, { checkRequest, keyMatches } from "./api/psp.js";

function call(query, key = "k", method = "GET") {
  const out = { headers: {} };
  const res = {
    setHeader: (n, v) => (out.headers[n.toLowerCase()] = v),
    status: (c) => ((out.status = c), res),
    json: (b) => ((out.body = b), res),
    send: (b) => ((out.body = b), res),
  };
  return handler({ method, query, headers: { "x-relay-key": key } }, res).then(() => out);
}
process.env.RELAY_KEY = "k";
const GOOD = "files/grdw/2026/10/16.10.26_NLDC_PSP_243.xls";

test("the key is required and an unset key never matches", async () => {
  assert.equal((await call({ action: "list", fy: "2026-27", month: "12" }, "wrong")).status, 401);
  assert.equal(keyMatches("", undefined), false);
  assert.equal(keyMatches(undefined, ""), false);
});
test("only daily report paths are accepted", () => {
  assert.equal(checkRequest({ action: "file", path: GOOD }), null);
  assert.equal(checkRequest({ action: "file", path: "files/grdw/uploads/daily-reports/psp-reports/2023-2024/31.01.24_NLDC_PSP.xls" }), null);
  for (const path of ["https://example.com/x_NLDC_PSP.xls", "files/grdw/../../x/NLDC_PSP.xls", "files/grdw/a_NLDC_PSP.pdf", "files/other/a_NLDC_PSP.xls", "", undefined, "files/grdw/a_NLDC_PSP.xls?x=1", "//example.com/files/grdw/a_NLDC_PSP.xls"])
    assert.notEqual(checkRequest({ action: "file", path }), null, String(path));
});
test("bad months, years, actions and methods are refused", async () => {
  assert.notEqual(checkRequest({ action: "list", fy: "2026", month: "12" }), null);
  assert.notEqual(checkRequest({ action: "list", fy: "2026-27", month: "13" }), null);
  assert.notEqual(checkRequest({ action: "delete" }), null);
  assert.equal((await call({ action: "list", fy: "2026-27", month: "12" }, "k", "POST")).status, 405);
});
test("live: lists a month and fetches a real report", { skip: !process.env.LIVE }, async () => {
  const list = await call({ action: "list", fy: "2026-27", month: "12" });
  assert.equal(list.status, 200);
  assert.ok(JSON.parse(list.body).retData.length > 10);
  const file = await call({ action: "file", path: GOOD });
  assert.equal(file.status, 200);
  assert.equal(file.body.length, 295936);
});
