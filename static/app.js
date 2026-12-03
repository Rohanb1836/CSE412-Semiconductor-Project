"use strict";

const form = document.getElementById("question-form");
const question = document.getElementById("question");
const experimentSelect = document.getElementById("experiment-select");
const experimentStatus = document.getElementById("experiment-status");
const askButton = document.getElementById("ask-button");
const examples = [...document.querySelectorAll("[data-question]")];
const answerSection = document.getElementById("answer-section");
const answerStatus = document.getElementById("answer-status");
const answerText = document.getElementById("answer-text");
const inference = document.getElementById("inference");
const answerSource = document.getElementById("answer-source");
const results = document.getElementById("results");
const error = document.getElementById("error");
const experiment = document.getElementById("experiment");
const emptyResult = document.getElementById("empty-result");
const tableContainer = document.getElementById("table-container");
const tableHead = document.getElementById("table-head");
const tableBody = document.getElementById("table-body");
const limitations = document.getElementById("limitations");
const columnLabels = {
  recorded_runs: "Recorded run folders",
  experiment_code: "Experiment", source_folder: "Run folder", mapping_status: "Configuration mapping",
  product_code: "Product code", product_name: "Product", input_quantity: "Configured wafers",
  quantity_unit: "Quantity unit", component_code: "Component", relative_path: "Source file",
  load_state: "Import status", loaded_records: "Imported records", source_record_count: "Source records",
  loaded_observations: "Imported observation cells", full_source_observation_count: "Source observation cells",
  has_complete_coverage: "Fully imported", type_name: "Component type", stage_number: "Stage",
  segment_name: "Process segment", step_number: "Step number", role_description: "Role",
  step_name: "Processing step", recorded_rows: "Recorded rows", max_queue: "Largest recorded queue",
  mean_queue: "Average recorded queue", stream: "Event stream", distinct_identifiers: "Distinct wafer identifiers",
  source_row_number: "Source row", issue_code: "Issue code", severity: "Severity",
  disposition: "Issue status", detail: "Details"
};
let busy = false;
let experimentsReady = false;

function setBusy(value) {
  busy = value;
  question.disabled = value;
  experimentSelect.disabled = value || !experimentsReady;
  askButton.disabled = value;
  askButton.textContent = value ? "Asking…" : "Ask";
  examples.forEach(button => { button.disabled = value; });
  results.setAttribute("aria-busy", String(value));
  answerSection.setAttribute("aria-busy", String(value));
}

function clearResults() {
  results.hidden = true;
  [error, emptyResult, tableContainer, limitations,
    answerText, inference, answerSource].forEach(element => { element.hidden = true; });
  tableHead.replaceChildren();
  tableBody.replaceChildren();
}

function cellText(value, key) {
  if (value === null || value === undefined) return "Not recorded";
  if (key === "stream" && value === "ariv") return "Arrivals";
  if (key === "stream" && value === "solved") return "Completions";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function renderTable(rows, truncated) {
  const columns = [...new Set(rows.flatMap(row => Object.keys(row)))];
  const heading = document.createElement("tr");
  for (const key of columns) {
    const th = document.createElement("th");
    th.scope = "col";
    th.textContent = columnLabels[key] || key.replaceAll("_", " ").replace(/^./, letter => letter.toUpperCase());
    heading.append(th);
  }
  tableHead.append(heading);
  for (const row of rows) {
    const tr = document.createElement("tr");
    for (const key of columns) {
      const td = document.createElement("td");
      td.textContent = cellText(row[key], key);
      tr.append(td);
    }
    tableBody.append(tr);
  }
  const caption = document.getElementById("table-caption");
  caption.textContent = truncated ? `First ${rows.length} rows; more are available.` : `${rows.length} row${rows.length === 1 ? "" : "s"}`;
  caption.classList.toggle("notice", truncated);
  tableContainer.hidden = false;
}

function renderAnswer(data) {
  if (data.answer_status === "generated" && typeof data.answer === "string" && data.answer.trim()) {
    answerStatus.textContent = "";
    answerText.textContent = data.answer;
    answerText.hidden = false;
    if (typeof data.inference === "string" && data.inference.trim()) {
      document.getElementById("inference-text").textContent = data.inference;
      inference.hidden = false;
    }
    const provider = data.routing === "openai" ? "OpenAI" : "Gemini";
    answerSource.textContent = data.answer_kind === "general"
      ? "General explanation; no database query was run."
      : data.answer_kind === "clarification"
        ? "More information is needed before querying the database."
        : data.answer_rows < data.rows.length
          ? `${provider} used the first ${data.answer_rows} of the ${data.rows.length} table rows for this explanation.`
          : `${provider} explanation of the database results.`;
    if (!data.operation && data.limitations) answerSource.textContent += " " + data.limitations;
    answerSource.hidden = false;
  } else if (!data.operation || data.rows.length === 0) {
    answerStatus.textContent = data.message || "No matching records were found.";
  } else {
    answerStatus.textContent = data.answer_status === "not_configured"
      ? "The AI assistant is not configured. Database results are shown below."
      : "An AI answer is unavailable right now. Database results are shown below.";
  }
}

function renderResult(data) {
  if (!data || !Array.isArray(data.rows) || !data.rows.every(row => row && typeof row === "object" && !Array.isArray(row))) {
    throw new Error("The server returned an unexpected result. Please try again.");
  }
  renderAnswer(data);
  if (!data.operation) {
    results.hidden = true;
    return;
  }
  results.hidden = false;
  experiment.textContent = data.scope_description || (data.operation === "components"
    ? "Scope: shared component capabilities across experiments"
    : data.experiment_filter ? `Experiment: ${data.experiment_filter}` : "Scope: all experiments");
  experiment.hidden = !data.operation;
  const truncated = data.truncated === true || (data.truncated === undefined && data.rows.length === 200);
  document.getElementById("limitations-text").textContent = data.limitations || "";
  limitations.hidden = !data.limitations;
  if (data.rows.length === 0) {
    emptyResult.hidden = false;
  } else {
    renderTable(data.rows, truncated);
  }
}

async function ask(event) {
  event.preventDefault();
  if (busy) return;
  const text = question.value.trim();
  if (!text) {
    question.setCustomValidity("Enter a question.");
    question.reportValidity();
    return;
  }
  question.setCustomValidity("");
  clearResults();
  setBusy(true);
  answerStatus.textContent = "Preparing an answer…";
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 95000);
  try {
    const response = await fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: text, experiment: experimentSelect.value || null }),
      signal: controller.signal
    });
    if (!response.ok) {
      if (response.status === 422) throw new Error("Enter a question between 1 and 2,000 characters.");
      if (response.status === 400) {
        const problem = await response.json();
        throw new Error(typeof problem.detail === "string" ? problem.detail : "Check the question and selected experiment.");
      }
      if (response.status === 503) throw new Error("The data service is unavailable. Please try again shortly.");
      throw new Error("The request could not be completed. Please try again.");
    }
    renderResult(await response.json());
  } catch (failure) {
    clearResults();
    answerStatus.textContent = "";
    error.textContent = failure.name === "AbortError"
      ? "The request took too long. Please try again."
      : failure instanceof TypeError
        ? "Unable to reach the server. Check your connection and try again."
        : failure instanceof SyntaxError
          ? "The server returned an unexpected result. Please try again."
          : failure.message;
    error.hidden = false;
  } finally {
    window.clearTimeout(timeout);
    setBusy(false);
  }
}

async function loadExperiments() {
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 15000);
  try {
    const response = await fetch("/query/experiments", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
      signal: controller.signal
    });
    if (!response.ok) throw new Error("Experiment list unavailable");
    const data = await response.json();
    if (!Array.isArray(data.rows)) throw new Error("Unexpected experiment list");
    const configurations = new Map();
    for (const row of data.rows) {
      if (typeof row.experiment_code !== "string") throw new Error("Unexpected experiment code");
      if (!configurations.has(row.experiment_code)) configurations.set(row.experiment_code, new Map());
      configurations.get(row.experiment_code).set(row.product_code, row.input_quantity);
    }
    const codes = [...configurations.keys()].sort((a, b) => a.localeCompare(b, undefined, { numeric: true }));
    for (const code of codes) {
      const quantities = [...configurations.get(code)].sort(([a], [b]) => a.localeCompare(b));
      const label = `${code} (${quantities.map(([product, quantity]) => `${product}: ${quantity}`).join(", ")})`;
      experimentSelect.add(new Option(label, code));
    }
    experimentsReady = codes.length > 0;
    experimentStatus.textContent = codes.length
      ? `${codes.length} experiments available from the database.`
      : "No experiments are loaded in the database.";
  } catch {
    experimentStatus.textContent = "Unable to load the experiment list. You can still name an experiment in your question. Reload the page to try again.";
  } finally {
    window.clearTimeout(timeout);
    experimentSelect.disabled = busy || !experimentsReady;
  }
}

async function loadSummary() {
  const summaryStatus = document.getElementById("summary-status");
  try {
    const response = await fetch("/summary", { signal: AbortSignal.timeout(15000) });
    if (!response.ok) throw new Error("Dataset totals unavailable");
    const totals = await response.json();
    for (const key of ["experiments", "components", "runs"]) {
      if (!Number.isInteger(totals[key]) || totals[key] < 0) throw new Error("Unexpected dataset total");
    }
    for (const key of ["experiments", "components", "runs"]) {
      document.getElementById(`total-${key}`).textContent = totals[key].toLocaleString();
    }
    summaryStatus.textContent = "";
  } catch {
    summaryStatus.textContent = "Dataset totals are unavailable. You can still ask a question.";
  }
}

form.addEventListener("submit", ask);
question.addEventListener("input", () => question.setCustomValidity(""));
for (const button of examples) {
  button.addEventListener("click", () => {
    question.value = button.dataset.question;
    question.setCustomValidity("");
    question.focus();
    form.requestSubmit();
  });
}
loadExperiments();
loadSummary();
