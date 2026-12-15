const loadState = document.querySelector("#load-state");
const workbench = document.querySelector("#workbench");
const stepNav = document.querySelector("#steps");
const previous = document.querySelector("#previous");
const next = document.querySelector("#next");
const number = new Intl.NumberFormat("en-US", {maximumFractionDigits: 2});
const comparison = document.querySelector("#replay-comparison");
const stepStats = document.querySelector("#step-stats");

function formatValue(value) {
  return typeof value === "number" ? number.format(value) : value;
}

function showCapture(capture) {
  if (capture.schema !== 1 || capture.mode !== "recorded_http" || !Array.isArray(capture.window)) {
    throw new Error("Incompatible recording format");
  }
  const [campaign, start, end] = capture.window;
  const path = "/v1/campaigns/" + encodeURIComponent(campaign) + "/metrics?start_ms=" + start + "&end_ms=" + end;
  const query = {request: "GET " + path};
  function metrics(counts) {
    return [
      [counts.impressions, "Impressions"], [counts.clicks, "Clicks"],
      [counts.conversions, "Conversions"], [counts.ctr === null ? "—" : number.format(counts.ctr * 100) + "%", "CTR"]
    ];
  }
  const matched = ["impressions", "clicks", "conversions", "ctr"].every(
    key => capture.recovered[key] === capture.after[key] && capture.after[key] === capture.duckdb[key]);
  const columnMetrics = [capture.recovered, capture.after, capture.duckdb].map(metrics);
  comparison.tBodies[0].replaceChildren(...columnMetrics[0].map(([, name], index) => {
    const row = document.createElement("tr");
    const label = document.createElement("th");
    label.scope = "row";
    label.textContent = name;
    row.append(label);
    for (const column of columnMetrics) {
      const cell = document.createElement("td");
      cell.textContent = formatValue(column[index][0]);
      row.append(cell);
    }
    return row;
  }));
  const steps = [
    ["starter", "Starter write", "The starter write received a receipt.", "The service acknowledges the first event. This is the campaign view before the interrupted batch.", metrics(capture.before), {...query, response: capture.before, ingest_receipt: capture.initial_receipt}],
    ["failure", "Crash", "No receipt received.", "The harness kills the server after it syncs the write-ahead log and before it can respond. The client cannot tell whether the batch committed.", [[capture.crash.signal, "Process signal"], ["Uncertain", "Client outcome"]], {request: "POST /v1/events", observation: capture.crash}],
    ["recovery", "Recovery", "The campaign counts recover.", "The restarted service replays the synced records. This query comes before the client retries.", metrics(capture.recovered), {...query, response: capture.recovered}],
    ["retry", "Retry", "The same events contribute zero new counts.", "The client sends the original batch. Every event comes back as a duplicate, and the campaign totals stay the same.", [[capture.retry.duplicate, "Duplicates"], [capture.retry.accepted, "New events"]], {request: "POST /v1/events", retry_receipt: capture.retry, query_after_retry: capture.after}],
    ["verification", "Verification", matched ? "The counts match DuckDB." : "Verification mismatch.", "DuckDB independently aggregates the synthetic input for " + campaign + " in UTC milliseconds [" + start + ", " + end + "). CTR is clicks divided by impressions and is unavailable when impressions are zero.", [], {...query, recovered: capture.recovered, after_retry: capture.after, duckdb: capture.duckdb, matched}]
  ];
  steps.forEach(([id, label], index) => {
    const link = document.createElement("a");
    link.href = "#replay-" + id;
    link.textContent = String(index + 1).padStart(2, "0") + " · " + label;
    link.addEventListener("click", event => {
      event.preventDefault();
      show(index, true);
    });
    stepNav.append(link);
  });
  let current = 0;
  function show(index, updateUrl = false) {
    current = index;
    const [id, label, title, description, stats, receipt] = steps[index];
    if (updateUrl && location.hash !== "#replay-" + id) history.pushState(null, "", "#replay-" + id);
    Array.from(stepNav.children).forEach((link, i) => {
      if (i === index) link.setAttribute("aria-current", "step");
      else link.removeAttribute("aria-current");
    });
    document.querySelector("#step-label").textContent = label;
    document.querySelector("#step-title").textContent = title;
    document.querySelector("#step-description").textContent = description;
    document.querySelector("#step-count").textContent = (index + 1) + " / " + steps.length;
    document.querySelector("#announcement").textContent = "Step " + (index + 1) + ". " + title;
    document.querySelector("#receipt").textContent = JSON.stringify(receipt, null, 2);
    const cards = stats.map(([value, name]) => {
      const card = document.createElement("div");
      card.className = "stat";
      const total = document.createElement("strong");
      total.textContent = formatValue(value);
      const labelText = document.createElement("small");
      labelText.textContent = name;
      card.append(total, labelText);
      return card;
    });
    stepStats.replaceChildren(...cards);
    stepStats.hidden = id === "verification";
    comparison.hidden = id !== "verification";
    previous.disabled = index === 0;
    next.disabled = index === steps.length - 1;
  }
  const position = () => steps.findIndex(([id]) => location.hash === "#replay-" + id);
  previous.addEventListener("click", () => show(current - 1, true));
  next.addEventListener("click", () => show(current + 1, true));
  window.addEventListener("hashchange", () => {
    if (position() !== -1) {
      show(position());
      document.querySelector("#replay").scrollIntoView();
    } else if (["", "#replay"].includes(location.hash)) {
      show(0);
    }
  });
  document.querySelector("#provenance").textContent = "Engine commit " + capture.revision +
    " · Recorded " + capture.captured_at_utc + " · Linux, GCC 14.2.0, CMake Release.";
  loadState.hidden = true;
  workbench.hidden = false;
  show(Math.max(position(), 0));
  if (position() !== -1) document.querySelector("#replay").scrollIntoView();
}

try {
  const response = await fetch("evidence/capture.json");
  if (!response.ok) throw new Error("Recording unavailable");
  showCapture(await response.json());
} catch {
  loadState.innerHTML = 'The replay is unavailable. <a href="evidence/capture.json">Open the recorded JSON</a> or reload the page.';
}
