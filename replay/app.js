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
  const starting = capture.initial.reduce((total, batch) => total + batch.accepted, 0);
  const duplicate = capture.retry.reduce((total, batch) => total + batch.duplicate, 0);
  const stages = [
    {name: "Ingest", status: "COMMITTED", title: "Send the initial events",
     description: "Two HTTP batches return success after their WAL writes are synced. The service then publishes a checkpoint.",
     metric: starting, unit: "accepted events",
     log: "POST /v1/events  (two batches)\n" + pretty(capture.initial)},
    {name: "Query", status: "PREVIOUS COMMIT", title: "Read while the next write is in flight",
     description: "The capture pauses the next write before its WAL sync. A real HTTP query returns the previous committed snapshot, which matches DuckDB for the initial input.",
     metric: capture.read_during_write.status, unit: "HTTP status during the pending write",
     log: "GET /v1/campaigns/campaign-0/metrics\n" + pretty(capture.read_during_write)},
    {name: "Crash", status: "PROCESS KILLED", warning: true, title: "Lose the HTTP response",
     description: "The service syncs the next batch, then the crash harness kills the process before the client receives a success response.",
     metric: capture.recovery.replayed, unit: "durable events after the checkpoint",
     log: "POST /v1/events  (response interrupted)\n" + pretty(capture.crash)},
    {name: "Recover", status: "REPLAYED", title: "Restart and replay the WAL",
     description: "The service loads its checkpoint, replays later durable frames, and begins serving requests again.",
     metric: capture.recovery.replayed, unit: "events replayed on startup",
     log: "Startup recovery log\n" + pretty(capture.recovery)},
    {name: "Retry", status: "DEDUPLICATED", title: "Resend the uncertain batch",
     description: "The original batch contributes no new accepted events on replay. A following batch accepts remaining rows and reports conflicts.",
     metric: duplicate, unit: "duplicate records skipped",
     log: "POST /v1/events  (retry and remaining input)\n" + pretty(capture.retry)},
    {name: "Verify", status: matches === capture.windows.length ? "MATCHED" : "DIFFERENCE FOUND",
     title: "Compare every window against DuckDB",
     description: "After five injected process kills, the C++ service and independent DuckDB reference return the same totals.",
     metric: matches + " / " + capture.windows.length, unit: "campaign windows matched",
     log: "GET /v1/campaigns/campaign-0/metrics\n" + pretty(capture.windows.find(row => row.request[0] === "campaign-0" && row.request[2] === 21600000 && row.request[1] === 0))}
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
    "0,60000": "0–1 minute",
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

  const workloads = ["Normal load", "Overload"];
  const sizes = workloads.map((name, index) => {
    const button = document.createElement("button");
    button.className = "quiet";
    button.type = "button";
    button.textContent = name;
    button.addEventListener("click", () => renderBenchmark(index));
    byId("sizes").append(button);
    return button;
  });

  function renderBenchmark(index) {
    const baseline = capture.benchmark.median["serial-normal"];
    const optimized = capture.benchmark.median["concurrent-normal"];
    const overloaded = capture.benchmark.median["concurrent-overload"];
    const variants = index === 0
      ? [["Serialized reads", baseline], ["Concurrent reads", optimized]]
      : [["Concurrent reads · normal", optimized], ["Concurrent reads · overload", overloaded]];
    byId("benchmark-details").textContent = index === 0
      ? "600 queries per run · three runs · 150 write batches per run"
      : "Median " + number.format(overloaded.write_status["429"]) + " of 150 write batches rejected with HTTP 429";
    byId("speed").textContent = index === 0 ? (baseline.query.p95_ms / optimized.query.p95_ms).toFixed(2) + "×"
      : number.format(overloaded.read_status["200"]) + " / 600";
    byId("speed").nextElementSibling.textContent = index === 0
      ? "baseline-to-concurrent p95 ratio" : "successful queries during overload";
    sizes.forEach((button, i) => button.setAttribute("aria-pressed", String(i === index)));
    const bars = byId("bars");
    bars.replaceChildren();
    for (const [title, sample] of variants) {
      const row = document.createElement("div");
      row.className = "bar-row";
      const label = document.createElement("div");
      label.className = "bar-label";
      for (const value of [title, sample.query.p95_ms.toFixed(2) + " ms"]) {
        const item = document.createElement("span");
        item.textContent = value;
        label.append(item);
      }
      const track = document.createElement("div");
      track.className = "track";
      track.setAttribute("aria-hidden", "true");
      const bar = document.createElement("span");
      bar.style.width = 100 * sample.query.p95_ms / Math.max(...variants.map(([, result]) => result.query.p95_ms)) + "%";
      track.append(bar);
      row.append(label, track);
      bars.append(row);
    }
  }
  renderBenchmark(0);
}
