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
const status = document.getElementById("status");
const error = document.getElementById("error");
const summary = document.getElementById("summary");
const description = document.getElementById("description");
const message = document.getElementById("result-message");
const experiment = document.getElementById("experiment");
const resultLimit = document.getElementById("result-limit");
const emptyResult = document.getElementById("empty-result");
const tableContainer = document.getElementById("table-container");
const tableHead = document.getElementById("table-head");
const tableBody = document.getElementById("table-body");
const limitations = document.getElementById("limitations");
const titles = {
  experiments: "Experiment configurations",
  coverage: "Source file coverage",
  components: "Component capabilities",
  queue: "Recorded queue values",
  completion: "Arrival and completion counts",
  issues: "Source data issues"
};
const columnLabels = {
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
  [error, summary, resultLimit, emptyResult, tableContainer, limitations,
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

function renderTable(rows, title) {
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
  document.getElementById("table-caption").textContent = `${title}: ${rows.length} result${rows.length === 1 ? "" : "s"}`;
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
    answerSource.textContent = data.answer_rows < data.rows.length
      ? `Gemini explanation based on the first ${data.answer_rows} of ${data.rows.length} returned rows. Check the table and limitations below.`
      : `Gemini explanation based on ${data.answer_rows} returned rows. Check the table and limitations below.`;
    answerSource.hidden = false;
  } else if (!data.operation || data.rows.length === 0) {
    answerStatus.textContent = data.message || "No matching records were found.";
  } else {
    answerStatus.textContent = data.answer_status === "not_configured"
      ? "Gemini answers are not enabled. Database results are shown below."
      : "A Gemini answer is unavailable right now. Database results are shown below.";
  }
}

function renderResult(data) {
  if (!data || !Array.isArray(data.rows) || !data.rows.every(row => row && typeof row === "object" && !Array.isArray(row))) {
    throw new Error("The server returned an unexpected result. Please try again.");
  }
  renderAnswer(data);
  const title = titles[data.operation] || "Question not supported";
  document.getElementById("result-title").textContent = title;
  description.textContent = data.description || "";
  description.hidden = !data.description;
  message.textContent = data.message || "";
  experiment.textContent = data.operation === "components"
    ? "Scope: shared component capabilities across experiments"
    : data.experiment_filter ? `Experiment: ${data.experiment_filter}` : "Scope: all experiments";
  experiment.hidden = !data.operation;
  if (data.rows.length === 200) {
    resultLimit.textContent = "This response reached the 200-row limit. Additional rows may exist."
      + (data.experiment_filter ? "" : " Select one experiment to narrow the results.");
    resultLimit.hidden = false;
  }
  summary.hidden = false;
  document.getElementById("limitations-text").textContent = data.limitations || "";
  limitations.hidden = !data.limitations;
  if (!data.operation) {
    status.textContent = "This question cannot be answered with the available queries.";
  } else if (data.rows.length === 0) {
    status.textContent = "No results.";
    emptyResult.hidden = false;
  } else {
    status.textContent = `${data.rows.length} result${data.rows.length === 1 ? "" : "s"} returned.`;
    renderTable(data.rows, title);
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
  status.textContent = "Loading results…";
  answerStatus.textContent = "Checking the database and preparing an answer…";
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 65000);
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
    answerStatus.textContent = "The answer could not be loaded. See the error below and try again.";
    status.textContent = "The question could not be completed.";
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

form.addEventListener("submit", ask);
question.addEventListener("input", () => question.setCustomValidity(""));
for (const button of examples) {
  button.addEventListener("click", () => {
    question.value = button.dataset.question;
    question.setCustomValidity("");
    form.requestSubmit();
  });
}
loadExperiments();
