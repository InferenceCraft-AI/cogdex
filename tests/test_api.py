import pytest
from fastapi.testclient import TestClient

import cogdex.api as api_module
from cogdex.inference.engine import InferenceEngine
from cogdex.memory.semantic import SemanticMemory

AUTH = {"Authorization": "Bearer test-token"}


@pytest.fixture()
def client(tmp_path, monkeypatch):
    settings = api_module.settings
    settings.data_dir = tmp_path
    settings.db_path = tmp_path / "api.db"
    settings.sync_dir = tmp_path / "sync"
    settings.models_dir = tmp_path / "models"
    settings.log_dir = tmp_path / "logs"
    settings.api_token = "test-token"
    settings.expiry_notifications = False
    # Tests drive the watcher directly; a live one would race them on the sync folder.
    settings.watch_sync_dir = False

    monkeypatch.setattr(
        SemanticMemory,
        "embed",
        lambda self, texts: [[0.1] * settings.embedding_dim for _ in texts],
    )
    monkeypatch.setattr(
        InferenceEngine,
        "generate",
        lambda self, prompt, **kwargs: "stub answer",
    )

    with TestClient(api_module.app) as test_client:
        yield test_client


def test_root_redirects_to_the_browser_app(client) -> None:
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 307
    assert response.headers["location"] == "/app/"


def test_app_is_served_without_a_token(client) -> None:
    """The page itself must load so it can prompt for the token it lacks."""
    response = client.get("/app/")
    assert response.status_code == 200
    assert "<title>Cogdex</title>" in response.text


def test_health_needs_no_auth(client) -> None:
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_ask_requires_token(client) -> None:
    assert client.post("/ask", json={"question": "hi"}).status_code == 401
    bad = client.post(
        "/ask",
        json={"question": "hi"},
        headers={"Authorization": "Bearer wrong"},
    )
    assert bad.status_code == 403


def test_ingest_then_ask(client, tmp_path) -> None:
    doc = tmp_path / "note.txt"
    doc.write_text("place of issue is Houston")

    ingested = client.post("/ingest", json={"path": str(doc)}, headers=AUTH)
    assert ingested.status_code == 200
    assert ingested.json()["chunks_indexed"] >= 1

    answered = client.post("/ask", json={"question": "place of issue"}, headers=AUTH)
    assert answered.status_code == 200
    body = answered.json()
    assert body["answer"] == "stub answer"
    assert body["sources"]


def test_ask_accepts_conversation_history(client, monkeypatch) -> None:
    captured: dict = {}

    def capture(self, question, **kwargs):
        captured["question"] = question
        captured["history"] = kwargs.get("history")
        return {
            "question": question,
            "answer": "warmer draft",
            "citations": [],
            "sources": [],
            "facts_used": [],
        }

    monkeypatch.setattr(api_module.Agent, "ask", capture)

    response = client.post(
        "/ask",
        json={
            "question": "change the tone",
            "history": [
                {"role": "user", "content": "compose an email"},
                {"role": "assistant", "content": "Subject: Warranty"},
            ],
        },
        headers=AUTH,
    )

    assert response.status_code == 200
    assert response.json()["answer"] == "warmer draft"
    assert captured["history"] == [
        {"role": "user", "content": "compose an email"},
        {"role": "assistant", "content": "Subject: Warranty"},
    ]


def _answer_with_citation(self, question, **_kwargs):
    return {
        "question": question,
        "answer": "Your member ID is W4815 16234.",
        "citations": ["Aetna_Insurance.pdf"],
        "sources": [
            {"content": "ID W4815 16234", "source_path": "/s/Aetna_Insurance.pdf", "chunk_index": 0},
            {"content": "Passport P2468135", "source_path": "/s/Dylan_Passport.pdf", "chunk_index": 0},
        ],
        "facts_used": [],
    }


def test_saved_chat_survives_and_keeps_only_cited_snippets(client, monkeypatch) -> None:
    monkeypatch.setattr(api_module.Agent, "ask", _answer_with_citation)

    client.post("/ask", json={"question": "insurance id", "save": True}, headers=AUTH)
    messages = client.get("/chat", headers=AUTH).json()["messages"]

    assert [(m["role"], m["content"]) for m in messages] == [
        ("user", "insurance id"),
        ("assistant", "Your member ID is W4815 16234."),
    ]
    assert messages[1]["citations"] == ["Aetna_Insurance.pdf"]
    assert [s["source_path"] for s in messages[1]["sources"]] == ["/s/Aetna_Insurance.pdf"]


def test_ask_without_save_leaves_the_chat_alone(client, monkeypatch) -> None:
    """The CLI and browser app keep their own threads."""
    monkeypatch.setattr(api_module.Agent, "ask", _answer_with_citation)
    client.post("/ask", json={"question": "insurance id"}, headers=AUTH)
    assert client.get("/chat", headers=AUTH).json()["messages"] == []


def test_failed_ask_is_not_saved(client, monkeypatch) -> None:
    def boom(self, question, **_kwargs):
        raise api_module.OllamaError("engine down")

    monkeypatch.setattr(api_module.Agent, "ask", boom)
    monkeypatch.setattr(api_module, "engine_installed", lambda *_a, **_k: True)
    client.post("/ask", json={"question": "insurance id", "save": True}, headers=AUTH)
    chat = client.get("/chat", headers=AUTH).json()
    assert chat["messages"] == []
    # Still blank, so "New chat" does not leave an empty one behind.
    assert client.post("/chats", headers=AUTH).json()["chat_id"] == chat["chat_id"]


def test_clear_chat(client, monkeypatch) -> None:
    monkeypatch.setattr(api_module.Agent, "ask", _answer_with_citation)
    client.post("/ask", json={"question": "insurance id", "save": True}, headers=AUTH)

    assert client.delete("/chat", headers=AUTH).json() == {"deleted": 2}
    assert client.get("/chat", headers=AUTH).json()["messages"] == []
    assert client.get("/chat").status_code == 401


def test_recent_chats_keep_older_threads(client, monkeypatch) -> None:
    monkeypatch.setattr(api_module.Agent, "ask", _answer_with_citation)
    client.post("/ask", json={"question": "insurance id", "save": True}, headers=AUTH)
    first = client.get("/chat", headers=AUTH).json()["chat_id"]

    created = client.post("/chats", headers=AUTH)
    assert created.status_code == 200
    assert created.json()["messages"] == []
    second = created.json()["chat_id"]
    assert second != first

    client.post("/ask", json={"question": "member id again", "save": True}, headers=AUTH)
    listed = client.get("/chats", headers=AUTH).json()
    titles = {row["title"] for row in listed["chats"]}
    assert "insurance id" in titles
    assert "member id again" in titles
    assert listed["active_id"] == second

    opened = client.post(f"/chats/{first}/activate", headers=AUTH).json()
    assert opened["messages"][0]["content"] == "insurance id"


def test_deleting_the_open_chat_switches_to_the_next_one(client, monkeypatch) -> None:
    monkeypatch.setattr(api_module.Agent, "ask", _answer_with_citation)
    client.post("/ask", json={"question": "insurance id", "save": True}, headers=AUTH)
    first = client.get("/chat", headers=AUTH).json()["chat_id"]
    second = client.post("/chats", headers=AUTH).json()["chat_id"]
    client.post("/ask", json={"question": "member id again", "save": True}, headers=AUTH)

    assert client.delete(f"/chats/{second}", headers=AUTH).json() == {"deleted": 2}

    listed = client.get("/chats", headers=AUTH).json()
    assert [row["id"] for row in listed["chats"]] == [first]
    assert listed["active_id"] == first
    assert client.get("/chat", headers=AUTH).json()["messages"][0]["content"] == "insurance id"


def test_profile_photo_round_trip(client) -> None:
    empty = client.get("/profile", headers=AUTH)
    assert empty.status_code == 200
    assert empty.json() == {"photo": None}

    photo = "data:image/jpeg;base64,/9j/4AAQ"
    saved = client.put("/profile", json={"photo": photo}, headers=AUTH)
    assert saved.status_code == 200
    assert saved.json()["photo"] == photo
    assert client.get("/profile", headers=AUTH).json()["photo"] == photo

    assert client.put("/profile", json={"photo": "not-an-image"}, headers=AUTH).status_code == 422
    assert client.delete("/profile", headers=AUTH).json() == {"deleted": 1}
    assert client.get("/profile", headers=AUTH).json()["photo"] is None


def test_export_memory_writes_a_csv(client, tmp_path) -> None:
    client.post(
        "/facts",
        json={"subject": "Maya", "predicate": "blood_group", "object": "=O+"},
        headers=AUTH,
    )
    dest = tmp_path / "memory.csv"
    saved = client.post("/export/memory", json={"path": str(dest)}, headers=AUTH)
    assert saved.status_code == 200
    assert saved.json()["facts"] == 1
    text = dest.read_text()
    assert "Maya" in text
    assert "'=O+" in text
    assert client.post(
        "/export/memory", json={"path": str(tmp_path / "notes.txt")}, headers=AUTH
    ).status_code == 422


def test_erase_removes_personal_data(client, monkeypatch) -> None:
    monkeypatch.setattr("cogdex.notify.launchd.uninstall_expiry_agent", lambda: None)
    assert client.get("/setup/status", headers=AUTH).json()["sync_paused"] is False
    client.post(
        "/facts",
        json={"subject": "Maya", "predicate": "city", "object": "Austin"},
        headers=AUTH,
    )
    client.put("/profile", json={"photo": "data:image/jpeg;base64,abc"}, headers=AUTH)
    erased = client.delete("/data", headers=AUTH)
    assert erased.status_code == 200
    assert client.get("/facts", headers=AUTH).json()["facts"] == []
    assert client.get("/profile", headers=AUTH).json()["photo"] is None
    # The folder is left alone until someone asks for it again.
    status = client.get("/setup/status", headers=AUTH).json()
    assert status["sync_paused"] is True
    client.put("/sync/folder", json={"path": status["sync_dir"]}, headers=AUTH)
    assert client.get("/setup/status", headers=AUTH).json()["sync_paused"] is False


def test_alerts_passport_note_uses_the_six_month_rule(client, tmp_path) -> None:
    from datetime import date, timedelta

    soon = date.today() + timedelta(days=100)
    page = tmp_path / "Dylan_Passport.txt"
    page.write_text(f"PASSPORT DETAILS\nDate of expiry: {soon.isoformat()}\n")
    client.post("/ingest", json={"path": str(page)}, headers=AUTH)

    alert = client.get("/alerts", headers=AUTH).json()["alerts"][0]
    assert alert["kind"] == "Passport"
    assert alert["status"] == "soon"
    assert alert["note"] == "Many countries require six months of validity to travel."


def test_notify_due_returns_banners_without_osascript(client, tmp_path, monkeypatch) -> None:
    sent: list[tuple[str, str]] = []
    monkeypatch.setattr(
        "cogdex.notify.ticker.send_macos_notification",
        lambda title, body: sent.append((title, body)),
    )
    from datetime import date, timedelta

    soon = date.today() + timedelta(days=100)
    page = tmp_path / "Dylan_Passport.txt"
    page.write_text(f"PASSPORT DETAILS\nDate of expiry: {soon.isoformat()}\n")
    client.post("/ingest", json={"path": str(page)}, headers=AUTH)

    first = client.post("/notify/due", headers=AUTH).json()["notices"]
    assert len(first) == 1
    assert "Passport" in first[0]["title"] or "expires" in first[0]["title"]
    assert sent == []

    again = client.post("/notify/due", headers=AUTH).json()["notices"]
    assert again == []


def test_alerts_list_expiring_documents(client, tmp_path) -> None:
    visa = tmp_path / "Kevin_H4_Visa.txt"
    visa.write_text("VISA\nGiven Name\nKEVIN\nExpiration Date\n14OCT2028\n")
    client.post("/ingest", json={"path": str(visa)}, headers=AUTH)

    body = client.get("/alerts", headers=AUTH).json()
    assert [(a["name"], a["kind"], a["expires_on"]) for a in body["alerts"]] == [
        ("Kevin H4 Visa", "Visa", "2028-10-14")
    ]
    assert client.get("/alerts").status_code == 401


def test_ingest_queues_a_passport_for_confirmation(client, tmp_path) -> None:
    page = tmp_path / "Kevin_Passport.txt"
    page.write_text(
        "P<INDMARLOW<<KEVIN<<<<<<<<<<<<<<<<<<<<<<<<<<\n"
        "N1234567<7IND9203181F31061101234567890123<36"
    )

    ingested = client.post("/ingest", json={"path": str(page)}, headers=AUTH).json()
    assert len(ingested["reviews"]) == 1
    review = ingested["reviews"][0]
    assert review["kind"] == "passport"
    assert review["subject"] == "Kevin Marlow"
    assert any(field["predicate"] == "passport number" for field in review["fields"])

    pending = client.get("/reviews", headers=AUTH).json()["reviews"]
    assert [item["id"] for item in pending] == [review["id"]]

    saved = client.post(
        f"/reviews/{review['id']}/confirm",
        json={
            "subject": "Kevin Marlow",
            "fields": [{"predicate": "passport number", "object": "N1234567"}],
        },
        headers=AUTH,
    ).json()
    assert saved["facts"][0]["object"] == "N1234567"
    assert client.get("/reviews", headers=AUTH).json()["reviews"] == []
    assert client.get("/setup/status", headers=AUTH).json()["pending_reviews"] == 0


def test_dismiss_review_saves_no_facts(client, tmp_path) -> None:
    page = tmp_path / "Kevin_Passport.txt"
    page.write_text(
        "P<INDMARLOW<<KEVIN<<<<<<<<<<<<<<<<<<<<<<<<<<\n"
        "N1234567<7IND9203181F31061101234567890123<36"
    )
    review_id = client.post("/ingest", json={"path": str(page)}, headers=AUTH).json()["reviews"][0][
        "id"
    ]
    assert client.post(f"/reviews/{review_id}/dismiss", headers=AUTH).json() == {"deleted": 1}
    assert client.get("/facts", headers=AUTH).json()["facts"] == []
    assert client.get("/reviews", headers=AUTH).json()["reviews"] == []


def test_ingest_missing_path_returns_404(client, tmp_path) -> None:
    response = client.post("/ingest", json={"path": str(tmp_path / "nope.txt")}, headers=AUTH)
    assert response.status_code == 404


def test_facts_crud(client) -> None:
    created = client.post(
        "/facts",
        json={"subject": "Dylan", "predicate": "place_of_issue", "object": "Houston"},
        headers=AUTH,
    )
    assert created.status_code == 200
    facts = created.json()["facts"]
    assert facts[0]["object"] == "Houston"
    fact_id = facts[0]["id"]

    listed = client.get("/facts", params={"subject": "Dylan"}, headers=AUTH)
    assert len(listed.json()["facts"]) == 1

    assert client.delete(f"/facts/{fact_id}", headers=AUTH).json() == {"deleted": 1}
    assert client.delete(f"/facts/{fact_id}", headers=AUTH).status_code == 404
    assert client.get("/facts", headers=AUTH).json()["facts"] == []


def test_clear_facts(client) -> None:
    for value in ("Houston", "Chennai"):
        client.post(
            "/facts",
            json={"subject": "Dylan", "predicate": "city", "object": value},
            headers=AUTH,
        )
    assert client.delete("/facts", headers=AUTH).json() == {"deleted": 2}


def test_changing_the_watched_folder_is_saved(client, tmp_path) -> None:
    records = tmp_path / "Records"
    records.mkdir()

    saved = client.put("/sync/folder", json={"path": str(records)}, headers=AUTH)

    assert saved.status_code == 200
    assert saved.json()["sync_dir"] == str(records.resolve())
    status = client.get("/setup/status", headers=AUTH).json()
    assert status["sync_dir"] == str(records.resolve())


def test_watched_folder_must_be_a_real_documents_folder(client, tmp_path) -> None:
    missing = client.put("/sync/folder", json={"path": str(tmp_path / "nope")}, headers=AUTH)
    assert missing.status_code == 404

    home = client.put("/sync/folder", json={"path": "~"}, headers=AUTH)
    assert home.status_code == 422

    assert client.put("/sync/folder", json={"path": str(tmp_path)}).status_code == 401


def test_sync_events_start_from_now_then_report_changes(client) -> None:
    from cogdex.db.connection import connect

    conn = connect(api_module.settings.resolved_db_path)
    conn.execute("INSERT INTO sync_events (kind, path) VALUES ('added', '/x/Old.pdf')")
    conn.commit()

    first = client.get("/sync/events", headers=AUTH).json()
    assert first["events"] == [], "history from before the app opened is not replayed"

    conn.execute("INSERT INTO sync_events (kind, path) VALUES ('added', '/x/Kevin_Passport.pdf')")
    conn.commit()
    conn.close()

    later = client.get(f"/sync/events?after={first['latest_id']}", headers=AUTH).json()
    assert [(e["kind"], e["name"]) for e in later["events"]] == [("added", "Kevin_Passport.pdf")]
    assert later["latest_id"] > first["latest_id"]


def test_sync_events_report_files_still_queued(client) -> None:
    from cogdex.db.connection import connect

    assert client.get("/sync/events", headers=AUTH).json()["pending"] == 0
    conn = connect(api_module.settings.resolved_db_path)
    conn.execute("INSERT INTO sync_jobs (path, status) VALUES ('/x/a.pdf', 'pending')")
    conn.execute("INSERT INTO sync_jobs (path, status) VALUES ('/x/b.pdf', 'processing')")
    conn.execute("INSERT INTO sync_jobs (path, status) VALUES ('/x/c.pdf', 'done')")
    conn.commit()
    conn.close()
    assert client.get("/sync/events", headers=AUTH).json()["pending"] == 2


def test_sync_jobs_empty(client) -> None:
    response = client.get("/sync/jobs", headers=AUTH)
    assert response.status_code == 200
    assert response.json() == {"jobs": []}


def test_documents_lists_what_the_index_holds(client, tmp_path) -> None:
    doc = tmp_path / "passport.txt"
    doc.write_text("place of issue is Houston")
    client.post("/ingest", json={"path": str(doc)}, headers=AUTH)

    body = client.get("/documents", headers=AUTH).json()

    assert body["total_chunks"] >= 1
    entry = body["documents"][0]
    assert entry["name"] == "passport.txt"
    assert entry["path"] == str(doc)
    assert entry["chunks"] >= 1
    assert entry["indexed_at"]


def test_documents_requires_a_token(client) -> None:
    assert client.get("/documents").status_code == 401


def test_setup_status_reports_a_missing_ollama(client, monkeypatch) -> None:
    monkeypatch.setattr(
        api_module.OllamaClient,
        "list_models",
        lambda self: (_ for _ in ()).throw(api_module.OllamaError("Cannot reach Ollama")),
    )

    body = client.get("/setup/status", headers=AUTH).json()

    assert body["ollama_reachable"] is False
    assert "Cannot reach Ollama" in body["ollama_error"]
    assert all(model["present"] is False for model in body["models"])


def test_setup_status_matches_a_model_despite_its_tag(client, monkeypatch) -> None:
    """Ollama may report a tag suffix (e.g. ':latest') for a configured model name."""
    monkeypatch.setattr(
        api_module.OllamaClient,
        "list_models",
        lambda self: ["qwen3.5:2b-q4_K_M", "embeddinggemma-2:270m"],
    )

    body = client.get("/setup/status", headers=AUTH).json()

    assert body["ollama_reachable"] is True
    assert all(model["present"] for model in body["models"])
    assert body["db_path"].endswith("api.db")


def test_prepare_installs_engine_when_missing(client, monkeypatch) -> None:
    calls: list[object] = []
    monkeypatch.setattr(api_module, "engine_installed", lambda *_a, **_k: False)
    monkeypatch.setattr(
        api_module,
        "install_engine",
        lambda settings=None: calls.append(settings) or None,
    )
    monkeypatch.setattr(api_module, "ensure_engine_running", lambda settings=None: True)
    monkeypatch.setattr(api_module, "ensure_models", lambda settings=None: ["chat"])

    body = client.post("/setup/prepare", headers=AUTH).json()

    assert calls
    assert body["ready"] is True
    assert body["engine_installed"] is True
    assert body["pulled"] == ["chat"]
    assert body["install_url"] is None
    assert "Ollama" not in body["message"]


def test_prepare_returns_503_when_engine_download_fails(client, monkeypatch) -> None:
    monkeypatch.setattr(api_module, "engine_installed", lambda *_a, **_k: False)

    def fail(settings=None):
        raise api_module.OllamaError(
            "Cogdex could not download the private engine. "
            "Check your internet connection and try again."
        )

    monkeypatch.setattr(api_module, "install_engine", fail)

    response = client.post("/setup/prepare", headers=AUTH)

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "internet" in detail.lower()
    assert "Ollama" not in detail


def test_prepare_is_idempotent_when_already_ready(client, monkeypatch) -> None:
    monkeypatch.setattr(api_module, "engine_installed", lambda *_a, **_k: True)
    monkeypatch.setattr(api_module, "ensure_engine_running", lambda settings=None: True)
    monkeypatch.setattr(api_module, "ensure_models", lambda settings=None: [])

    body = client.post("/setup/prepare", headers=AUTH).json()

    assert body["ready"] is True
    assert body["models_ready"] is True
    assert body["pulled"] == []
    assert "Ollama" not in body["message"]


def test_ask_hides_engine_errors_from_the_client(client, monkeypatch) -> None:
    def boom(*_args, **_kwargs):
        raise api_module.OllamaError("Cannot reach Ollama at http://127.0.0.1:11434")

    monkeypatch.setattr(api_module.Agent, "ask", boom)
    monkeypatch.setattr(api_module, "engine_installed", lambda *_a, **_k: True)

    response = client.post("/ask", json={"question": "hi"}, headers=AUTH)

    assert response.status_code == 503
    detail = response.json()["detail"]
    assert "Ollama" not in detail
    assert "11434" not in detail


def test_reindex_rebuilds_from_a_given_path(client, tmp_path) -> None:
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "a.txt").write_text("first note")
    client.post("/ingest", json={"path": str(folder)}, headers=AUTH)

    (folder / "a.txt").unlink()
    (folder / "b.txt").write_text("second note")

    result = client.post("/reindex", json={"path": str(folder)}, headers=AUTH).json()

    assert result["documents_cleared"] == 1
    assert result["chunks_indexed"] == 1
    names = [d["name"] for d in client.get("/documents", headers=AUTH).json()["documents"]]
    assert names == ["b.txt"]


def test_clear_index_keeps_facts(client, tmp_path) -> None:
    doc = tmp_path / "note.txt"
    doc.write_text("something indexable")
    client.post("/ingest", json={"path": str(doc)}, headers=AUTH)
    client.post(
        "/facts",
        json={"subject": "Dylan", "predicate": "city", "object": "Chennai"},
        headers=AUTH,
    )

    assert client.delete("/index", headers=AUTH).json() == {"deleted": 1}
    assert client.get("/documents", headers=AUTH).json()["documents"] == []
    assert len(client.get("/facts", headers=AUTH).json()["facts"]) == 1


def test_skipped_files_are_listed_with_the_reason(client) -> None:
    from cogdex.db.connection import connect

    conn = connect(api_module.settings.resolved_db_path)
    conn.execute(
        "INSERT INTO skipped_files (path, reason) VALUES ('/x/Tax.pdf', 'it needs a password')"
    )
    conn.commit()
    conn.close()

    files = client.get("/sync/skipped", headers=AUTH).json()["files"]
    assert [(f["name"], f["reason"]) for f in files] == [("Tax.pdf", "it needs a password")]
    assert client.get("/sync/events", headers=AUTH).json()["skipped"] == 1


def test_adding_damaged_files_says_so_and_keeps_the_good_ones(client, tmp_path) -> None:
    folder = tmp_path / "scans"
    folder.mkdir()
    (folder / "a_broken.jpg").write_bytes(b"not a photo")
    (folder / "b_broken.pdf").write_bytes(b"not a pdf")
    (folder / "c_note.txt").write_text("vaccination record")

    alone = client.post("/ingest", json={"path": str(folder / "a_broken.jpg")}, headers=AUTH)
    assert alone.status_code == 422
    assert "damaged" in alone.json()["detail"]

    added = client.post("/ingest", json={"path": str(folder)}, headers=AUTH)
    assert added.json()["skipped"] == ["a_broken.jpg", "b_broken.pdf"]
    documents = client.get("/documents", headers=AUTH).json()["documents"]
    assert [d["name"] for d in documents] == ["c_note.txt"]


def test_a_reply_is_saved_in_the_chat_it_was_asked_in(client, monkeypatch) -> None:
    """Someone opens a new chat, or deletes this one, while the answer is written."""
    meanwhile = {"do": lambda: None}

    def slow(self, question, **kwargs):
        meanwhile["do"]()
        return _answer_with_citation(self, question, **kwargs)

    monkeypatch.setattr(api_module.Agent, "ask", slow)
    meanwhile["do"] = lambda: client.post("/chats", headers=AUTH)
    body = {"question": "insurance id", "save": True}
    # "New chat" is pressed while the first question of all is still being answered.
    first = client.post("/ask", json=body, headers=AUTH).json()["chat_id"]
    now_open = client.get("/chat", headers=AUTH).json()
    assert now_open["chat_id"] != first
    assert now_open["messages"] == []
    saved = client.post(f"/chats/{first}/activate", headers=AUTH).json()["messages"]
    assert [m["content"] for m in saved if m["role"] == "user"] == ["insurance id"]

    meanwhile["do"] = lambda: client.delete(f"/chats/{first}", headers=AUTH)
    assert client.post("/ask", json=body, headers=AUTH).status_code == 200
    assert client.get("/chat", headers=AUTH).json()["messages"] == []
    listed = client.get("/chats", headers=AUTH).json()["chats"]
    assert first not in [row["id"] for row in listed]


def test_only_documents_in_cogdex_are_shown(client, tmp_path):
    inside, outside = tmp_path / "Lease.txt", tmp_path / "Private.txt"
    inside.write_text("Rent is due on the first.")
    outside.write_text("secret")
    client.post("/ingest", json={"path": str(inside)}, headers=AUTH)
    path = client.get("/documents", headers=AUTH).json()["documents"][0]["path"]

    found = client.post("/documents/preview", json={"path": path}, headers=AUTH)
    assert found.json() == {"kind": "text", "pages": 0, "text": "Rent is due on the first."}
    for url in ("/documents/preview", "/documents/page"):
        assert client.post(url, json={"path": str(outside)}, headers=AUTH).status_code == 404
        assert client.post(url, json={"path": path}).status_code == 401
    assert client.post("/documents/page", json={"path": path}, headers=AUTH).status_code == 422
