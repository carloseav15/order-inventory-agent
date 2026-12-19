// Sends the question to /ask and shows the answer, its records and the agent's steps.
// Text is always inserted as text, never as HTML, because the model wrote it.

const form = document.querySelector("#ask-form");
const input = document.querySelector("#question");
const statusLine = document.querySelector("#status");
const result = document.querySelector("#result");
const examples = document.querySelectorAll(".examples button");

const ID_PATTERN = /\b[A-Z]{2,3}-\d+\b/g;
const TOOL_NAMES = { search_orders: "Searched orders", check_inventory: "Checked stock" };

form.addEventListener("submit", (event) => {
  event.preventDefault();
  ask(input.value.trim());
});

for (const example of examples) {
  example.addEventListener("click", () => {
    input.value = example.textContent;
    form.requestSubmit();
  });
}

async function ask(question) {
  setBusy(true);
  result.hidden = true;
  showStatus("Looking it up…");
  try {
    const response = await fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    const body = await response.json();
    if (!response.ok) {
      // Validation errors arrive as a list, all other errors as a sentence.
      const message = typeof body.detail === "string" ? body.detail : null;
      showStatus(message ?? "Please write a question between 3 and 500 characters.", true);
      return;
    }
    showStatus("");
    showResult(question, body);
  } catch {
    showStatus("Could not reach the server. Check that it is running and try again.", true);
  } finally {
    setBusy(false);
  }
}

function setBusy(busy) {
  for (const button of [form.querySelector("button"), ...examples]) button.disabled = busy;
}

function showStatus(message, isError = false) {
  statusLine.textContent = message;
  statusLine.classList.toggle("error", isError);
}

function showResult(question, { answer, sources, tool_calls: calls }) {
  document.querySelector("#asked").textContent = question;

  const orders = sources.filter((record) => "order_id" in record);
  const stock = sources.filter((record) => !("order_id" in record));
  const tables = [];
  if (orders.length) tables.push(ordersTable(orders));
  if (stock.length) tables.push(stockTable(stock));
  document.querySelector("#sources").replaceChildren(...tables);
  document.querySelector("#sources-section").hidden = tables.length === 0;

  document.querySelector("#steps").replaceChildren(...calls.map(describeStep));
  document.querySelector("#steps-section").hidden = calls.length === 0;

  const knownIds = new Set(sources.flatMap(idsIn));
  document.querySelector("#answer").replaceChildren(...formatAnswer(answer, knownIds));
  result.hidden = false;
}

// The model uses **bold** and "- " lists. Bold is converted; lists read well as plain lines.
function formatAnswer(answer, knownIds) {
  return answer.split("**").map((text, index) => {
    const part = element(index % 2 ? "strong" : "span");
    let position = 0;
    for (const match of text.matchAll(ID_PATTERN)) {
      part.append(text.slice(position, match.index));
      part.append(knownIds.has(match[0]) ? idButton(match[0]) : match[0]);
      position = match.index + match[0].length;
    }
    part.append(text.slice(position));
    return part;
  });
}

function idButton(id) {
  const button = element("button", id, "id");
  button.type = "button";
  button.title = `Show the record for ${id}`;
  button.addEventListener("click", () => {
    const rows = [...document.querySelectorAll("#sources tbody tr")];
    for (const row of rows) row.classList.toggle("marked", row.dataset.ids.split(" ").includes(id));
    const first = rows.find((row) => row.classList.contains("marked"));
    first?.scrollIntoView({ block: "nearest" });
  });
  return button;
}

function idsIn(record) {
  return record.order_id
    ? [record.order_id, ...record.items.map((item) => item.sku)]
    : [record.sku];
}

function ordersTable(orders) {
  return table(
    ["Order", "Customer", "Status", "Promised", "Products", "Can ship from"],
    orders.map((order) => ({
      ids: idsIn(order),
      cells: [
        element("th", order.order_id, "id"),
        element("td", order.customer),
        element(
          "td",
          order.delay_reason ? `${order.status}: ${order.delay_reason.toLowerCase()}` : order.status,
          order.status === "delayed" ? "alert" : "",
        ),
        element("td", order.promised_on, "date"),
        element("td", order.items.map((item) => `${item.quantity} × ${item.product}`).join(", ")),
        element("td", order.can_ship_from ? order.can_ship_from.join(", ") || "None" : "–"),
      ],
    })),
  );
}

function stockTable(stock) {
  return table(
    ["SKU", "Product", "Warehouse", "On hand", "Reserved", "Available", "Reorder at"],
    stock.map((item) => ({
      ids: idsIn(item),
      cells: [
        element("th", item.sku, "id"),
        element("td", item.product),
        element("td", item.warehouse),
        element("td", item.on_hand, "number"),
        element("td", item.reserved, "number"),
        element(
          "td",
          item.low_stock ? `${item.available} (low)` : item.available,
          item.low_stock ? "number alert" : "number",
        ),
        element("td", item.reorder_point, "number"),
      ],
    })),
    3,
  );
}

function table(headings, rows, firstNumberColumn = Infinity) {
  const head = element("tr");
  headings.forEach((text, index) => {
    const cell = element("th", text, index >= firstNumberColumn ? "number" : "");
    cell.scope = "col";
    head.append(cell);
  });
  const body = element("tbody");
  for (const { ids, cells } of rows) {
    const row = element("tr");
    row.dataset.ids = ids.join(" ");
    cells[0].scope = "row";
    row.append(...cells);
    body.append(row);
  }
  const thead = element("thead");
  thead.append(head);
  const grid = element("table");
  grid.append(thead, body);
  const wrapper = element("div", "", "table-scroll");
  wrapper.append(grid);
  return wrapper;
}

function describeStep(call) {
  const name = TOOL_NAMES[call.tool] ?? call.tool;
  if (call.error) return element("li", `${name}: the request was not valid, so it was rejected`);
  const filters = Object.entries(JSON.parse(call.arguments || "{}"))
    .filter(([, value]) => value !== "" && value !== null)
    .map(([key, value]) => `${key.replaceAll("_", " ")} = ${value}`);
  const matches = call.matches === 1 ? "1 match" : `${call.matches} matches`;
  return element("li", `${name} (${filters.join(", ") || "no filters"}): ${matches}`);
}

function element(tag, text = "", className = "") {
  const node = document.createElement(tag);
  node.textContent = text;
  if (className) node.className = className;
  return node;
}
