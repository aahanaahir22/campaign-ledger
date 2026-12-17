"use strict";
const byId = (id) => document.getElementById(id);
const filters = byId("filters");
const planForm = byId("plan-form");
const names = {first: "First touch", last: "Last touch", linear: "Linear"};
const missing = "N/A";
const number = new Intl.NumberFormat("en-US", {maximumFractionDigits: 2});
const currency = new Intl.NumberFormat("en-US", {style: "currency", currency: "USD"});
const percent = new Intl.NumberFormat("en-US", {style: "percent", maximumFractionDigits: 2});
const money = value => value == null ? missing : currency.format(value);
const count = value => value == null ? missing : number.format(value);
const pct = value => value == null ? missing : percent.format(value);
const ratio = value => value == null ? missing : count(value) + "×";
const points = value => value == null ? missing : count(value * 100) + " pp";
const probability = value => value == null ? missing : value.toPrecision(3);
const metrics = [
  ["Impressions", "impressions", count], ["Clicks", "clicks", count],
  ["CTR", "ctr", pct, "Clicks ÷ impressions"], ["Spend", "spend", money],
  ["Revenue", "revenue", money], ["Purchase credit", "orders", count],
  ["CPC", "cpc", money, "Spend ÷ clicks"], ["CPM", "cpm", money, "Spend ÷ impressions × 1,000"],
  ["CPA", "cpa", money, "Spend ÷ paid purchase credit"], ["Paid media CAC", "cac", money, "Spend ÷ new-customer acquisition credit"],
  ["ROAS", "roas", ratio, "Attributed paid revenue ÷ spend"], ["Click-to-purchase", "purchase_rate", pct, "Paid purchase credit ÷ clicks"]
];
const origin = new URL("./", document.currentScript.src);
let live = false;
let seeded = false;
let defaults;
let firstLoad = true;
let requestNumber = 0;
let planParams = new URLSearchParams();
let currentCriteria = "";

function el(tag, value, className) {
  const node = document.createElement(tag);
  if (value != null) node.textContent = value;
  if (className) node.className = className;
  return node;
}
function set(id, value) { byId(id).textContent = value; }

function table(target, columns, rows, sortable = false) {
  const host = typeof target === "string" ? byId(target) : target;
  host.replaceChildren();
  if (!rows.length) { host.append(el("p", "No records match this selection.")); return; }
  const wrap = el("div", null, "table-wrap");
  wrap.tabIndex = 0;
  wrap.setAttribute("role", "region");
  wrap.setAttribute("aria-label", host.closest("section")?.querySelector("h2")?.textContent || "Report table");
  const grid = el("table");
  const head = grid.createTHead().insertRow();
  const body = grid.createTBody();
  let sorted = null;
  function fill() {
    body.replaceChildren();
    for (const item of rows) {
      const row = body.insertRow();
      for (const [, key, format = value => value ?? missing] of columns) {
        row.insertCell().textContent = format(item[key], item);
      }
    }
  }
  columns.forEach(([label, key, , hint]) => {
    const th = el("th", sortable ? null : label);
    th.scope = "col";
    if (hint) th.title = hint;
    if (sortable) {
      const button = el("button", label);
      button.type = "button";
      button.addEventListener("click", () => {
        const direction = sorted?.key === key ? -sorted.direction : -1;
        sorted = {key, direction};
        for (const cell of head.cells) cell.removeAttribute("aria-sort");
        th.setAttribute("aria-sort", direction === 1 ? "ascending" : "descending");
        rows.sort((left, right) => {
          const a = left[key], b = right[key];
          if (a == null) return b == null ? 0 : 1;
          if (b == null) return -1;
          return direction * (typeof a === "number" ? a - b : String(a).localeCompare(b));
        });
        fill();
      });
      th.append(button);
    }
    head.append(th);
  });
  fill();
  wrap.append(grid);
  host.append(wrap);
}

function shiftDate(value, days) {
  const parsed = new Date(value + "T00:00:00Z");
  parsed.setUTCDate(parsed.getUTCDate() + days);
  return parsed.toISOString().slice(0, 10);
}

function chart(rows) {
  const host = byId("trend");
  host.replaceChildren();
  host.setAttribute("aria-hidden", "true");
  const labels = byId("chart-range");
  labels.replaceChildren();
  if (!rows.length) {
    host.append(el("p", "No recorded activity in this range."));
    return;
  }
  labels.append(el("span", rows[0].name), el("span", rows.at(-1).name));
  const peak = Math.max(1, ...rows.map(row => Math.max(row.spend || 0, row.revenue || 0)));
  for (const row of rows) {
    const bars = el("div", null, "bars");
    bars.title = row.name + " · Spend " + money(row.spend) + " · Revenue " + money(row.revenue);
    for (const key of ["spend", "revenue"]) {
      const bar = el("div", null, "bar " + key);
      bar.style.height = Math.max(0, (row[key] || 0) / peak * 100) + "%";
      bars.append(bar);
    }
    host.append(bars);
  }
}

function controls(report) {
  if (firstLoad) {
    for (const dimension of ["campaign", "channel", "device", "geography"]) {
      const input = filters.elements[dimension];
      input.append(new Option("All", ""), ...report.options[dimension].map(value => new Option(value, value)));
    }
  }
  for (const [key, value] of Object.entries(report.filters)) {
    const input = filters.elements[key];
    input.value = key === "end" ? shiftDate(value, -1) : value;
    if (key !== "model") input.disabled = !live;
    if (key === "start" || key === "end") {
      input.min = report.source.start;
      input.max = shiftDate(report.source.end, -1);
    }
  }
  filters.hidden = false;
  byId("reset").hidden = !live;
  if (!defaults) defaults = {...report.filters};
  firstLoad = false;
}

function signed(value, format) {
  return (value > 0 ? "+" : "") + format(value);
}

function decisionCard(budget) {
  const base = budget?.scenarios?.find(scenario => scenario.name === "Base");
  const increase = base?.rows.find(row => row.change > 0);
  const decrease = base?.rows.find(row => row.change < 0);
  const held = base?.rows.find(row => row.action === "Investigate");
  set("decision-detail", increase && decrease
    ? "Move " + money(Math.min(increase.change, -decrease.change)) + " from " + decrease.campaign + " to " + increase.campaign + "."
    : base ? "Review the modeled allocation against a " + money(budget.total) + " budget."
      : budget?.error || "Select a campaign or channel to model spend.");
  set("decision-lift", base
    ? signed(base.projected_revenue - base.baseline_revenue, money) + " in projected revenue"
    : "");
  set("decision-gate", held ? held.campaign + " stays fixed while test assignment is investigated."
    : base ? "Base scenario estimate" : "");
}

function showBudget(budget) {
  const host = byId("plan");
  host.replaceChildren();
  planForm.hidden = !live || !budget ||
    (Boolean(budget.error) && !planForm.elements.budget.value);
  const error = byId("plan-error");
  error.hidden = !budget?.error;
  set("plan-error", budget?.error || "");
  decisionCard(budget);
  if (!budget) {
    set("assumptions", "Clear device and geography filters to plan at campaign level.");
    return;
  }
  if (budget.error) return;
  planForm.elements.budget.value = budget.total;
  planForm.elements.cap.value = budget.cap;
  const base = budget.scenarios.find(scenario => scenario.name === "Base");
  const bounds = byId("bounds");
  const details = el("details");
  details.open = bounds.querySelector("details")?.open || false;
  details.append(el("summary", "Campaign minimums and maximums"));
  const savedBounds = JSON.parse(planParams.get("bounds") || "{}");
  for (const row of base.rows) {
    const group = el("div", null, "limits");
    group.append(el("span", row.campaign));
    for (const limit of ["min", "max"]) {
      const label = el("label", limit === "min" ? "Minimum (USD)" : "Maximum (USD)");
      const input = el("input");
      input.type = "number"; input.min = "0"; input.step = ".01";
      input.dataset.campaign = row.campaign; input.dataset.bound = limit;
      input.placeholder = row[limit];
      input.value = savedBounds[row.campaign]?.[limit] ?? "";
      label.append(input); group.append(label);
    }
    details.append(group);
  }
  bounds.replaceChildren(details);
  const baseline = budget.baseline;
  set("assumptions", (baseline ? "Budget baseline " + baseline.start + " to " +
    shiftDate(baseline.end, -1) + " UTC. " : "") + budget.assumptions);
  for (const scenario of budget.scenarios) {
    const panel = el("details");
    panel.open = scenario.name === "Base";
    panel.append(el("summary", scenario.name + " · projected " + money(scenario.projected_revenue) +
      " vs. " + money(scenario.baseline_revenue) + " at current allocation"));
    const tile = el("div");
    table(tile, [["Campaign","campaign"],["Action","action"],["Current","current",money],
      ["Proposed","proposed",money],["Change","change",money],["Binding limit","bound"],["Reason","reason"]], scenario.rows);
    panel.append(tile); host.append(panel);
  }
}

function render(report, query) {
  controls(report);
  byId("content").hidden = false;
  set("mode", (seeded ? "Interactive analysis" : live ? "Live ledger export" : "Saved report") +
    (report.source.synthetic ? " · Synthetic data" : ""));
  const prior = report.previous_range;
  set("date-label", report.filters.start + " to " + shiftDate(report.filters.end, -1) + " UTC · " +
    names[report.filters.model] + " · " + report.source.lookback_days + "-day lookback. " +
    (prior ? "Prior period " + prior.start + " to " + shiftDate(prior.end, -1) + " UTC."
      : "No equal-length prior period in the dataset."));
  const download = byId("download");
  download.href = new URL(live ? "api/report.xlsx?" + query : "data/" + report.filters.model + ".xlsx", origin);
  download.textContent = live ? "Download filtered report (.xlsx)" : "Download saved report (.xlsx)";
  download.hidden = false;
  const cards = byId("kpis");
  cards.replaceChildren();
  for (const [label, key, format, hint] of metrics) {
    const previous = report.previous?.[key];
    const current = report.summary[key];
    const card = el("div", null, "kpi");
    if (hint) card.title = hint;
    card.append(el("span", label), el("b", format(current)));
    if (previous != null && current != null) {
      card.append(el("small", format(previous) + " prior period"));
      if (key === "ctr" || key === "purchase_rate") card.append(el("small", signed(current - previous, points), "delta"));
      else if (previous > 0) card.append(el("small", signed((current - previous) / previous, pct) + " vs. prior", "delta"));
    }
    cards.append(card);
  }
  set("trend-note", "Gold shows media spend. Green shows purchase revenue. The table lists unavailable spend as N/A.");
  chart(report.trend);
  table("daily", [["UTC date","name"], ["Spend","spend",money], ["Revenue","revenue",money]], report.trend);
  for (const [id, key] of [["scorecard","campaigns"],["channels","channels"],["devices","devices"],["geographies","geographies"]]) {
    table(id, [["Name","name"], ...metrics], report[key], true);
  }
  set("coverage", count(report.funnel.identified) + " of " + count(report.funnel.clicks) +
    " clicks have a visitor ID. Overall funnel conversion " + pct(report.funnel.conversion) +
    ". Funnel counts use click journeys in the selected period.");
  const stages = byId("stages");
  stages.replaceChildren();
  for (const stage of report.funnel.stages) {
    const card = el("div", null, "stage");
    card.append(el("span", stage.stage), el("b", count(stage.count)));
    if (stage.loss != null) card.append(el("small", count(stage.loss) + " lost · " + pct(stage.drop_off) + " drop-off"));
    if (report.funnel.clicks) {
      const gauge = el("meter");
      gauge.max = report.funnel.clicks;
      gauge.value = stage.count;
      gauge.setAttribute("aria-label", stage.stage + " share of click journeys");
      card.append(gauge);
    }
    stages.append(card);
  }
  const segmentRows = report.funnel_groups.flatMap(group => group.stages.map(stage =>
    ({...stage, dimension: group.dimension, segment: group.segment})));
  table("funnel-segments", [["Dimension","dimension"],["Segment","segment"],["Stage","stage"],
    ["Reached","count",count],["Stage conversion","rate",pct],["Lost","loss",count],["Drop-off","drop_off",pct]], segmentRows, true);
  set("journey", report.sample ? "Example purchase from the full dataset (" + report.sample.day + ") · " +
    report.sample.touches.map(touch => touch.campaign).join(" → ") +
    ". First touch credits the first click, last touch credits the final click, and linear splits credit." : "No linked multi-campaign purchase sample.");
  table("models", [["Model","model",value => names[value]], ["Campaign","name"], ["Purchase credit","orders",count],
    ["Revenue","revenue",money], ["CPA","cpa",money], ["ROAS","roas",ratio]], report.attribution, true);
  const experiments = byId("tests");
  experiments.replaceChildren();
  if (!report.experiments.length) experiments.append(el("p", "No campaign experiments match this selection."));
  for (const test of report.experiments) {
    const card = el("article", null, "experiment");
    card.append(el("h3", test.name), el("p", test.status + " · " + test.reason, "state"));
    const armTable = el("div");
    table(armTable, [["Variant","variant"], ["Assigned","assigned",count], ["Eligible","eligible",count],
      ["Purchases","outcomes",count], ["Rate","rate",pct]], test.arms);
    const interval = test.interval?.map(points).join(" to ") || missing;
    card.append(armTable, el("p", "Lift " + points(test.lift) + " (" + pct(test.relative_lift) +
      " relative) · 95% CI " + interval + " · Fisher p " + probability(test.p) +
      " · Sample ratio p " + probability(test.srm_p) + " · Conflicts " + count(test.conflicts)),
      el("p", test.window_days + "-day outcome window · Guardrails " + test.guardrails.toLowerCase()));
    experiments.append(card);
  }
  showBudget(report.budget);
}

async function update() {
  const request = ++requestNumber;
  set("status", "Loading report…");
  try {
    const query = new URLSearchParams(new FormData(filters));
    const end = query.get("end");
    if (end) query.set("end", shiftDate(end, 1)); else query.delete("end");
    if (!query.get("start")) query.delete("start");
    const nextCriteria = ["campaign", "channel", "device", "geography"].map(key => query.get(key) || "").join("|");
    if (currentCriteria !== nextCriteria) planParams = new URLSearchParams();
    currentCriteria = nextCriteria;
    planParams.forEach((value, key) => query.set(key, value));
    const url = live ? "api/report?" + query : "data/" + filters.elements.model.value + ".json";
    const response = await fetch(new URL(url, origin));
    const result = await response.json();
    if (request !== requestNumber) return;
    if (!response.ok) throw new Error(result.error || "Report request failed");
    render(result, query);
    set("status", live ? "Report updated." : "Showing saved figures while the report service is unavailable.");
  } catch (error) {
    if (request === requestNumber) set("status", error.message);
  }
}

filters.addEventListener("submit", event => { event.preventDefault(); update(); });
filters.elements.model.addEventListener("change", update);
byId("reset").addEventListener("click", () => {
  if (!defaults) return;
  for (const [key, value] of Object.entries(defaults)) {
    filters.elements[key].value = key === "end" ? shiftDate(value, -1) : value;
  }
  planParams = new URLSearchParams();
  update();
});
byId("reset-plan").addEventListener("click", () => {
  planParams = new URLSearchParams();
  update();
});
planForm.addEventListener("submit", event => {
  event.preventDefault();
  const values = new FormData(planForm);
  const bounds = {};
  for (const input of byId("bounds").querySelectorAll("input")) {
    if (input.value !== "") {
      bounds[input.dataset.campaign] ||= {};
      bounds[input.dataset.campaign][input.dataset.bound] = input.value;
    }
  }
  planParams = new URLSearchParams({budget: values.get("budget"), cap: values.get("cap"), bounds: JSON.stringify(bounds)});
  update();
});
(async () => {
  try {
    const response = await fetch(new URL("api/mode", origin), {signal: AbortSignal.timeout(8000)});
    if (response.ok && response.headers.get("content-type")?.includes("application/json")) {
      const mode = await response.json();
      live = mode.live === true;
      seeded = mode.source === "seed";
    }
  } catch { live = false; }
  update();
})();
