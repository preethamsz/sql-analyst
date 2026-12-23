// Draws an answer as bars, a line or a table. There is always a table, so no value is only in a picture.
import { format, make } from "./page.js";

const SVG = "http://www.w3.org/2000/svg";
const FIRST_ROWS = 12;

export function barChart({ columns, rows, label, value }) {
  const most = Math.max(...rows.map((row) => row[value])) || 1;
  const chart = make("div", { className: "bars", role: "group", ariaLabel: `${columns[value].title} by ${columns[label].title.toLowerCase()}` });
  for (const row of rows) {
    const bar = make("span", { className: "bar" });
    bar.style.width = `calc((100% - 100px) * ${row[value] / most})`;      // leaves room for the number at the end
    const track = make("span", { className: "track", tabIndex: 0 }, bar, make("span", { className: "value", textContent: format(row[value]) }));
    explain(track, () => [columns, row]);
    chart.append(make("span", { className: "label", textContent: format(row[label], columns[label].kind) }), track);
  }
  return chart;
}

export function lineChart({ columns, rows, label, value }) {
  const HEIGHT = 216, LEFT = 56, RIGHT = 24, TOP = 24, BOTTOM = 192;
  const values = rows.map((row) => row[value]);
  const step = niceStep(Math.max(...values));
  const top = Math.ceil(Math.max(...values) / step) * step || 1;
  const chart = make("figure", { className: "line-chart", tabIndex: 0, ariaLabel: `${columns[value].title} by ${columns[label].title.toLowerCase()}. The table below has every value.` });
  let shown = null;

  function draw() {
    const width = Math.max(280, chart.clientWidth);
    const x = (place) => LEFT + (place / (rows.length - 1)) * (width - LEFT - RIGHT);
    const y = (number) => BOTTOM - (number / top) * (BOTTOM - TOP);
    const svg = shape("svg", { viewBox: `0 0 ${width} ${HEIGHT}`, height: HEIGHT });
    for (let tick = 0; tick <= top; tick += step) {
      svg.append(shape("line", { class: "grid", x1: LEFT, x2: width - RIGHT, y1: y(tick), y2: y(tick) }),
        words(tick.toLocaleString(undefined, { notation: "compact" }), LEFT - 10, y(tick) + 5, "end"));
    }
    const every = Math.ceil(rows.length / ((width - LEFT - RIGHT) / 64));
    rows.forEach((row, place) => {
      if (place % every === 0) svg.append(words(when(row[label], place === 0 || String(row[label]).endsWith("-01")), x(place), HEIGHT - 4, "middle"));
    });
    const points = values.map((number, place) => `${x(place)},${y(number)}`).join(" L");
    svg.append(shape("path", { class: "area", d: `M${x(0)},${y(0)} L${points} L${x(rows.length - 1)},${y(0)}Z` }), shape("path", { class: "line", d: `M${points}` }));
    const highest = values.indexOf(Math.max(...values));
    if (shown !== null) svg.append(shape("line", { class: "cross", x1: x(shown), x2: x(shown), y1: TOP, y2: BOTTOM }));
    for (const place of new Set([highest, values.length - 1, shown ?? highest])) svg.append(shape("circle", { class: "dot", cx: x(place), cy: y(values[place]), r: 5 }));
    svg.append(words(format(values[highest]), x(highest), y(values[highest]) - 11, highest > rows.length * 0.85 ? "end" : highest < 1 ? "start" : "middle", "strong"));
    chart.replaceChildren(svg);
    return x;
  }

  const show = (place) => { shown = place; draw(); };
  chart.addEventListener("pointermove", (event) => {
    const box = chart.getBoundingClientRect();
    const place = Math.round(((event.clientX - box.left - LEFT) / (box.width - LEFT - RIGHT)) * (rows.length - 1));
    show(Math.max(0, Math.min(rows.length - 1, place)));
  });
  chart.addEventListener("keydown", (event) => {
    const move = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!move) return;
    event.preventDefault();
    show(Math.max(0, Math.min(rows.length - 1, (shown ?? -1) + move)));
    chart.dispatchEvent(new Event("explain"));
  });
  chart.addEventListener("pointerleave", () => show(null));
  chart.addEventListener("blur", () => show(null));
  explain(chart, () => [columns, rows[shown ?? 0]]);
  new ResizeObserver(draw).observe(chart);
  return chart;
}

export function table({ columns, rows, more }) {
  if (!rows.length) return make("p", { className: "reply", textContent: "No rows match this question." });
  const cell = (tag, column, text) => make(tag, { className: `${column.kind}${text.length > 60 ? " long" : ""}`, textContent: text });
  const body = make("tbody");
  const add = (some) => body.append(...some.map((row) => make("tr", {}, ...row.map((value, place) => cell("td", columns[place], format(value, columns[place].kind))))));
  add(rows.slice(0, FIRST_ROWS));
  const box = make("div", { className: "table" },
    make("table", {}, make("thead", {}, make("tr", {}, ...columns.map((column) => cell("th", column, column.title)))), body));
  if (rows.length > FIRST_ROWS) {
    const button = make("button", { type: "button", className: "quiet", textContent: more ? `Show the first ${format(rows.length)} rows` : `Show all ${format(rows.length)} rows` });
    button.addEventListener("click", () => { add(rows.slice(FIRST_ROWS)); button.remove(); });
    box.append(button);
  }
  return box;
}


// The small box that explains whatever is under the pointer, or has the keyboard's attention

let tip;

function explain(target, facts) {
  const show = (left, top) => {
    const [columns, row] = facts();
    tip?.remove();
    tip = make("div", { className: "tip" }, ...columns.map((column, place) =>
      make("div", {}, make("strong", { textContent: format(row[place], column.kind) }), " ", make("span", { textContent: column.title.toLowerCase() }))));
    document.body.append(tip);
    tip.style.left = `${Math.min(left + 14, innerWidth - tip.offsetWidth - 8)}px`;
    tip.style.top = `${Math.max(8, top - tip.offsetHeight - 14)}px`;
  };
  const beside = () => { const box = target.getBoundingClientRect(); show(box.left + 60, box.top + 24); };
  target.addEventListener("pointermove", (event) => show(event.clientX, event.clientY));
  target.addEventListener("focus", () => target.matches(":focus-visible") && beside());
  target.addEventListener("explain", beside);
  for (const leaving of ["pointerleave", "blur"]) target.addEventListener(leaving, () => tip?.remove());
}


// Small helpers for the line chart

function shape(tag, attributes) {
  const node = document.createElementNS(SVG, tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  return node;
}

function words(text, x, y, anchor, className = "") {
  const node = shape("text", { x, y, "text-anchor": anchor, class: className });
  node.textContent = text;
  return node;
}

function niceStep(most) {
  const rough = most / 3, size = 10 ** Math.floor(Math.log10(rough || 1));
  return [1, 2, 2.5, 5, 10].map((times) => times * size).find((step) => step >= rough);
}

function when(date, withYear) {
  const [year, month, day] = String(date).split("-").map(Number);
  if (!month) return String(date);
  return new Date(year, month - 1, day || 1).toLocaleDateString(undefined, { month: "short", ...(day && { day: "numeric" }), ...(withYear && { year: "numeric" }) });
}
