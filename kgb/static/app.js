const state = {
  network: null,
  graph: { nodes: [], edges: [] },
};

const $ = (id) => document.getElementById(id);

async function postJson(url, body) {
  const response = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "Request failed");
  return data;
}

async function ask() {
  setStatus("Translating question into Cypher...");
  try {
    const data = await postJson("/api/ask", { question: $("question").value });
    $("cypher").value = data.cypher;
    render(data);
    setStatus(data.explanation || "Query complete.");
  } catch (error) {
    setStatus(error.message, true);
  }
}

async function runCypher() {
  setStatus("Running edited Cypher...");
  try {
    const data = await postJson("/api/cypher", { cypher: $("cypher").value });
    render(data);
    setStatus("Query complete.");
  } catch (error) {
    setStatus(error.message, true);
  }
}

async function search() {
  const params = new URLSearchParams({ q: $("search").value, entity_type: $("typeFilter").value });
  setStatus("Filtering graph...");
  try {
    const response = await fetch(`/api/search?${params}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "Search failed");
    render(data);
    setStatus("Filter complete.");
  } catch (error) {
    setStatus(error.message, true);
  }
}

function render(data) {
  state.graph = data.graph || { nodes: [], edges: [] };
  renderGraph(state.graph);
  renderTable(data.rows || []);
}

function renderGraph(graph) {
  const container = $("graph");
  const nodes = new vis.DataSet(
    graph.nodes.map((node) => ({
      ...node,
      color: colorForType(node.type),
      font: { face: "Georgia", size: 16, color: "#17211a" },
      shape: "dot",
      size: 18,
    }))
  );
  const edges = new vis.DataSet(graph.edges);
  state.network = new vis.Network(container, { nodes, edges }, {
    physics: { stabilization: true, barnesHut: { gravitationalConstant: -4200, springLength: 160 } },
    interaction: { hover: true },
    edges: { color: "#6d7a68", font: { align: "middle" }, smooth: true },
  });
  state.network.on("click", (params) => {
    if (!params.nodes.length) return;
    const node = graph.nodes.find((candidate) => candidate.id === params.nodes[0]);
    renderEvidence(node);
  });
}

function renderEvidence(node) {
  if (!node) return;
  const sources = (node.source_pdfs || []).map((source) => `<strong>${escapeHtml(source)}</strong>`).join(", ");
  const quotes = (node.evidence_quotes || []).slice(0, 30).map((quote) => `<div class="quote">${escapeHtml(quote)}</div>`).join("");
  $("evidence").innerHTML = `<h3>${escapeHtml(node.label)}</h3><p>${escapeHtml(node.type || "")}</p><p>${sources}</p>${quotes || "No evidence quotes stored for this node yet."}`;
}

function renderTable(rows) {
  if (!rows.length) {
    $("table").innerHTML = "<p>No rows returned. Try broadening the query.</p>";
    return;
  }
  const columns = Array.from(rows.reduce((set, row) => {
    Object.keys(row).forEach((key) => set.add(key));
    return set;
  }, new Set()));
  const header = columns.map((column) => `<th>${escapeHtml(column)}</th>`).join("");
  const body = rows.map((row) => `<tr>${columns.map((column) => `<td>${escapeHtml(JSON.stringify(row[column], null, 2))}</td>`).join("")}</tr>`).join("");
  $("table").innerHTML = `<table><thead><tr>${header}</tr></thead><tbody>${body}</tbody></table>`;
}

function colorForType(type) {
  return {
    PERSON: "#d68f5f",
    ORG: "#92b6c4",
    CONCEPT: "#8ca66d",
    PAPER: "#e6c879",
    METHOD: "#c78686",
    DATASET: "#9a8fc2",
  }[type] || "#b8c2a1";
}

function setStatus(message, isError = false) {
  $("status").textContent = message;
  $("status").style.color = isError ? "#9d2b22" : "#516b3f";
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (char) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#039;",
  }[char]));
}

$("askBtn").addEventListener("click", ask);
$("runCypherBtn").addEventListener("click", runCypher);
$("searchBtn").addEventListener("click", search);
$("question").addEventListener("keydown", (event) => {
  if (event.key === "Enter") ask();
});
