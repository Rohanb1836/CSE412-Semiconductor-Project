"use strict";

const form = document.getElementById("question-form");
const question = document.getElementById("question");
const askButton = document.getElementById("ask-button");
const examples = [...document.querySelectorAll("[data-question]")];
const results = document.getElementById("results");
const status = document.getElementById("status");
const error = document.getElementById("error");
const summary = document.getElementById("summary");
const description = document.getElementById("description");
const message = document.getElementById("result-message");
const experiment = document.getElementById("experiment");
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
let busy = false;

function setBusy(value) {
  busy = value;
  question.disabled = value;
  askButton.disabled = value;
  askButton.textContent = value ? "Asking…" : "Ask";
  examples.forEach(button => { button.disabled = value; });
  results.setAttribute("aria-busy", String(value));
}

function clearResults() {
  [error, summary, emptyResult, tableContainer, limitations].forEach(element => { element.hidden = true; });
  tableHead.replaceChildren();
  tableBody.replaceChildren();
}

function cellText(value) {
  if (value === null || value === undefined) return "Not recorded";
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
    th.textContent = key.replaceAll("_", " ").replace(/^./, letter => letter.toUpperCase());
    heading.append(th);
  }
  tableHead.append(heading);
  for (const row of rows) {
    const tr = document.createElement("tr");
    for (const key of columns) {
      const td = document.createElement("td");
      td.textContent = cellText(row[key]);
      tr.append(td);
    }
    tableBody.append(tr);
  }
  document.getElementById("table-caption").textContent = `${title}: ${rows.length} result${rows.length === 1 ? "" : "s"}`;
  tableContainer.hidden = false;
}

function renderResult(data) {
  if (!data || !Array.isArray(data.rows) || !data.rows.every(row => row && typeof row === "object" && !Array.isArray(row))) {
    throw new Error("The server returned an unexpected result. Please try again.");
  }
  const title = titles[data.operation] || "Question not supported";
  document.getElementById("result-title").textContent = title;
  description.textContent = data.description || "";
  description.hidden = !data.description;
  message.textContent = data.message || "";
  experiment.textContent = data.experiment_filter ? `Experiment: ${data.experiment_filter}` : "";
  experiment.hidden = !data.experiment_filter;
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
  const controller = new AbortController();
  const timeout = window.setTimeout(() => controller.abort(), 45000);
  try {
    const response = await fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: text }),
      signal: controller.signal
    });
    if (!response.ok) {
      if (response.status === 422) throw new Error("Enter a question between 1 and 2,000 characters.");
      if (response.status === 503) throw new Error("The data service is unavailable. Please try again shortly.");
      throw new Error("The request could not be completed. Please try again.");
    }
    renderResult(await response.json());
  } catch (failure) {
    clearResults();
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

form.addEventListener("submit", ask);
question.addEventListener("input", () => question.setCustomValidity(""));
for (const button of examples) {
  button.addEventListener("click", () => {
    question.value = button.dataset.question;
    question.setCustomValidity("");
    form.requestSubmit();
  });
}
