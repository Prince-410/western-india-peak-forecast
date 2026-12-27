// A small relay that runs in Mumbai. Grid-India refuses connections from outside India,
// which includes GitHub's machines, so the daily job asks this function instead.
//
// It can do exactly two things, both read-only, and only with the secret key:
//   ?action=list&fy=2026-27&month=12   the reports filed under one month
//   ?action=file&path=files/grdw/...   one daily report (.xls)
import { createHash, timingSafeEqual } from "node:crypto";

const LIST_URL = "https://webapi.grid-india.in/api/v1/file";
const FILE_BASE = "https://webcdn.grid-india.in/";
const FILE_PATH = /^files\/grdw\/[A-Za-z0-9_\-./]+NLDC_PSP[A-Za-z0-9_\-.]*\.xls$/i;
const MAX_BYTES = 4_000_000;

const digest = (text) => createHash("sha256").update(String(text ?? "")).digest();

export function keyMatches(given, expected) {
  return Boolean(expected) && timingSafeEqual(digest(given), digest(expected));
}

export function checkRequest(query) {
  if (query.action === "list") {
    const okYear = /^20\d\d-\d\d$/.test(query.fy ?? "");
    const okMonth = /^(0[1-9]|1[0-2])$/.test(query.month ?? "");
    return okYear && okMonth ? null : "fy must look like 2026-27 and month like 04";
  }
  if (query.action === "file") {
    const path = query.path ?? "";
    return FILE_PATH.test(path) && !path.includes("..") ? null : "not a daily report path";
  }
  return "action must be list or file";
}

export default async function handler(req, res) {
  res.setHeader("Cache-Control", "no-store");
  if (req.method !== "GET") return res.status(405).json({ error: "GET only" });
  if (!keyMatches(req.headers["x-relay-key"], process.env.RELAY_KEY)) {
    return res.status(401).json({ error: "missing or wrong key" });
  }
  const problem = checkRequest(req.query);
  if (problem) return res.status(400).json({ error: problem });

  const headers = { "User-Agent": "Mozilla/5.0 (compatible; peakcast-relay)" };
  const signal = AbortSignal.timeout(25_000);
  try {
    const upstream =
      req.query.action === "list"
        ? await fetch(LIST_URL, {
            method: "POST",
            headers: { ...headers, "Content-Type": "application/json" },
            body: JSON.stringify({
              _source: "GRDW",
              _type: "DAILY_PSP_REPORT",
              _fileDate: req.query.fy,
              _month: req.query.month,
            }),
            signal,
            redirect: "error",
          })
        : await fetch(FILE_BASE + req.query.path, { headers, signal, redirect: "error" });
    if (!upstream.ok) return res.status(502).json({ error: `Grid-India answered ${upstream.status}` });
    const body = Buffer.from(await upstream.arrayBuffer());
    if (body.length > MAX_BYTES) return res.status(502).json({ error: "response too large" });
    res.setHeader(
      "Content-Type",
      req.query.action === "list" ? "application/json" : "application/vnd.ms-excel",
    );
    return res.status(200).send(body);
  } catch (err) {
    return res.status(502).json({ error: `could not reach Grid-India: ${err.cause?.code ?? err.name}` });
  }
}
