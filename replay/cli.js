"use strict";

const capture = window.CAMPAIGN_CAPTURE;
const byId = id => document.getElementById(id);
const number = new Intl.NumberFormat("en");
const percent = new Intl.NumberFormat("en", {style: "percent", maximumFractionDigits: 2});
const pretty = value => JSON.stringify(value, null, 2);

if (!capture) {
  byId("step-title").textContent = "The recording could not be loaded";
  byId("step-copy").textContent = "Refresh the page or download the run evidence below.";
  byId("next").disabled = byId("auto").disabled = byId("restart").disabled = true;
} else {
  initialize();
}

function initialize() {
  const matches = capture.windows.filter(row =>
    ["impressions", "clicks", "conversions", "ctr"].every(key => row.engine[key] === row.duckdb[key])
  ).length;
  const stages = [
    {name: "Ingest", status: "ACKNOWLEDGED", title: "Write the initial events",
     description: "The engine accepts the first input, syncs its log and saves a checkpoint. Repeated IDs are counted once.",
     metric: capture.ingest.accepted, unit: "accepted events",
     log: "$ campaign-ledger --dir demo-data ingest initial.ndjson\n" + pretty(capture.ingest)},
    {name: "Crash", status: "PROCESS KILLED", warning: true, title: "Interrupt the writer after sync",
     description: "The process dies before it returns a success response. The sender has to retry because it never received an acknowledgement.",
     metric: capture.recovery.replayed_events, unit: "events waiting in the log",
     log: "$ campaign-ledger --dir demo-data ingest uncertain.ndjson --batch-size 20\n" + pretty(capture.crash)},
    {name: "Recover", status: "REPLAYED", title: "Reload the checkpoint and log",
     description: "On restart, the engine loads the checkpoint and replays the durable records written after it.",
     metric: capture.recovery.unique_events, unit: "unique events after restart",
     log: "$ campaign-ledger --dir demo-data stats\n" + pretty(capture.recovery)},
    {name: "Retry", status: "DEDUPLICATED", title: "Send the uncertain input again",
     description: "The engine skips previously recorded IDs and accepts the remaining valid events. Conflicting and invalid rows are reported separately.",
     metric: capture.retry.duplicate, unit: "duplicate records skipped",
     log: "$ campaign-ledger --dir demo-data ingest uncertain.ndjson --batch-size 20\n" + pretty(capture.retry)},
    {name: "Verify", status: matches === capture.windows.length ? "MATCHED" : "DIFFERENCE FOUND",
     title: "Compare every query against DuckDB", description: "The checks also cover a duplicate-only retry and crashes on both sides of checkpoint publication.",
     metric: matches + " / " + capture.windows.length, unit: "campaign windows matched",
     log: "$ campaign-ledger --dir demo-data stats\n" + pretty(capture.final)}
  ];

  let current = 0;
  let timer = null;
  const controls = stages.map((stage, index) => {
    const control = document.createElement("button");
    control.type = "button";
    control.textContent = stage.name;
    control.addEventListener("click", () => { stop(); show(index); });
    byId("steps").append(control);
    return control;
  });

  function stop() {
    if (timer !== null) clearInterval(timer);
    timer = null;
    byId("auto").textContent = "Auto-play";
    byId("auto").setAttribute("aria-pressed", "false");
  }

  function show(index) {
    current = index;
    const stage = stages[index];
    controls.forEach((control, position) => control.setAttribute("aria-pressed", String(position === index)));
    byId("step-status").textContent = stage.status;
    byId("step-status").classList.toggle("warn", Boolean(stage.warning));
    byId("step-title").textContent = stage.title;
    byId("step-copy").textContent = stage.description;
    byId("step-metric").textContent = typeof stage.metric === "number" ? number.format(stage.metric) : stage.metric;
    byId("step-unit").textContent = stage.unit;
    byId("terminal").textContent = stage.log;
    byId("next").textContent = index === stages.length - 1 ? "Compare counts" : "Next step";
  }

  byId("restart").addEventListener("click", () => { stop(); show(0); });
  byId("next").addEventListener("click", () => {
    stop();
    if (current < stages.length - 1) show(current + 1);
    else {
      window.location.hash = "verify";
      byId("campaign").focus({preventScroll: true});
    }
  });
  byId("auto").setAttribute("aria-pressed", "false");
  byId("auto").addEventListener("click", () => {
    if (timer !== null) { stop(); return; }
    if (current === stages.length - 1) show(0);
    byId("auto").textContent = "Pause";
    byId("auto").setAttribute("aria-pressed", "true");
    timer = setInterval(() => {
      show(current + 1);
      if (current === stages.length - 1) stop();
    }, 2300);
  });
  show(0);

  const campaign = byId("campaign");
  const range = byId("range");
  for (const name of new Set(capture.windows.map(row => row.request[0]))) {
    campaign.add(new Option(name === "missing" ? "Missing campaign" : name, name));
  }
  campaign.value = "campaign-0";
  const windowOptions = {
    "0,3600000": "0–60 minutes",
    "3600000,10800000": "60–180 minutes",
    "10800000,21600000": "180–360 minutes",
    "0,21600000": "Full 360 minutes"
  };

  function renderWindows(preferred) {
    range.replaceChildren();
    for (const row of capture.windows.filter(item => item.request[0] === campaign.value)) {
      const value = row.request.slice(1).join(",");
      range.add(new Option(windowOptions[value], value));
    }
    if ([...range.options].some(option => option.value === preferred)) range.value = preferred;
    renderComparison();
  }

  function renderComparison() {
    const row = capture.windows.find(item => item.request[0] === campaign.value && item.request.slice(1).join(",") === range.value);
    const table = byId("comparison");
    table.replaceChildren();
    let equal = true;
    const metrics = [["impressions", "Impressions"], ["clicks", "Clicks"], ["conversions", "Conversions"], ["ctr", "Click-through rate"]];
    for (const [key, title] of metrics) {
      const values = [row.engine[key], row.duckdb[key]];
      equal &&= values[0] === values[1];
      const tr = document.createElement("tr");
      const name = document.createElement("th");
      name.scope = "row";
      name.textContent = title;
      tr.append(name);
      for (const value of values) {
        const cell = document.createElement("td");
        cell.textContent = value === null ? "—" : key === "ctr" ? percent.format(value) : number.format(value);
        tr.append(cell);
      }
      table.append(tr);
    }
    byId("comparison-status").textContent = equal ? "EXACT MATCH" : "DIFFERENCE";
    byId("comparison-status").classList.toggle("warn", !equal);
  }

  campaign.addEventListener("change", () => renderWindows(range.value));
  range.addEventListener("change", renderComparison);
  byId("agreement").textContent = matches + " of " + capture.windows.length + " recorded windows matched";
  renderWindows("0,21600000");

  const workloads = Object.keys(capture.benchmark.metadata.settings);
  const sizes = workloads.map(size => {
    const button = document.createElement("button");
    button.className = "quiet";
    button.type = "button";
    button.textContent = size[0].toUpperCase() + size.slice(1);
    button.addEventListener("click", () => renderBenchmark(size));
    byId("sizes").append(button);
    return button;
  });

  function renderBenchmark(size) {
    const inputs = capture.benchmark.metadata.settings[size];
    const {baseline, optimized} = capture.benchmark.median[size];
    byId("benchmark-details").textContent = number.format(inputs.events) + " inputs · " +
      number.format(inputs.queries) + " queries per run · median of three runs";
    byId("speed").textContent = (baseline.query_p95_ns / optimized.query_p95_ns).toFixed(2) + "×";
    sizes.forEach((button, index) => button.setAttribute("aria-pressed", String(workloads[index] === size)));
    const bars = byId("bars");
    bars.replaceChildren();
    for (const [title, sample] of [["Full bucket scan", baseline], ["Ordered range seek", optimized]]) {
      const row = document.createElement("div");
      row.className = "bar-row";
      const label = document.createElement("div");
      label.className = "bar-label";
      for (const value of [title, (sample.query_p95_ns / 1000).toFixed(2) + " µs"]) {
        const item = document.createElement("span");
        item.textContent = value;
        label.append(item);
      }
      const track = document.createElement("div");
      track.className = "track";
      track.setAttribute("aria-hidden", "true");
      const bar = document.createElement("span");
      bar.style.width = 100 * sample.query_p95_ns / Math.max(baseline.query_p95_ns, optimized.query_p95_ns) + "%";
      track.append(bar);
      row.append(label, track);
      bars.append(row);
    }
  }
  renderBenchmark("large");
}
