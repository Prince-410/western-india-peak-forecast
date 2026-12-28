"use strict";
// One small chart per state. All text goes in with textContent, never as HTML.
const DATA = JSON.parse(document.getElementById("data").textContent);
const NS = "http://www.w3.org/2000/svg";
const number = new Intl.NumberFormat("en-US");
const parse = (day) => new Date(day + "T00:00:00Z");
const show = (day, options) => new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", ...options }).format(parse(day));

function make(tag, attributes, parent, text) {
  const node = document.createElementNS(NS, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  if (text !== undefined) node.textContent = text;
  if (parent) parent.appendChild(node);
  return node;
}

function niceTicks(low, high, about) {
  const raw = (high - low) / about;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw);
  const ticks = [];
  for (let t = Math.ceil(low / step) * step; t <= high; t += step) ticks.push(t);
  return ticks;
}

// Runs of neighbouring days that have a value, so that gaps stay gaps.
function runs(points, name) {
  const out = [];
  points.forEach((p, i) => {
    if (p[name] === null) return;
    if (i > 0 && points[i - 1][name] !== null && out.length) out[out.length - 1].push(i);
    else out.push([i]);
  });
  return out;
}

function draw(figure) {
  const points = DATA[figure.dataset.state];
  const box = figure.querySelector(".plot");
  box.replaceChildren();
  const width = Math.max(280, box.clientWidth);
  const height = 236;
  const edge = { top: 10, right: 54, bottom: 26, left: 48 };
  const values = points.flatMap((p) => [p.official, p.forecast, p.low, p.high]).filter((v) => v !== null);
  const pad = (Math.max(...values) - Math.min(...values)) * 0.06 || 1;
  const bottom = Math.min(...values) - pad;
  const top = Math.max(...values) + pad;
  const step = (width - edge.left - edge.right) / (points.length - 1);
  const x = (i) => edge.left + i * step;
  const y = (v) => edge.top + ((top - v) / (top - bottom)) * (height - edge.top - edge.bottom);
  const last = points.findLastIndex((p) => p.forecast !== null);
  const summary = last >= 0
    ? `Forecast for ${show(points[last].day, { day: "numeric", month: "long" })}: ${number.format(points[last].forecast)} MW.`
    : "";
  const svg = make("svg", {
    viewBox: `0 0 ${width} ${height}`, height, tabindex: 0, role: "img",
    "aria-label": `${figure.dataset.state}: daily peak demand over ${points.length - 1} days. ${summary} The numbers are in the table below.`,
  }, box);

  for (const t of niceTicks(bottom, top, 4)) {
    make("line", { x1: edge.left, x2: width - edge.right, y1: y(t), y2: y(t), stroke: "var(--grid)" }, svg);
    make("text", { x: edge.left - 8, y: y(t) + 4, "text-anchor": "end" }, svg, number.format(t));
  }
  const floor = height - edge.bottom;
  make("line", { x1: edge.left, x2: width - edge.right, y1: floor, y2: floor, stroke: "var(--axis)" }, svg);
  points.forEach((p, i) => {
    const day = parse(p.day).getUTCDate();
    if (day === 1 || (day === 15 && width > 380)) {
      make("line", { x1: x(i), x2: x(i), y1: floor, y2: floor + 4, stroke: "var(--axis)" }, svg);
      make("text", { x: x(i), y: floor + 18, "text-anchor": "middle" }, svg, show(p.day, { day: "numeric", month: "short" }));
    }
  });

  for (const run of runs(points, "forecast")) {
    // Half a day either side, so that a single day is still visible as a band.
    const from = x(run[0]) - step / 2;
    const to = x(run[run.length - 1]) + step / 2;
    const upper = [[from, y(points[run[0]].high)], ...run.map((i) => [x(i), y(points[i].high)]), [to, y(points[run[run.length - 1]].high)]];
    const lower = [[from, y(points[run[0]].low)], ...run.map((i) => [x(i), y(points[i].low)]), [to, y(points[run[run.length - 1]].low)]];
    make("path", { d: "M" + [...upper, ...lower.reverse()].map((q) => q.join(",")).join("L") + "Z", fill: "var(--band)" }, svg);
  }
  const line = (name, color) => {
    for (const run of runs(points, name)) {
      if (run.length > 1) {
        make("path", {
          d: "M" + run.map((i) => `${x(i)},${y(points[i][name])}`).join("L"), fill: "none", stroke: color,
          "stroke-width": 2, "stroke-linejoin": "round", "stroke-linecap": "round",
        }, svg);
      }
    }
    const end = points.findLastIndex((p) => p[name] !== null);
    if (end >= 0) {
      make("circle", { cx: x(end), cy: y(points[end][name]), r: 4, fill: color, stroke: "var(--surface)", "stroke-width": 2 }, svg);
    }
  };
  line("official", "var(--official)");
  line("forecast", "var(--ours)");
  if (last >= 0) {
    make("text", { x: x(last) + 9, y: y(points[last].forecast) + 4, class: "end" }, svg, number.format(points[last].forecast));
  }
  hover(figure, svg, points, x, step, edge, floor, width);
}

function hover(figure, svg, points, x, step, edge, floor, width) {
  const cross = make("line", { y1: edge.top, y2: floor, stroke: "var(--axis)", visibility: "hidden" }, svg);
  let at = points.length - 1;
  let tip = null;
  const row = (color, value, label) => {
    const line = document.createElement("div");
    line.className = "row";
    const key = document.createElement("i");
    key.style.background = color;
    const strong = document.createElement("b");
    strong.textContent = value;
    const name = document.createElement("span");
    name.textContent = label;
    line.append(key, strong, name);
    return line;
  };
  const hide = () => {
    cross.setAttribute("visibility", "hidden");
    if (tip) tip.remove();
    tip = null;
  };
  const move = (i) => {
    at = Math.min(points.length - 1, Math.max(0, i));
    const p = points[at];
    cross.setAttribute("x1", x(at));
    cross.setAttribute("x2", x(at));
    cross.setAttribute("visibility", "visible");
    if (!tip) {
      tip = document.createElement("div");
      tip.className = "tip";
      figure.appendChild(tip);
    }
    const when = document.createElement("div");
    when.className = "when";
    when.textContent = show(p.day, { weekday: "short", day: "numeric", month: "short", year: "numeric" });
    const rows = [when];
    if (p.forecast !== null) {
      rows.push(row("var(--ours)", number.format(p.forecast), p.status === "rehearsal" ? "our forecast (rehearsal)" : "our forecast"));
      rows.push(row("var(--band)", `${number.format(p.low)} to ${number.format(p.high)}`, "likely"));
    }
    rows.push(row("var(--official)", p.official === null ? "not out yet" : number.format(p.official), "official"));
    if (p.forecast !== null && p.official !== null) {
      const miss = 100 * (p.forecast / p.official - 1);
      rows.push(row("transparent", `${miss > 0 ? "+" : ""}${miss.toFixed(1)}%`, "miss"));
    }
    tip.replaceChildren(...rows);
    const ratio = svg.clientWidth / width;
    const left = svg.parentElement.offsetLeft + x(at) * ratio;
    const flip = left + 12 + tip.offsetWidth > figure.clientWidth - 8;
    tip.style.left = `${Math.max(8, flip ? left - 12 - tip.offsetWidth : left + 12)}px`;
    tip.style.top = `${svg.parentElement.offsetTop + 8}px`;
  };
  svg.addEventListener("pointermove", (e) => {
    const frame = svg.getBoundingClientRect();
    move(Math.round((((e.clientX - frame.left) / frame.width) * width - edge.left) / step));
  });
  svg.addEventListener("pointerleave", hide);
  svg.addEventListener("focus", () => move(at));
  svg.addEventListener("blur", hide);
  svg.addEventListener("keydown", (e) => {
    const by = { ArrowLeft: -1, ArrowRight: 1 }[e.key];
    if (by) { move(at + by); e.preventDefault(); }
    if (e.key === "Escape") hide();
  });
}

const figures = [...document.querySelectorAll("figure[data-state]")];
figures.forEach(draw);
let widthBefore = window.innerWidth;
window.addEventListener("resize", () => {
  if (window.innerWidth !== widthBefore) { widthBefore = window.innerWidth; figures.forEach(draw); }
});
