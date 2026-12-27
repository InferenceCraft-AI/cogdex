/* Cogdex browser client. Plain ES modules-free JS so it can be served as-is. */

const TOKEN_KEY = "cogdex.token";

const $ = (id) => document.getElementById(id);
const el = (tag, className, text) => {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
};

/* ---------------- token ---------------- */

function readTokenFromHash() {
  // `cogdex serve` prints a URL carrying the token in the fragment. Fragments are
  // never sent to a server, so this hands the browser the token without widening
  // what the API itself exposes.
  const match = /token=([^&]+)/.exec(window.location.hash);
  if (!match) return null;
  const token = decodeURIComponent(match[1]);
  history.replaceState(null, "", window.location.pathname);
  return token;
}

let token = readTokenFromHash() || localStorage.getItem(TOKEN_KEY) || "";
if (token) localStorage.setItem(TOKEN_KEY, token);

function promptForToken() {
  const dialog = $("token-dialog");
  $("token-input").value = token;
  dialog.showModal();
  $("token-form").addEventListener(
    "submit",
    () => {
      token = $("token-input").value.trim();
      localStorage.setItem(TOKEN_KEY, token);
      refreshAll();
    },
    { once: true },
  );
}

/* ---------------- http ---------------- */

class ApiError extends Error {
  constructor(message, status) {
    super(message);
    this.status = status;
  }
}

async function api(path, { method = "GET", body } = {}) {
  const response = await fetch(path, {
    method,
    headers: {
      "Content-Type": "application/json",
      Authorization: `Bearer ${token}`,
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });

  if (!response.ok) {
    let detail = response.statusText;
    try {
      const payload = await response.json();
      if (payload.detail) detail = payload.detail;
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(detail, response.status);
  }
  return response.status === 204 ? null : response.json();
}

let toastTimer;
function toast(message, kind = "ok") {
  const node = $("toast");
  node.textContent = message;
  node.dataset.kind = kind;
  node.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (node.hidden = true), 3600);
}

function handle(error) {
  if (error instanceof ApiError && (error.status === 401 || error.status === 403)) {
    promptForToken();
    return;
  }
  toast(error.message || "Request failed", "bad");
}

/* ---------------- navigation ---------------- */

const TITLES = { chat: "Chat", memory: "Memory & Index", setup: "Setup" };

function show(view) {
  document.querySelectorAll(".nav-item").forEach((b) => b.classList.toggle("active", b.dataset.view === view));
  document.querySelectorAll(".view").forEach((v) => v.classList.toggle("active", v.id === `view-${view}`));
  $("view-title").textContent = TITLES[view];
  location.hash = view === "chat" ? "" : view;
  syncNewChatButton();

  if (view === "memory") loadMemory();
  if (view === "setup") loadSetup();
}

document.querySelectorAll(".nav-item").forEach((button) =>
  button.addEventListener("click", () => show(button.dataset.view)),
);

document.querySelectorAll(".tab").forEach((tab) =>
  tab.addEventListener("click", () => {
    document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("active", t === tab));
    document
      .querySelectorAll(".tab-panel")
      .forEach((p) => p.classList.toggle("active", p.id === `tab-${tab.dataset.tab}`));
  }),
);

/* ---------------- chat ---------------- */

const thread = $("thread");
/** Prior turns sent with each /ask so follow-ups keep context. */
let chatHistory = [];

function scrollThread() {
  thread.scrollTop = thread.scrollHeight;
}

function syncNewChatButton() {
  const onChat = document.querySelector(".view.active")?.id === "view-chat";
  $("new-chat-btn").hidden = !onChat || chatHistory.length === 0;
}

function resetChat() {
  chatHistory = [];
  thread.querySelectorAll(".msg").forEach((node) => node.remove());
  syncNewChatButton();
  $("question").focus();
}

function addUserMessage(text) {
  const row = el("div", "msg user");
  row.append(el("div", "bubble", text));
  thread.append(row);
  scrollThread();
}

function addAgentMessage() {
  const row = el("div", "msg agent");
  row.append(el("div", "avatar", "C"));

  const answer = el("div", "answer");
  const typing = el("div", "typing");
  typing.append(el("i"), el("i"), el("i"));
  answer.append(typing);
  row.append(answer);
  thread.append(row);
  scrollThread();

  return {
    resolve(result) {
      answer.replaceChildren(el("p", null, result.answer));
      if (result.citations?.length) {
        const cites = el("div", "cites");
        result.citations.forEach((name) => {
          const chip = el("button", "cite");
          chip.type = "button";
          chip.append(document.createTextNode(name));
          const count = (result.sources || []).filter((s) => (s.source_path || "").endsWith(name)).length;
          if (count) chip.append(el("b", null, `${count}`));
          chip.addEventListener("click", () => toggleSnippets(answer, result, name));
          cites.append(chip);
        });
        answer.append(cites);
      }
      scrollThread();
    },
    reject(message) {
      answer.classList.add("error");
      answer.replaceChildren(el("p", null, message));
      scrollThread();
    },
  };
}

function toggleSnippets(answer, result, name) {
  const existing = answer.querySelector(".snippets");
  if (existing && existing.dataset.name === name) {
    existing.remove();
    return;
  }
  existing?.remove();

  const text = (result.sources || [])
    .filter((s) => (s.source_path || "").endsWith(name))
    .map((s) => s.content)
    .join("\n\n---\n\n");

  const box = el("div", "snippets", text || "No retrieved text for this file.");
  box.dataset.name = name;
  answer.append(box);
  scrollThread();
}

$("ask-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const input = $("question");
  const question = input.value.trim();
  if (!question) return;

  input.value = "";
  $("send-btn").disabled = true;
  addUserMessage(question);
  const pending = addAgentMessage();

  try {
    const result = await api("/ask", {
      method: "POST",
      body: { question, history: chatHistory },
    });
    chatHistory.push({ role: "user", content: question });
    chatHistory.push({ role: "assistant", content: result.answer });
    syncNewChatButton();
    pending.resolve(result);
  } catch (error) {
    pending.reject(error.message || "Request failed");
    if (error instanceof ApiError && (error.status === 401 || error.status === 403)) promptForToken();
  } finally {
    $("send-btn").disabled = false;
    input.focus();
  }
});

$("new-chat-btn").addEventListener("click", () => {
  if (chatHistory.length && !confirm("Start a new chat? This clears the thread.")) return;
  resetChat();
});

/* ---------------- memory & index ---------------- */

function fileIcon() {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", "M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8Zm0 0v5h5");
  svg.append(path);
  return svg;
}

function emptyRow(columns, message) {
  const row = el("tr");
  const cell = el("td", "empty", message);
  cell.colSpan = columns;
  row.append(cell);
  return row;
}

async function loadDocuments() {
  const body = $("documents-body");
  try {
    const data = await api("/documents");
    body.replaceChildren();

    if (!data.documents.length) {
      body.append(emptyRow(4, "Nothing indexed yet. Ingest a file or folder above."));
      return;
    }

    data.documents.forEach((doc) => {
      const row = el("tr");

      const nameCell = el("td");
      const wrap = el("div", "file-cell");
      wrap.append(fileIcon(), el("span", null, doc.name));
      wrap.title = doc.path;
      nameCell.append(wrap);

      const chunks = el("td", "num", doc.chunks.toLocaleString());
      const when = el("td");
      when.append(el("span", "time", doc.indexed_at));

      const status = el("td", "right");
      status.append(el("span", "status-dot"));

      row.append(nameCell, chunks, when, status);
      body.append(row);
    });
  } catch (error) {
    body.replaceChildren(emptyRow(4, error.message));
    handle(error);
  }
}

async function loadFacts() {
  const body = $("facts-body");
  try {
    const data = await api("/facts");
    body.replaceChildren();

    if (!data.facts.length) {
      body.append(
        emptyRow(5, "Nothing remembered yet. These are included in every chat answer."),
      );
      return;
    }

    data.facts.forEach((fact) => {
      const row = el("tr");
      const action = el("td", "right");
      const remove = el("button", "link-btn", "Remove");
      remove.type = "button";
      remove.addEventListener("click", async () => {
        try {
          await api(`/facts/${fact.id}`, { method: "DELETE" });
          toast(`Forgot #${fact.id}`);
          refreshAll();
        } catch (error) {
          handle(error);
        }
      });
      action.append(remove);

      row.append(
        el("td", "num", `${fact.id}`),
        el("td", null, fact.subject),
        el("td", null, fact.predicate),
        el("td", null, fact.object),
        action,
      );
      body.append(row);
    });
  } catch (error) {
    body.replaceChildren(emptyRow(5, error.message));
    handle(error);
  }
}

function loadMemory() {
  loadDocuments();
  loadFacts();
}

async function withBusy(button, label, work) {
  const original = button.textContent;
  button.disabled = true;
  button.textContent = label;
  try {
    await work();
  } catch (error) {
    handle(error);
  } finally {
    button.disabled = false;
    button.textContent = original;
  }
}

$("ingest-btn").addEventListener("click", () => {
  const path = $("ingest-path").value.trim();
  if (!path) return toast("Enter a path to ingest", "bad");
  withBusy($("ingest-btn"), "Indexing…", async () => {
    const result = await api("/ingest", { method: "POST", body: { path } });
    toast(`Indexed ${result.chunks_indexed} chunk(s) from ${result.path}`);
    $("ingest-path").value = "";
    refreshAll();
  });
});

$("reindex-btn").addEventListener("click", () => {
  if (!confirm("Clear the index and re-read the sync folder? Facts are kept.")) return;
  withBusy($("reindex-btn"), "Rebuilding…", async () => {
    const result = await api("/reindex", { method: "POST", body: {} });
    toast(`Cleared ${result.documents_cleared}, indexed ${result.chunks_indexed} chunk(s)`);
    refreshAll();
  });
});

$("clear-index-btn").addEventListener("click", () => {
  if (!confirm("Delete every indexed document and chunk? Facts are kept.")) return;
  withBusy($("clear-index-btn"), "Clearing…", async () => {
    const result = await api("/index", { method: "DELETE" });
    toast(`Cleared ${result.deleted} document(s)`);
    refreshAll();
  });
});

$("remember-btn").addEventListener("click", () => {
  const subject = $("fact-subject").value.trim();
  const predicate = $("fact-predicate").value.trim();
  const object = $("fact-object").value.trim();
  if (!subject || !predicate || !object) {
    return toast("About, label, and value are all required", "bad");
  }

  withBusy($("remember-btn"), "Saving…", async () => {
    await api("/facts", { method: "POST", body: { subject, predicate, object } });
    ["fact-subject", "fact-predicate", "fact-object"].forEach((id) => ($(id).value = ""));
    toast("Remembered");
    refreshAll();
  });
});

$("forget-all-btn").addEventListener("click", () => {
  if (!confirm("Forget everything in Memory?")) return;
  withBusy($("forget-all-btn"), "Clearing…", async () => {
    const result = await api("/facts", { method: "DELETE" });
    toast(`Forgot ${result.deleted} item(s)`);
    refreshAll();
  });
});

/* ---------------- setup ---------------- */

function step(state, title, subtitle, tag) {
  const node = el("div", "step");
  node.dataset.state = state;
  node.append(el("div", "step-mark", state === "ok" ? "✓" : state === "bad" ? "!" : "•"));

  const body = el("div", "step-body");
  body.append(el("div", "step-title", title));
  if (subtitle) body.append(el("div", "step-sub", subtitle));
  node.append(body);

  if (tag) node.append(el("div", "step-tag", tag));
  return node;
}

async function loadSetup() {
  const steps = $("setup-steps");
  const kv = $("setup-kv");

  try {
    const status = await api("/setup/status");

    steps.replaceChildren(
      step(
        status.ollama_reachable ? "ok" : "bad",
        "Private engine",
        status.user_message || (status.ollama_reachable ? "Running on this Mac" : "Not ready yet"),
        status.ollama_reachable ? "Ready" : "Not ready",
      ),
      ...status.models.map((model) =>
        step(
          model.present ? "ok" : "bad",
          model.role === "chat" ? "Assistant" : "Document search",
          model.present
            ? "Ready"
            : status.ollama_reachable
              ? "Downloading — this can take a few minutes"
              : "Waiting…",
          model.present ? "Ready" : "Downloading",
        ),
      ),
      step(
        "ok",
        "Private library",
        status.documents
          ? `${status.documents} document(s) on this Mac`
          : "Empty — add files from Memory",
        "Ready",
      ),
    );

    kv.replaceChildren();
    [
      ["Files folder", status.sync_dir.replace(/^\/Users\/[^/]+/, "~")],
    ].forEach(([label, value]) => {
      kv.append(el("dt", null, label), el("dd", null, value));
    });

    applyStatus(status);
  } catch (error) {
    steps.replaceChildren(step("bad", "Cannot reach the Cogdex API", error.message, "Error"));
    kv.replaceChildren();
    handle(error);
  }
}

$("setup-refresh").addEventListener("click", () => {
  withBusy($("setup-refresh"), "Setting up…", async () => {
    try {
      await api("/setup/prepare", { method: "POST" });
    } catch (error) {
      handle(error);
    }
    await loadSetup();
  });
});

/* ---------------- shared status ---------------- */

function applyStatus(status) {
  $("side-docs").textContent = status.documents.toLocaleString();
  $("side-chunks").textContent = status.chunks.toLocaleString();
  $("side-facts").textContent = status.facts.toLocaleString();

  const ready = status.engine_ready || (status.ollama_reachable && status.models.every((m) => m.present));

  const badge = $("conn-badge");
  badge.textContent = ready ? "Ready" : status.ollama_reachable ? "Setting up" : "Offline";
  badge.dataset.state = ready ? "ok" : "bad";

  const pill = $("engine-pill");
  pill.dataset.state = ready ? "ok" : "bad";
  $("engine-text").textContent = ready
    ? "Secure local session"
    : status.user_message || "Setting up on this Mac…";

  $("sync-chip").textContent = status.sync_dir.replace(/^\/Users\/[^/]+/, "~");
  $("model-chip").textContent = "On this Mac";
  $("sync-sub").textContent = `${status.documents} document(s) indexed`;
}

async function refreshAll() {
  const button = $("refresh-btn");
  button.classList.add("spinning");
  try {
    applyStatus(await api("/setup/status"));
    const active = document.querySelector(".view.active");
    if (active?.id === "view-memory") loadMemory();
    if (active?.id === "view-setup") loadSetup();
  } catch (error) {
    handle(error);
  } finally {
    button.classList.remove("spinning");
  }
}

$("refresh-btn").addEventListener("click", refreshAll);

/* ---------------- boot ---------------- */

show(["memory", "setup"].includes(location.hash.slice(1)) ? location.hash.slice(1) : "chat");
if (!token) {
  promptForToken();
} else {
  refreshAll();
}
$("question").focus();
