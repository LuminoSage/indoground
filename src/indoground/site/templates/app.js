// The results explorer: reads data/*.json and draws one page for each address after the "#".
// Text from models is only ever set as text, never as HTML, and links in it are not clickable.
"use strict";

const NONE = "base"; // the setup without the layer
const BEST = "full_v2"; // the newest layer
const MAIN_SETUPS = [NONE, "full", BEST];
const PAGE_SIZE = 40;
const VERDICTS = {
  right: { sign: "✓", name: "Right" },
  partly: { sign: "◐", name: "Partly right" },
  wrong: { sign: "✕", name: "Wrong" },
  none: { sign: "–", name: "Not scored" },
};
const NUMBERS = ["No", "One", "Two", "Three", "Four", "Five"];
const CHECK_SIGNS = { pass: "✓", fail: "✕", unknown: "?" };

const app = document.getElementById("app");
const about = document.getElementById("about");
const tip = document.getElementById("tip");
const files = new Map();
let site; // data/summary.json, with lookups added

// --- Small helpers ---------------------------------------------------------------------------

function make(tag, attributes, children, namespace) {
  const node = namespace ? document.createElementNS(namespace, tag) : document.createElement(tag);
  for (const [name, value] of Object.entries(attributes || {})) {
    if (value === undefined || value === null || value === false) continue;
    if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children.flat(Infinity).filter((child) => child !== null && child !== undefined && child !== false));
  return node;
}
const h = (tag, attributes, ...children) => make(tag, attributes, children);
const svg = (tag, attributes, ...children) => make(tag, attributes, children, "http://www.w3.org/2000/svg");

const percent = (value) => `${(value * 100).toFixed(1).replace(/\.0$/, "")}%`;
const points = (value) => `${value > 0 ? "+" : value < 0 ? "−" : ""}${Math.abs(value * 100).toFixed(1).replace(/\.0$/, "")}`;
// With every answer right, or every one wrong, resampling finds no spread. "100% to 100%" would look too sure.
function range(found) {
  if (found.low !== found.high) return `${percent(found.low)} to ${percent(found.high)}`;
  return found.value === 1 ? `all ${found.n} right` : found.value === 0 ? `none of ${found.n} right` : `${plural(found.n, "question")}`;
}
const plural = (count, word) => `${count.toLocaleString("en")} ${word}${count === 1 ? "" : "s"}`;
const verdictOf = (score) => (score === null ? "none" : score === 1 ? "right" : score === 0 ? "wrong" : "partly");

function address(path, values) {
  const query = new URLSearchParams(Object.entries(values || {}).filter(([, value]) => value));
  return `#/${path}${query.size ? `?${query}` : ""}`;
}

// Only addresses of sources go through here, never one that a model wrote.
function outside(url, ...children) {
  if (!/^https?:\/\//.test(url || "")) return h("span", {}, ...children);
  return h("a", { href: url, target: "_blank", rel: "noopener noreferrer" }, ...children);
}

function verdict(score) {
  const kind = verdictOf(score);
  return h("span", { class: `verdict ${kind}` }, h("span", { "aria-hidden": "true" }, VERDICTS[kind].sign), ` ${VERDICTS[kind].name}`);
}

async function load(name) {
  if (!files.has(name)) {
    files.set(name, fetch(`data/${name}.json`).then((answer) => {
      if (!answer.ok) throw new Error(`data/${name}.json: ${answer.status}`);
      return answer.json();
    }));
    files.get(name).catch(() => files.delete(name));
  }
  return files.get(name);
}

// Models of one size. Two sizes are never in one chart or table.
const systemsOf = (models, runs) => site.systems.filter((system) => system.set === models.id && runs.some((run) => run.system === system.id));
const setsIn = (runs) => site.model_sets.filter((models) => systemsOf(models, runs).length);

// Calls draw(models, systems, runs) for each size, with a heading when there is more than one.
function perSize(runs, draw) {
  const sets = setsIn(runs);
  return sets.map((models) => {
    const systems = systemsOf(models, runs);
    const parts = draw(models, systems, runs.filter((run) => systems.some((system) => system.id === run.system)));
    return sets.length > 1 ? h("div", { class: "size" }, h("h3", {}, models.name), h("p", {}, models.note), parts) : parts;
  });
}

const byId = (list) => Object.fromEntries(list.map((entry) => [entry.id, entry]));

function select(label, value, options, change) {
  return h("label", { class: "field" }, h("span", {}, label),
    h("select", { onchange: (event) => change(event.target.value) },
      options.map(([id, name]) => h("option", { value: id, selected: id === value }, name))));
}

// --- Charts ----------------------------------------------------------------------------------

function plot(height, label, ...marks) {
  const grid = [0, 25, 50, 75, 100].map((x) => svg("line", { class: "grid", x1: `${x}%`, x2: `${x}%`, y1: 0, y2: height }));
  return h("div", { class: "plot" }, svg("svg", { width: "100%", height, role: "img", "aria-label": label }, grid, marks));
}

const scale = () => h("div", { class: "scale", "aria-hidden": "true" }, h("span", {}, "0%"), h("span", {}, "50%"), h("span", {}, "100%"));

function band(found, name, y, size) {
  if (!found || found.high === found.low) return null;
  return svg("rect", { class: `band ${name}`, x: `${found.low * 100}%`, width: `${(found.high - found.low) * 100}%`, y: y - size / 2, height: size, rx: size / 2 });
}

// From "no layer" to the layer: a dotted trail, like the rows of dots drawn in wax on batik.
function trail(system, category, group) {
  const of = (setup) => group.runs.find((run) => run.system === system.id && run.setup === setup);
  const before = category === "average" ? of(NONE).average : of(NONE).categories[category];
  const after = category === "average" ? of(BEST).average : of(BEST).categories[category];
  const name = category === "average" ? "overall (macro)" : category;
  const change = group.changes.find((row) => row.system === system.id && row.setup === BEST && row.name === name);
  const clear = change.low > 0 || change.high < 0;
  const y = 15;
  const words = `${system.name}: ${percent(before.value)} without the layer (${range(before)}), ${percent(after.value)} with layer 0.2 (${range(after)}).`;
  return h("div", { class: "row", tabindex: "0", "data-tip": `${words} Change ${points(change.value)} points${clear ? "" : ", which may be chance"}.` },
    h("span", { class: "row-name" }, system.name),
    plot(30, words,
      band(before, "none", y, 12), band(after, "best", y, 12),
      before.value !== after.value && svg("line", { class: `trail ${after.value < before.value ? "down" : "up"}`, x1: `${before.value * 100}%`, x2: `${after.value * 100}%`, y1: y, y2: y }),
      svg("circle", { class: "dot none", cx: `${before.value * 100}%`, cy: y, r: 5 }),
      svg("circle", { class: "dot best", cx: `${after.value * 100}%`, cy: y, r: 6 })),
    h("span", { class: "row-value" }, points(change.value), clear ? null : h("small", {}, "unclear")));
}

const legend = () => h("p", { class: "legend" },
  h("span", {}, h("i", { class: "key none" }), "No layer"),
  h("span", {}, h("i", { class: "key best" }), "Layer 0.2"),
  h("span", {}, h("i", { class: "key bands" }), "95% range"),
  h("span", { class: "quiet" }, "Right: change in points"));

function trails(group, systems) {
  const kinds = site.categories.filter((category) => group.questions[category.id]);
  return h("figure", { class: "trails" }, legend(),
    h("div", { class: "panels" }, kinds.map((category) => h("section", { class: "panel" },
      h("h4", {}, h("a", { href: address(`category/${category.id}`) }, category.name)),
      h("p", { class: "quiet" }, plural(group.questions[category.id], "question")),
      systems.map((system) => trail(system, category.id, group)), scale()))));
}

const SETUP_COLOURS = { base: "none", closed: "none", context: "none", full: "older", full_v2: "best" };

function bar(run, found) {
  const setup = site.setup[run.setup];
  const kind = SETUP_COLOURS[run.setup] || "part";
  const words = `${site.system[run.system].name}, ${setup.name}: ${percent(found.value)} (${range(found)}), ${plural(found.n, "question")}`;
  const middle = 15;
  return h("div", { class: "row", tabindex: "0", "data-tip": words },
    h("span", { class: "row-name" }, setup.name),
    plot(30, words,
      found.value > 0 && svg("rect", { class: `bar ${kind}`, x: 0, width: `${found.value * 100}%`, y: middle - 8, height: 16, rx: 4 }),
      found.value > 0 && svg("rect", { class: `bar ${kind}`, x: 0, width: 4, y: middle - 8, height: 16 }),
      found.high > found.low && [["whisker under", 5], ["whisker", 2]].map(([name, width]) => svg("line", { class: name, "stroke-width": width, x1: `${found.low * 100}%`, x2: `${found.high * 100}%`, y1: middle, y2: middle })),
      found.high > found.low && [found.low, found.high].map((x) => svg("line", { class: "whisker", "stroke-width": 2, x1: `${x * 100}%`, x2: `${x * 100}%`, y1: middle - 4, y2: middle + 4 }))),
    h("span", { class: "row-value" }, percent(found.value)));
}

// --- Tables ----------------------------------------------------------------------------------

function cell(found) {
  if (!found) return h("td", { class: "quiet" }, "–");
  return h("td", {}, percent(found.value), h("small", {}, range(found)));
}

function table(caption, head, rows) {
  return h("div", { class: "scroller", tabindex: "0", role: "region", "aria-label": caption },
    h("table", {}, h("caption", {}, caption),
      h("thead", {}, h("tr", {}, head.map((name) => h("th", { scope: "col" }, name)))), h("tbody", {}, rows)));
}

function scores(group, runs, title) {
  const kinds = site.categories.filter((category) => group.questions[category.id]);
  const count = kinds.length;
  const known = group.id === "alone" ? kinds.filter((category) => category.id !== "terkini").length : null;
  const head = ["Model", "Setup", ...kinds.map((category) => `${category.name} (${group.questions[category.id]})`),
    known ? `Average of ${known}, without recent facts` : `Average of the ${count}`];
  const rows = runs.map((run, index) => h("tr", { class: index && runs[index - 1].system !== run.system ? "new-model" : null },
    h("th", { scope: "row" }, site.system[run.system].name), h("td", {}, site.setup[run.setup].name),
    kinds.map((category) => cell(run.categories[category.id])), cell(known ? run.average_without_terkini : run.average)));
  return table(`${title}: score per kind of question, with the 95% range below it`, head, rows);
}

// --- Pages -----------------------------------------------------------------------------------

function spread(values) {
  const [low, high] = [Math.min(...values), Math.max(...values)].map((value) => Math.round(value * 100));
  return low === high ? `${low}%` : `${low} to ${high}%`;
}

const listed = (names) => names.length > 1 ? `${names.slice(0, -1).join(", ")} and ${names[names.length - 1]}` : names.join("");

function headline(group) {
  const of = (setup) => spread(group.runs.filter((run) => run.setup === setup).map((run) => run.average.value));
  const total = Object.values(group.questions).reduce((sum, count) => sum + count, 0);
  const better = (category) => {
    const rows = group.changes.filter((row) => row.setup === BEST && row.name === category.id);
    return rows.length && rows.every((row) => row.low > 0);
  };
  const asked = site.categories.filter((category) => group.questions[category.id]);
  const same = asked.filter((category) => !better(category)).map((category) => category.name.toLowerCase());
  const worse = same.length ? site.systems.filter((system) => group.changes.some((row) =>
    row.system === system.id && row.setup === BEST && row.high < 0 && site.category[row.name])) : [];
  const sizes = setsIn(group.runs).map((models, index) => {
    const count = systemsOf(models, group.runs).length;
    const number = NUMBERS[count] || String(count);
    return index ? `${number.toLowerCase()} of ${models.billions} billion` : `${number} ${count === 1 ? "model" : "models"} of ${models.billions} billion parameters`;
  });
  return [
    h("h1", { tabindex: "-1" }, `Asked in Indonesian, open models scored ${of(NONE)}. With checked sources and a clock, ${of(BEST)}.`),
    h("p", { class: "lead" }, `${listed(sizes)} answered ${total} new questions, alone and with a layer of ordinary code around them. `,
      same.length ? h("strong", {}, `The layer did not clearly help with one kind: ${same.join(", ")}.`,
        worse.length ? ` It clearly made that worse for ${listed(worse.map((system) => system.name))}.` : "") : null,
      " Every answer is here to read."),
  ];
}

function bubble(run, answer, detail) {
  return h("div", { class: `reply ${SETUP_COLOURS[run.setup] || "part"}` },
    h("h3", {}, site.setup[run.setup].name), verdict(answer.score),
    h("p", { class: "said", lang: "id" }, answer.text || "(empty answer)"),
    answer.steps && answer.steps.length ? h("p", { class: "quiet" }, `Used: ${used(answer.steps)}`) : null,
    detail);
}

const TOOL_NAMES = { clock: "the clock", search: "the search", calculator: "the period calculator", checked: "the checker" };
const used = (steps) => [...new Set(steps.map((step) => TOOL_NAMES[step.kind]).filter(Boolean))].join(", ");

function example() {
  const system = site.systems[0];
  const box = h("div", { class: "example-body", "aria-live": "polite" });
  const questions = site.examples.map((id) => ({ id, category: site.question[id].category }));
  const tabs = questions.map(({ id, category }) => h("button", { type: "button", onclick: () => show(id) }, site.category[category].name));
  async function show(id) {
    tabs.forEach((tab, index) => tab.setAttribute("aria-pressed", String(questions[index].id === id)));
    const question = site.question[id];
    const detail = (await load(`answers/${question.set}-${question.category}`))[id];
    const reply = (setup) => {
      const answer = detail.answers.find((found) => site.runs[found.run].system === system.id && site.runs[found.run].setup === setup);
      return bubble(site.runs[answer.run], answer);
    };
    box.replaceChildren(
      h("p", { class: "asked", lang: "id" }, detail.question),
      h("p", { class: "truth" }, h("span", {}, "Right answer: "), detail.right.answer.join("; ")),
      h("div", { class: "replies" }, reply(NONE), reply(BEST)),
      h("p", {}, h("a", { href: address(`question/${id}`) }, "See all models and what the layer did")));
  }
  show(questions[0].id);
  return h("section", { class: "example", "aria-label": "Example" },
    h("div", { class: "tabs" }, tabs), box,
    h("p", { class: "quiet" }, `${system.name}. The first new question of each kind, so nobody picked the best ones.`));
}

function resultsPage() {
  const group = site.group.new;
  const parts = [h("div", { class: "hero" }, h("div", {}, headline(group)), example()),
    h("section", {}, h("h2", {}, "New questions: with and without the layer"), h("p", {}, group.note),
      perSize(group.runs, (models, systems, runs) => [trails(group, systems), scores(group, runs, `${group.name}, ${models.name}`)]))];
  for (const id of ["first", "alone"]) {
    const other = site.group[id];
    if (other) parts.push(h("section", {}, h("h2", {}, other.name), h("p", {}, other.note),
      perSize(other.runs, (models, systems, runs) => scores(other, runs, `${other.name}, ${models.name}`))));
  }
  parts.push(h("section", {}, h("h2", {}, "Look closer"),
    h("ul", { class: "kinds" }, site.categories.map((category) => h("li", {},
      h("a", { href: address(`category/${category.id}`) }, category.name), h("span", {}, category.what))))));
  return ["Results", parts];
}

async function categoryPage(id) {
  const category = site.category[id];
  if (!category) return missing();
  const questions = await load("questions");
  const parts = [h("p", { class: "crumbs" }, h("a", { href: "#/" }, "Results")),
    h("h1", { tabindex: "-1" }, category.name), h("p", { class: "lead" }, category.what),
    h("nav", { class: "tabs", "aria-label": "Kinds of question" }, site.categories.map((other) =>
      h("a", { href: address(`category/${other.id}`), "aria-current": other.id === id ? "page" : null }, other.name)))];
  for (const group of site.groups.filter((found) => found.questions[id])) {
    const runs = group.runs.filter((run) => run.categories[id]);
    // Reports of real companies are longer than the made-up ones, so the two are also shown apart.
    const apart = id === "periode" && runs.some((run) => run.companies.real);
    parts.push(h("section", {}, h("h2", {}, `${group.name} (${group.questions[id]})`), h("p", {}, group.note),
      perSize(runs, (models, systems, mine) => [
        h("figure", { class: "panels small" }, systems.map((system) => h("div", { class: "panel" }, h("h4", {}, system.name),
          mine.filter((run) => run.system === system.id).map((run) => bar(run, run.categories[id])), scale()))),
        h("details", {}, h("summary", {}, "Show as a table"), table(`${category.name}, ${group.name.toLowerCase()}, ${models.name}`,
          ["Model", "Setup", "Score", ...(apart ? ["Real companies", "Made-up companies"] : [])],
          mine.map((run) => h("tr", {}, h("th", { scope: "row" }, site.system[run.system].name), h("td", {}, site.setup[run.setup].name),
            cell(run.categories[id]), apart ? [cell(run.companies.real), cell(run.companies.made_up)] : null)))),
        problems(questions, group, id, models)])));
  }
  return [category.name, parts];
}

function problems(questions, group, category, models) {
  const mine = site.runs.filter((run) => run.group === group.id && site.system[run.system].set === models.id);
  const counts = new Map();
  for (const question of questions.filter((found) => found.category === category)) {
    for (const [index, , tags] of question.answers) {
      const run = site.runs[index];
      if (!mine.includes(run) || (group.layer && !MAIN_SETUPS.includes(run.setup))) continue;
      for (const tag of tags) {
        if (!counts.has(tag)) counts.set(tag, new Map());
        counts.get(tag).set(run.setup, (counts.get(tag).get(run.setup) || 0) + 1);
      }
    }
  }
  if (!counts.size) return h("p", {}, "No problems found in these answers.");
  const setups = [...new Set(mine.map((run) => run.setup))]
    .filter((setup) => MAIN_SETUPS.includes(setup) || group.id === "alone");
  const total = (entry) => [...entry[1].values()].reduce((sum, count) => sum + count, 0);
  const rows = [...counts].sort((a, b) => total(b) - total(a)).map(([tag, found]) => {
    const problem = site.problems[tag];
    return h("tr", {}, h("th", { scope: "row" }, problem.name, h("small", {}, problem.what)),
      setups.map((setup) => h("td", {}, found.get(setup)
        ? h("a", { href: address("problems", { set: group.id, category, model: models.id, setup, problem: problem.id, verdict: "all" }) }, found.get(setup)) : "0")));
  });
  return h("details", {}, h("summary", {}, "What went wrong"),
    table(`Answers with each problem, all ${models.name} together`, ["Problem", ...setups.map((setup) => site.setup[setup].name)], rows));
}

async function problemsPage(_, values) {
  const questions = await load("questions");
  const chosen = { set: "new", category: "", model: "", setup: "", problem: "", verdict: "wrong", text: "", ...Object.fromEntries(values) };
  const list = h("ul", { class: "found" });
  const count = h("p", { role: "status", class: "count" });
  const more = h("button", { type: "button", onclick: () => draw(shown + PAGE_SIZE) }, "Show more");
  let rows = [];
  let shown = 0;

  function filter() {
    const text = chosen.text.trim().toLowerCase();
    const tag = site.problems.findIndex((problem) => problem.id === chosen.problem);
    rows = [];
    for (const question of questions) {
      if (chosen.category && question.category !== chosen.category) continue;
      if (text && !`${question.id} ${question.question}`.toLowerCase().includes(text)) continue;
      for (const [index, score, tags] of question.answers) {
        const run = site.runs[index];
        const kind = verdictOf(score);
        if (run.group !== chosen.set || (chosen.model && ![run.system, site.system[run.system].set].includes(chosen.model)) || (chosen.setup && run.setup !== chosen.setup)) continue;
        if ((tag >= 0 && !tags.includes(tag)) || (chosen.verdict !== "all" && kind !== chosen.verdict)) continue;
        rows.push({ question, run, score, tags });
      }
    }
    list.replaceChildren();
    shown = 0;
    draw(PAGE_SIZE);
  }

  function draw(until) {
    list.append(...rows.slice(shown, until).map(({ question, run, score, tags }) => h("li", {},
      h("a", { href: address(`question/${question.id}`, { model: run.system }) }, h("span", { lang: "id" }, question.question)),
      h("p", {}, verdict(score), ` ${site.system[run.system].name}, ${site.setup[run.setup].name.toLowerCase()}`),
      tags.length ? h("p", { class: "tags" }, tags.map((tag) => h("span", { title: site.problems[tag].what }, site.problems[tag].name))) : null)));
    shown = Math.min(until, rows.length);
    count.textContent = rows.length ? `${plural(rows.length, "answer")} found, ${shown} shown` : "No answer fits these choices. Remove one of them.";
    more.hidden = shown >= rows.length;
  }

  const change = (name) => (value) => {
    chosen[name] = value;
    if (name === "set") chosen.setup = "";
    history.replaceState(null, "", address("problems", chosen));
    if (name === "set") filters.replaceChildren(...fields());
    filter();
  };
  const all = (name, list_) => [["", name], ...list_.map((entry) => [entry.id, entry.name])];
  const fields = () => {
    const setups = site.setups.filter((setup) => site.runs.some((run) => run.group === chosen.set && run.setup === setup.id));
    return [
      select("Questions", chosen.set, site.groups.map((group) => [group.id, group.name]), change("set")),
      select("Kind", chosen.category, all("All kinds", site.categories), change("category")),
      select("Model", chosen.model, [["", "All models"], ...site.model_sets.map((models) => [models.id, `All ${models.name}`]), ...site.systems.map((system) => [system.id, system.name])], change("model")),
      select("Setup", chosen.setup, all("All setups", setups), change("setup")),
      select("Verdict", chosen.verdict, [["wrong", "Wrong"], ["partly", "Partly right"], ["right", "Right"], ["all", "All verdicts"]], change("verdict")),
      select("Problem", chosen.problem, all("All problems", site.problems), change("problem")),
      h("label", { class: "field wide" }, h("span", {}, "Words in the question"),
        h("input", { type: "search", value: chosen.text, oninput: (event) => change("text")(event.target.value) })),
    ];
  };
  const filters = h("form", { class: "filters", onsubmit: (event) => event.preventDefault() }, fields());
  filter();
  return ["Wrong answers", [h("h1", { tabindex: "-1" }, "Wrong answers"),
    h("p", { class: "lead" }, "Find the answers that failed, and see why. Choose another verdict to read the right ones."),
    filters, count, list, more]];
}

// What the layer did for one answer, step by step.
const STEPS = {
  understood: (step) => ["Read the question", h("p", {}, `As one about ${step.text}.`)],
  clock: (step) => ["Clock", h("p", { class: "said", lang: "id" }, step.text)],
  calculator: (step) => ["Period calculator", h("p", { class: "said", lang: "id" }, step.text)],
  search: (step) => [`Search: ${plural(step.documents.length, "passage")}`, h("ol", {}, step.documents.map((found) => h("li", { value: found.number },
    outside(found.url, found.publisher || "Document"), found.published ? h("span", { class: "quiet" }, `, ${found.published}`) : null)))],
  sent_back: (step) => ["Sent back to the model", [h("ul", { lang: "id" }, step.problems.map((problem) => h("li", {}, problem))),
    h("details", {}, h("summary", {}, "The answer that was sent back"), h("p", { class: "said", lang: "id" }, step.text))]],
  checked: (step) => ["Checker", [h("p", {}, `${plural(step.kept, "sentence")} passed${step.dropped.length ? `, ${step.dropped.length} removed:` : "."}`),
    step.dropped.length ? h("ul", { lang: "id" }, step.dropped.map((sentence) => h("li", {}, sentence))) : null]],
  links_removed: (step) => ["Links removed", h("ul", {}, step.urls.map((url) => h("li", {}, url)))],
};

function answerDetail(answer) {
  return [
    answer.problems.length ? h("p", { class: "tags" }, answer.problems.map((id) => h("span", { title: site.problem[id].what }, site.problem[id].name))) : null,
    h("details", {}, h("summary", {}, "How it was scored"),
      h("ul", { class: "checks" }, answer.checks.map(([name, status]) => h("li", { class: status },
        h("span", { "aria-hidden": "true" }, CHECK_SIGNS[status]), ` ${site.checks[name]}`, h("span", { class: "quiet" }, `: ${{ pass: "yes", fail: "no" }[status] || "could not be checked"}`)))),
      answer.read_by === "llm" ? h("p", { class: "quiet" }, "A language model read the figures out of this answer.") : null,
      answer.ended !== "stop" ? h("p", { class: "quiet" }, answer.ended === "length" ? "The answer was cut off at the length limit." : "The answer was stopped because it kept repeating itself.") : null),
    answer.steps === null ? null : h("details", {}, h("summary", {}, "What the layer did"),
      answer.steps.length ? h("ol", { class: "steps" }, answer.steps.map((step) => {
        const [name, body] = STEPS[step.kind](step);
        return h("li", {}, h("h4", {}, name), body);
      })) : h("p", {}, "Nothing: it saw no need for a tool here.")),
  ];
}

async function questionPage(id, values) {
  const questions = await load("questions");
  const at = questions.findIndex((found) => found.id === id);
  if (at < 0) return missing();
  const { set, category } = questions[at];
  const detail = (await load(`answers/${set}-${category}`))[id];
  const system = site.system[values.get("model")] || site.systems[0];
  const mine = detail.answers.filter((answer) => site.runs[answer.run].system === system.id);
  const pick = (test) => mine.filter((answer) => test(site.runs[answer.run])).map((answer) => bubble(site.runs[answer.run], answer, answerDetail(answer)));
  const main = pick((run) => run.group !== "alone" && MAIN_SETUPS.includes(run.setup));
  const parts = pick((run) => run.group !== "alone" && !MAIN_SETUPS.includes(run.setup));
  const alone = pick((run) => run.group === "alone");
  const beside = (step, words) => {
    const other = questions[at + step];
    return other && other.set === set && other.category === category ? h("a", { href: address(`question/${other.id}`, { model: values.get("model") }) }, words) : null;
  };
  const right = detail.right;
  return [detail.question, [
    h("p", { class: "crumbs" }, h("a", { href: "#/" }, "Results"), h("a", { href: address(`category/${category}`) }, site.category[category].name), h("span", {}, id)),
    h("h1", { class: "asked", lang: "id", tabindex: "-1" }, detail.question),
    h("dl", { class: "facts" },
      detail.now_utc ? [h("dt", {}, "Server clock"), h("dd", {}, `${detail.now_utc.replace("T", " ").replace("Z", "")} UTC`)] : null,
      detail.channel === "plain_text" ? [h("dt", {}, "Shown in"), h("dd", {}, "A chat app that only shows plain text")] : null,
      h("dt", {}, "Right answer"), h("dd", { class: "right-answer" }, right.answer.map((line) => h("p", {}, line))),
      right.not.length ? [h("dt", {}, "Easily mistaken for it"), h("dd", {}, right.not.map((line) => h("p", { lang: "id" }, line)))] : null,
      detail.as_of ? [h("dt", {}, "As of"), h("dd", {}, detail.as_of)] : null,
      detail.sources.length ? [h("dt", {}, "Source"), h("dd", {}, detail.sources.map((source) => h("p", {}, outside(source.url, source.title), h("span", { class: "quiet" }, ` ${[source.publisher, source.where].filter(Boolean).join(", ")}`))))] : null,
      h("dt", {}, "Checked by"), h("dd", {}, detail.verified_by === "code" ? "Code that works it out" : "A person, against the source")),
    detail.documents.length ? h("details", {}, h("summary", {}, `Report given with the question (${detail.documents.length})`), detail.documents.map((found) =>
      h("div", { class: "document", lang: "id" }, h("h3", {}, found.title), h("p", { class: "quiet" }, found.publisher), h("p", { class: "said" }, found.text)))) : null,
    h("nav", { class: "tabs", "aria-label": "Model" }, site.systems.map((other) =>
      h("a", { href: address(`question/${id}`, { model: other.id }), "aria-current": other === system ? "page" : null }, other.name))),
    h("h2", {}, `${system.name}: without and with the layer`),
    main.length ? h("div", { class: "replies" }, main) : h("p", {}, "This question was not asked with the layer."),
    parts.length ? h("details", {}, h("summary", {}, "With only parts of the layer"), h("div", { class: "replies" }, parts)) : null,
    alone.length ? h("section", { class: "apart" }, h("h2", {}, "The model alone, under other rules"), h("p", {}, site.group.alone.note), h("div", { class: "replies" }, alone)) : null,
    h("p", { class: "beside" }, beside(-1, "Previous question"), beside(1, "Next question")),
  ]];
}

const missing = () => ["Not found", [h("h1", { tabindex: "-1" }, "There is no such page"), h("p", {}, h("a", { href: "#/" }, "Go to the results"))]];

// --- Addresses -------------------------------------------------------------------------------

const PAGES = { "": resultsPage, category: categoryPage, problems: problemsPage, question: questionPage };
let turn = 0;
let place = "";

async function route() {
  const hash = location.hash || "#/";
  if (!hash.startsWith("#/")) return;
  const mine = ++turn;
  const [path, query] = hash.slice(2).split("?");
  const [page, ...rest] = path.split("/").map(decodeURIComponent);
  tip.hidden = true;
  document.querySelectorAll(".top nav a").forEach((link) => {
    const here = link.getAttribute("href") === `#/${page}` && !link.dataset.link;
    if (here) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  about.hidden = page !== "about";
  app.hidden = page === "about";
  let title = "How it works";
  if (page !== "about") {
    try {
      const [name, parts] = await (PAGES[page] || missing)(rest.join("/"), new URLSearchParams(query));
      if (mine !== turn) return;
      title = name;
      app.replaceChildren(...parts.flat(Infinity).filter(Boolean));
    } catch (error) {
      if (mine === turn) failed(error);
      return;
    }
  }
  document.title = `${title} · IndoGround`;
  // Another model for the same question: stay where the reader is.
  if (place && place !== path) {
    window.scrollTo(0, 0);
    (page === "about" ? about : app).querySelector("h1").focus({ preventScroll: true });
  }
  place = path;
}

function failed(error) {
  const local = location.protocol === "file:";
  app.replaceChildren(h("div", { class: "notice" }, h("h1", {}, "The results could not be loaded"),
    h("p", {}, local ? "Browsers do not let a page read files next to it when it is opened from a folder. Start a small server in this folder with “python -m http.server”, then open http://localhost:8000."
      : "Check your connection and load the page again."), h("p", { class: "quiet" }, String(error.message || error))));
}

function showTip(event) {
  const mark = event.target.closest && event.target.closest("[data-tip]");
  if (!mark) { tip.hidden = true; return; }
  tip.textContent = mark.dataset.tip;
  tip.hidden = false;
  const box = mark.getBoundingClientRect();
  const left = Math.max(8, Math.min(box.left + box.width / 2 - tip.offsetWidth / 2, document.documentElement.clientWidth - tip.offsetWidth - 8));
  const above = box.top - tip.offsetHeight - 6;
  tip.style.setProperty("left", `${left}px`);
  tip.style.setProperty("top", `${above > 8 ? above : box.bottom + 6}px`);
}

async function start() {
  document.addEventListener("pointerover", showTip);
  document.addEventListener("focusin", showTip);
  document.addEventListener("focusout", () => { tip.hidden = true; });
  document.addEventListener("keydown", (event) => { if (event.key === "Escape") tip.hidden = true; });
  document.addEventListener("scroll", () => { tip.hidden = true; }, { passive: true });
  document.querySelector(".skip").addEventListener("click", (event) => { event.preventDefault(); (app.hidden ? about : app).focus(); });
  try {
    const [summary, questions] = await Promise.all([load("summary"), load("questions")]);
    site = { ...summary, category: byId(summary.categories), system: byId(summary.systems), setup: byId(summary.setups),
      problem: byId(summary.problems), group: byId(summary.groups), question: byId(questions) };
  } catch (error) {
    failed(error);
    return;
  }
  document.querySelectorAll("[data-link]").forEach((link) => { link.href = site.links[link.dataset.link]; });
  document.querySelectorAll("[data-fill]").forEach((spot) => { spot.textContent = site[spot.dataset.fill]; });
  window.addEventListener("hashchange", route);
  route();
}

start();
