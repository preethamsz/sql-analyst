// Runs the page: sends a question, and prints each step of the agent's work as it arrives.
// Text from the AI or the database is only ever added with textContent, so it can't run as code.
import { barChart, lineChart, table } from "./charts.js";

const paper = document.querySelector("#paper");
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const TRIES = ["First try", "Second try", "Third try", "Fourth try"];
const CIRCLE = [[.56, .04], [.2, -.02], [-.01, .22], [.01, .55], [.03, .9], [.3, .98], [.58, .97], [.88, .96], [1.02, .74], [.99, .45], [.96, .14], [.7, -.01], [.38, .08]];
const KEYWORDS = /'[^']*'|\b(select|from|where|and|or|not|in|like|between|is|null|as|on|using|join|left|right|full|inner|cross|group|order|by|having|limit|with|case|when|then|else|end|distinct|union|all|over|partition|desc|asc|exists)\b/gi;

export function make(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

const wait = (milliseconds) => new Promise((done) => setTimeout(done, calm ? 0 : milliseconds));


// Asking a question

async function ask(question, { earlier = [], opening = false } = {}) {
  document.querySelectorAll(".follow").forEach((form) => form.remove());
  const sheet = make("article", { className: "sheet" }, make("h2", { textContent: question }));
  const status = make("p", { className: "status", role: "status", textContent: "Writing a query" });
  sheet.append(status);
  paper.prepend(sheet);
  if (!opening) sheet.scrollIntoView({ block: "nearest", behavior: calm ? "auto" : "smooth" });

  const slow = setTimeout(() => { status.textContent = "Still waiting. The free AI plan only allows a few requests a minute"; }, 8000);
  const work = { sheet, status, question, earlier, tries: 0, sql: "" };
  let finished = false;
  try {
    for await (const step of stepsFor({ question, earlier, only_saved: opening })) {
      clearTimeout(slow);
      if (opening && step.step === "stopped") return sheet.remove();
      await SHOW[step.step](work, step);
      finished = !["write", "check"].includes(step.step);
    }
  } catch (problem) {
    console.error(problem);
  }
  clearTimeout(slow);
  if (!finished) reply(work, "Something went wrong on the way to the server. Ask the question again.");
  status.remove();
}

async function* stepsFor(request) {
  const response = await fetch("/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(request),
  });
  if (!response.ok) throw new Error(`The server answered ${response.status}`);
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  for (let text = ""; ;) {
    const { value, done } = await reader.read();
    if (done) return;
    const lines = (text + value).split("\n");
    text = lines.pop();
    for (const line of lines) yield JSON.parse(line);
  }
}


// Showing each step

const SHOW = {
  async write(work, { sql, changes }) {
    work.sql = sql;
    work.query = make("pre", { className: "sql" });
    work.attempt = make("section", { className: "try" }, make("h3", { textContent: TRIES[work.tries++] }), work.query);
    printQuery(work.query, sql, changes, () => make("mark"));
    work.status.before(work.attempt);
    work.status.textContent = "Checking it against the data";
    await wait(work.query.children.length * 45 + 500);
  },

  async check(work, { problems }) {
    const note = make("div", { className: problems.length ? "note" : "note pass" });
    if (problems.length) {
      note.append(...problems.map(({ text }) => make("p", { textContent: text })));
      printQuery(work.query, work.sql, problems.flatMap(({ marks }) => marks), () => make("span", { className: "wrong" }), false);
      work.query.querySelectorAll(".wrong").forEach(circle);
      work.status.textContent = "Fixing it";
    } else {
      note.append(tick(), "Checked against the data");
      work.status.textContent = "Fetching the answer";
    }
    work.attempt.append(note);
    const mistake = work.query.querySelector(".wrong");
    if (mistake) {      // write the note level with it
      const row = Math.round((mistake.getBoundingClientRect().top - work.query.getBoundingClientRect().top) / 24);
      note.style.marginTop = `${24 * Math.max(0, row - Math.floor(note.offsetHeight / 48))}px`;
    }
    await wait(problems.length ? 1500 : 400);
  },

  async answer(work, step) {
    if (!step.sure) reply(work, "I’m not certain about this answer. The checker still had doubts about the last query.", "doubt");
    const add = (...nodes) => work.status.before(...nodes);
    if (step.show === "facts") {      // one row: a few big facts instead of a table
      add(make("dl", { className: step.columns.length > 2 ? "facts many" : "facts" }, ...step.columns.map(({ title, kind }, place) =>
        make("div", {}, make("dt", { textContent: title }), make("dd", { textContent: format(step.rows[0][place], kind) })))));
    } else {
      if (step.show !== "table") {
        const name = `${step.columns[step.value].title} by ${step.columns[step.label].title.toLowerCase()}`;
        add(make("p", { className: "chart-title", textContent: name }), step.show === "bars" ? barChart(step) : lineChart(step));
      }
      add(table(step));
    }
    offerFollowUp(work, "Ask a follow-up, such as “and in 2025?”");
  },

  async asked(work, { text }) {
    reply(work, text);
    offerFollowUp(work, "Your answer");
  },

  async declined(work, { text }) { reply(work, text); },
  async stopped(work, { text }) { reply(work, text); },
  async failed(work) { reply(work, "I couldn’t write a query that works for this. Try asking it in another way."); },
};

function reply(work, text, className = "") {
  work.status.before(make("p", { className: `reply ${className}`, textContent: text }));
}

function offerFollowUp(work, label) {
  const input = make("input", { name: "question", minLength: 3, maxLength: 300, required: true, autocomplete: "off" });
  const form = make("form", { className: "follow" }, make("label", {}, label, input), make("button", { textContent: "Ask" }));
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const before = { question: work.question, sql: work.sql || "-- no query" };
    ask(input.value.trim(), { earlier: [...work.earlier, before].slice(-3) });
  });
  work.sheet.append(form);
}

export function format(value, kind = "number") {
  if (value === null) return "none";
  return kind === "number" ? value.toLocaleString(undefined, { maximumFractionDigits: 2 }) : String(value);
}


// Printing a query, line by line, with parts of it circled or highlighted

function printQuery(target, sql, spans, wrap, animate = true) {
  target.replaceChildren();
  let start = 0;
  sql.split("\n").forEach((text, number) => {
    const line = make("span", { className: "line" });
    line.style.setProperty("--n", animate ? number : 0);
    let done = 0;
    for (const [from, to] of spans.map(([a, b]) => [a - start, Math.min(b - start, text.length)]).sort((a, b) => a[0] - b[0])) {
      if (from < done || from >= text.length || to <= from) continue;
      line.append(...inBold(text.slice(done, from)));
      const special = wrap();
      special.prepend(...inBold(text.slice(from, to)));
      line.append(special);
      done = to;
    }
    line.append(...inBold(text.slice(done)));
    target.append(line);
    start += text.length + 1;
  });
}

function inBold(text) {
  const parts = [];
  let done = 0;
  for (const word of text.matchAll(KEYWORDS)) {
    if (!word[1]) continue;      // words in quotes are data, not SQL
    parts.push(text.slice(done, word.index), make("b", { textContent: word[0] }));
    done = word.index + word[0].length;
  }
  return [...parts, text.slice(done)];
}

function drawing(viewBox, path) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  const line = document.createElementNS("http://www.w3.org/2000/svg", "path");
  svg.setAttribute("viewBox", viewBox);
  svg.setAttribute("aria-hidden", "true");
  line.setAttribute("d", path);
  svg.append(line);
  return svg;
}

function circle(word) {
  const width = word.offsetWidth + 16, height = word.offsetHeight + 9;
  const [start, ...rest] = CIRCLE.map(([x, y]) => `${x * width} ${y * height}`);
  const svg = drawing(`0 0 ${width} ${height}`, `M${start}C${rest.join(" ")}`);
  svg.firstChild.setAttribute("pathLength", "1");
  word.append(svg);
}

const tick = () => drawing("0 0 20 18", "M2 10.5 7.5 16 18 2");


// Starting the page

document.querySelector("#ask").addEventListener("submit", (event) => {
  event.preventDefault();
  ask(event.target.question.value.trim());
});
document.querySelectorAll("[data-question]").forEach((button) =>
  button.addEventListener("click", () => ask(button.dataset.question)));

document.fonts.load("17px Kalam").finally(() =>
  ask(document.querySelector("[data-question]").dataset.question, { opening: true }));

fetch("/store").then((response) => response.json()).then(({ counts, definitions }) => {
  const has = (table, name = table) => `${counts[table].toLocaleString()} ${name}`;
  document.querySelector("#contents").textContent =
    `${has("customers")}, ${has("products")}, ${has("orders")}, ${has("payments")}, ${has("shipments", "deliveries")}, ` +
    `${has("returns")} and ${has("reviews")}, starting in January 2025.`;
  document.querySelector("#definitions").append(...definitions.map((sentence) =>
    make("li", {}, ...sentence.split("**").map((part, place) => place % 2 ? make("strong", { textContent: part }) : part))));
  document.querySelector("#store").hidden = false;
});
