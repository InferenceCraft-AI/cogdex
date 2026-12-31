"""UI checks for the desktop app, on made-up data with Tauri and the API faked.

    npm run dev            # in desktop/
    python3 tests/ui/test_app.py

Needs the Python `playwright` package. Native features (file pickers,
notifications, menus, the window material) are not covered here.
"""
import json
import sys

from playwright.sync_api import expect, sync_playwright

APP = "http://localhost:1420/"
NAMES = ["Maya_Passport.pdf", "Leo_H1B_Visa.pdf", "Car_Insurance_Card.jpg", "Health_Insurance_Card.jpg",
         "2025_Tax_Return.pdf", "Apartment_Lease.pdf", "Electric_Bill_Nov.pdf", "Vehicle_Registration.pdf"]
DOCS = [{"name": n, "path": f"/Users/demo/Documents/Cogdex_Sync/{n}", "chunks": 3,
         "indexed_at": "2026-12-20 10:00:00"} for n in NAMES]
FACTS = [{"id": 1, "subject": "Maya Rivera", "predicate": "passport number", "object": "X12345678"},
         {"id": 2, "subject": "Maya Rivera", "predicate": "blood type", "object": "O positive"}]
ALERTS = [{"path": DOCS[0]["path"], "name": "Maya Rivera passport", "kind": "Passport",
           "expires_on": "2027-03-14", "days_left": 75, "status": "soon"},
          {"path": DOCS[2]["path"], "name": "Car Insurance Card", "kind": "Insurance",
           "expires_on": "2027-01-15", "days_left": 17, "status": "soon"}]
ANSWER = {"answer": "Maya's passport expires on **March 14, 2027**.", "citations": [NAMES[0]],
          "sources": [{"source_path": DOCS[0]["path"], "content": "Date of expiry 14 MAR 2027"}]}
REVIEW = {"id": 1, "path": DOCS[0]["path"], "name": NAMES[0], "kind": "passport", "kind_label": "Passport",
          "subject": "Maya Rivera", "status": "pending", "created_at": "",
          "fields": [{"predicate": "passport number", "object": "X12345678"}]}

TAURI = """
localStorage.setItem('cogdex.theme', '%s');
if (%s) localStorage.setItem('cogdex.termsAccepted', '1');
window.__callbacks = {}; window.__listeners = {}; let next = 1;
window.__TAURI_INTERNALS__ = {
  metadata: { currentWindow: { label: 'main' }, currentWebview: { label: 'main', windowLabel: 'main' } },
  transformCallback: (fn) => { const id = next++; window.__callbacks[id] = fn; return id; },
  unregisterCallback: () => {},
  invoke: async (cmd, args) => {
    if (cmd === 'plugin:event|listen') { (window.__listeners[args.event] ||= []).push(args.handler); return args.handler; }
    (window.__invoked ||= []).push(cmd);
    if (cmd === 'uninstall_cogdex') throw "Couldn't move Cogdex to the Trash, so nothing was deleted.";
    return ({ ensure_backend: { baseUrl: 'http://127.0.0.1:8742', token: 'demo', healthy: true },
      app_location: { needsMove: false }, system_info: { memoryTotalGb: 16, diskFreeGb: 200 },
      'plugin:notification|is_permission_granted': false })[cmd] ?? null;
  },
};
window.__TAURI_EVENT_PLUGIN_INTERNALS__ = { unregisterListener: (event, id) => {
  window.__listeners[event] = (window.__listeners[event] || []).filter((x) => x !== id); } };
window.__emit = (event, payload) => (window.__listeners[event] || [])
  .forEach((id) => window.__callbacks[id]?.({ event, id, payload }));
window.Notification = { permission: 'denied', requestPermission: async () => 'denied' };
"""


class Backend:
    def __init__(self, state):
        self.state, self.calls = state, []
        # What the next checks of the folder find: (new files, still being read).
        self.arriving = []
        self.reviews = None  # Set by a scene that needs its own.

    def __call__(self, route):
        request = route.request
        path = request.url.split("8742", 1)[1].split("?")[0]
        method = request.method
        self.calls.append((method, path, request.post_data))
        empty = self.state == "empty"
        setup = self.state == "setup"
        status = {"ollama_reachable": not setup, "ollama_url": "", "documents": 0 if empty else 8,
                  "chunks": 0 if empty else 24, "facts": 0 if empty else 2, "embedding_dim": 768,
                  "db_path": "", "engine_ready": not setup, "sync_dir": "/Users/demo/Documents/Cogdex_Sync",
                  "models": [{"role": r, "name": r, "present": not setup} for r in ("chat", "embedding")],
                  "user_message": "Cogdex needs one download before it can answer." if setup else ""}
        chat = {"chat_id": None if empty else 1, "messages": [] if empty else [
            {"role": "user", "content": "When does Maya's passport expire?", "citations": [], "sources": []},
            {"role": "assistant", "content": ANSWER["answer"], "citations": ANSWER["citations"],
             "sources": ANSWER["sources"]}]}
        chats = {"active_id": 1, "chats": [] if empty else [
            {"id": 1, "title": "Passport question", "updated_at": "", "preview": "", "active": True}]}
        if path == "/setup/prepare":
            return route.fulfill(status=500, json={"detail": "The download stopped."})
        if method == "DELETE":
            return route.fulfill(json={"deleted": 1})
        sync = {"events": [], "latest_id": 1}
        if self.reviews is not None and path.startswith("/reviews"):
            if method == "POST":
                self.reviews = [r for r in self.reviews if str(r["id"]) != path.split("/")[2]]
                return route.fulfill(json={"facts": [{}]})
            return route.fulfill(json={"reviews": self.reviews})
        if path == "/sync/events" and self.arriving:
            names, pending = self.arriving.pop(0)
            sync = {"latest_id": 9, "pending": pending, "events": [
                {"id": 2, "kind": "added", "path": f"/sync/{n}", "name": n, "facts_removed": 0,
                 "created_at": ""} for n in names]}
        body = {
            "/setup/status": status,
            "/documents": {"documents": [] if empty else DOCS},
            "/facts": {"facts": [] if empty else FACTS},
            "/alerts": {"alerts": [] if empty else ALERTS, "attention": 0},
            "/sync/skipped": {"files": []},
            "/reviews": {"reviews": [] if empty else [REVIEW]},
            "/sync/events": sync,
            "/chat": chat,
            "/chats": chat if method == "POST" else chats,
            "/chats/1/activate": chat,
            "/ask": {**ANSWER, "chat_id": 1},
            "/ingest": {"indexed": 1, "skipped": []},
            "/profile": {"photo": None},
            "/notify/due": {"notices": []},
            "/documents/preview": {"kind": "text", "pages": 0, "text": "PASSPORT (made up)"},
        }.get(path)
        route.fulfill(status=200 if body is not None else 404, json=body if body is not None else {})

    def count(self, method, path):
        return sum(1 for m, p, _ in self.calls if (m, p) == (method, path))


failures, passed = [], 0


def check(name, condition):
    global passed
    if condition:
        passed += 1
    else:
        failures.append(name)
        print("FAIL", name)


def run():
    with sync_playwright() as p:
        browser = p.chromium.launch()
        errors = []

        def open_app(theme="light", state="full", size=(1280, 860), terms=True):
            backend = Backend(state)
            page = browser.new_page(viewport={"width": size[0], "height": size[1]})
            page.set_default_timeout(5000)
            page.on("pageerror", lambda e: errors.append(str(e)))
            # The faked setup failure is expected to log its 500.
            page.on("console", lambda m: errors.append(m.text)
                    if m.type == "error" and state != "setup" else None)
            page.add_init_script(TAURI % (theme, "true" if terms else "false"))
            page.route("http://127.0.0.1:8742/**", backend)
            page.goto(APP, wait_until="networkidle")
            page.wait_for_timeout(400)
            return page, backend

        def nav(page, label):
            page.locator("aside").first.get_by_role("button", name=label).first.click()

        def heading(page):
            return page.locator("main h1").first.inner_text()

        def no_sideways_scroll(page):
            return page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        def key(page, combo):
            page.keyboard.press(combo)
            page.wait_for_timeout(200)

        def scenario(name, body):
            try:
                body()
            except Exception as error:  # a broken step is a failure, not the end of the run
                check(f"{name}: {str(error).splitlines()[0]}", False)

        def screens():
            for theme in ("light", "dark"):
                for size in ((1280, 860), (960, 640), (1600, 1000)):
                    page, _ = open_app(theme, size=size)
                    for label, title in [("Home", "Good"), ("Ask", None), ("Documents", "Documents"),
                                         ("Saved details", "Saved details"), ("Expiry dates", "Expiry dates"),
                                         ("Settings", "Settings")]:
                        nav(page, label)
                        page.wait_for_timeout(150)
                        if title:
                            check(f"{theme} {size} {label} title", heading(page).startswith(title))
                        check(f"{theme} {size} {label} fits", no_sideways_scroll(page))
                    page.close()

        def history_and_shortcuts():
            page, backend = open_app()
            nav(page, "Documents")
            nav(page, "Expiry dates")
            key(page, "Meta+[")
            check("back", heading(page) == "Documents")
            key(page, "Meta+]")
            check("forward", heading(page) == "Expiry dates")
            key(page, "Meta+,")
            check("settings shortcut", heading(page) == "Settings")
            key(page, "Meta+f")
            check("find shortcut focuses search", page.evaluate("document.activeElement.id") == "document-search")
            key(page, "Meta+n")
            check("new chat shortcut", backend.count("POST", "/chats") == 1)
            page.close()

        def filters():
            page, _ = open_app()
            nav(page, "Documents")
            chips = page.get_by_role("group", name="Show one kind of document")
            rows = page.locator("main ul li")
            check("all documents listed", rows.count() == 8)
            chips.get_by_role("button", name="Insurance 2").click()
            check("insurance only", rows.count() == 2)
            search = page.get_by_label("Find a document by name")
            search.fill("health")
            check("search inside a group", rows.count() == 1)
            search.fill("zzz")
            check("no match says which group", page.get_by_text("No document in Insurance is named").is_visible())
            search.fill("")
            chips.get_by_role("button", name="All 8").click()
            check("all again", rows.count() == 8)
            rows.first.locator("button").click()
            preview = page.get_by_role("region", name="Preview of", exact=False)
            expect(preview).to_be_visible()
            check("preview opens", True)
            key(page, "Escape")
            check("Esc closes preview", preview.count() == 0)
            page.close()

        def saved_details():
            page, backend = open_app()
            nav(page, "Saved details")
            remove = page.get_by_role("button", name="Remove blood type")
            dialog = page.get_by_role("alertdialog")
            remove.click(force=True)
            expect(dialog).to_be_visible()
            check("nothing removed before confirming", backend.count("DELETE", "/facts/2") == 0)
            dialog.get_by_role("button", name="Cancel").click()
            check("Cancel closes", dialog.count() == 0)
            remove.click(force=True)
            dialog.get_by_role("button", name="Cancel").focus()
            key(page, "Enter")
            check("Enter on Cancel removes nothing", backend.count("DELETE", "/facts/2") == 0 and dialog.count() == 0)
            remove.click(force=True)
            key(page, "Escape")
            check("Esc removes nothing", backend.count("DELETE", "/facts/2") == 0 and dialog.count() == 0)
            remove.click(force=True)
            key(page, "Enter")
            check("Enter on Remove removes once", backend.count("DELETE", "/facts/2") == 1)
            page.get_by_role("button", name="Add a detail").click()
            page.get_by_role("button", name="Save", exact=True).click()
            check("empty form refused", page.get_by_text("Fill in all three boxes").is_visible()
                  and backend.count("POST", "/facts") == 0)
            for label, value in [("Who or what is it about?", "Leo"), ("What is it?", "Shoe size"),
                                 ("The detail", "10")]:
                page.get_by_label(label).fill(value)
            page.get_by_role("button", name="Save", exact=True).click()
            page.wait_for_timeout(300)
            check("valid form saved", backend.count("POST", "/facts") == 1)
            page.close()

        def chats_and_asking():
            page, backend = open_app()
            trash = page.get_by_role("button", name="Delete chat: Passport question")
            dialog = page.get_by_role("alertdialog")
            trash.click(force=True)
            dialog.get_by_role("button", name="Cancel").focus()
            key(page, "Enter")
            check("Enter on Cancel keeps the chat", backend.count("DELETE", "/chats/1") == 0)
            trash.click(force=True)
            dialog.get_by_role("button", name="Delete chat").click()
            page.wait_for_timeout(200)
            check("confirm deletes the chat", backend.count("DELETE", "/chats/1") == 1)
            nav(page, "Ask")
            check("source is named", page.get_by_role("button", name="Maya Passport").is_visible())
            check("no unrelated questions under an answer",
                  page.get_by_role("group", name="Other questions to ask").count() == 0)
            icon = page.locator("aside nav button .material-symbols-outlined").first
            check("sidebar icons are small", icon.evaluate("e => getComputedStyle(e).fontSize") == "17px")
            page.close()

        def popovers_and_review():
            page, backend = open_app()
            page.get_by_role("button", name="Add documents").first.click()
            check("add menu opens", page.get_by_role("menu").is_visible())
            key(page, "Escape")
            check("Esc closes add menu", page.get_by_role("menu").count() == 0)
            bell = page.locator("header button").first
            bell.click()
            key(page, "Escape")
            check("Esc closes notifications", bell.get_attribute("aria-expanded") == "false")
            title = page.get_by_role("heading", name="Check these details")
            for how in ("Escape", "button"):
                page.get_by_role("button", name="Check now").first.click()
                expect(title).to_be_visible()
                if how == "Escape":
                    key(page, "Escape")
                else:
                    page.get_by_role("button", name="Not now").last.click()
                check(f"review closes with {how}", title.count() == 0)
            page.get_by_role("button", name="Check now").first.click()
            key(page, "Meta+,")
            check("shortcuts wait while a dialog is open", heading(page).startswith("Good"))
            check("nothing saved or dismissed", backend.count("POST", "/reviews/1/confirm") == 0
                  and backend.count("POST", "/reviews/1/dismiss") == 0)
            page.close()

        def faces():
            page, backend = open_app()
            button = page.get_by_role("button", name="Your photo")
            picker = page.get_by_role("group", name="Choose a face")
            button.click()
            check("twelve faces offered", picker.get_by_role("button").count() == 12)
            check("every face draws", page.evaluate(
                """Promise.all([...document.querySelectorAll('[aria-label="Choose a face"] img')]
                   .map(i => i.decode().then(() => i.naturalWidth > 0, () => false)))""").count(False) == 0)
            key(page, "Escape")
            check("Esc closes the faces", picker.count() == 0)
            button.click()
            picker.get_by_role("button", name="Grey bun").click()
            page.wait_for_timeout(400)
            saved = [b for m, path, b in backend.calls if (m, path) == ("PUT", "/profile")]
            check("face is saved as a photo",
                  len(saved) == 1 and json.loads(saved[0])["photo"].startswith("data:image/jpeg"))
            check("face shows on the button", button.locator("img").count() == 1)
            page.close()

        def drag_and_drop():
            page, backend = open_app()
            page.evaluate("__emit('tauri://drag-enter', {paths:['/Users/demo/Desktop/Bill.pdf'], position:{x:1,y:1}})")
            overlay = page.get_by_text("Drop to add to Cogdex")
            check("drop hint shows", overlay.is_visible())
            page.evaluate("__emit('tauri://drag-leave', null)")
            check("drop hint leaves", overlay.count() == 0)
            page.evaluate("__emit('tauri://drag-drop', {paths:['/Users/demo/Desktop/Bill.pdf'], position:{x:1,y:1}})")
            page.wait_for_timeout(500)
            sent = [b for m, path, b in backend.calls if path == "/ingest"]
            check("dropped file is added", len(sent) == 1 and "Bill.pdf" in sent[0])
            page.close()

        def files_arriving_together():
            page, backend = open_app()
            backend.arriving = [(["Electric.pdf", "City.pdf"], 1), (["Internet.pdf"], 0)]
            page.wait_for_timeout(4500)
            check("not announced while one is still being read", page.get_by_text("Added 2 files").count() == 0)
            page.get_by_text("Added 3 files").wait_for(timeout=10000)
            check("three files are announced as three", True)
            page.close()

        def reviews_arriving_while_one_is_open():
            def waiting(number):
                name = f"Card {number}.pdf"
                return {**REVIEW, "id": number, "name": name, "path": f"/sync/{name}"}

            page, backend = open_app()
            title = page.get_by_role("heading", name="Check these details")
            backend.reviews = [waiting(11)]
            backend.arriving = [(["Card 11.pdf"], 3)] + [([], 3)] * 50
            title.wait_for(timeout=8000)
            page.get_by_label("Who or what is this about?").fill("Typed so far")
            backend.reviews = [waiting(13), waiting(12), waiting(11)]
            backend.arriving = [(["Card 12.pdf", "Card 13.pdf"], 2)] + [([], 2)] * 50
            page.get_by_text("1 of 3").wait_for(timeout=8000)
            check("the one being checked stays", page.get_by_label("Who or what is this about?").input_value() == "Typed so far")
            save = page.get_by_role("button", name="Save", exact=True)
            for count in ("2 of 3", "3 of 3"):
                save.click()
                page.get_by_text(count).wait_for(timeout=5000)
            check("later documents are asked about too", title.count() == 1)

            page.get_by_role("button", name="Not now").last.click()
            backend.reviews = [*backend.reviews, waiting(14)]
            backend.arriving = [(["Card 14.pdf"], 1)] + [([], 1)] * 50
            page.wait_for_timeout(5000)
            check("Not now is not asked again while files are being read", title.count() == 0)
            backend.arriving = [([], 0), ([], 0)]
            page.wait_for_timeout(4500)
            backend.reviews = [*backend.reviews, waiting(15)]
            backend.arriving = [(["Card 15.pdf"], 0)]
            title.wait_for(timeout=8000)
            check("a document added later is asked about", True)
            for _ in range(3):
                save.click()
                page.wait_for_timeout(300)
            check("the window closes after the last one", title.count() == 0)
            page.close()

        def uninstalling():
            page, _ = open_app()
            nav(page, "Settings")
            asked = lambda: page.evaluate("(window.__invoked || []).filter((c) => c === 'uninstall_cogdex').length")
            page.get_by_role("button", name="Uninstall…").click()
            dialog = page.get_by_role("alertdialog")
            check("says documents stay", dialog.get_by_text("The files in your Cogdex folder stay").is_visible())
            button = dialog.get_by_role("button", name="Uninstall")
            check("needs the word typed", button.is_disabled())
            page.keyboard.press("Enter")
            check("Enter alone does nothing", asked() == 0)
            dialog.get_by_role("button", name="Cancel").click()
            check("Cancel uninstalls nothing", asked() == 0 and dialog.count() == 0)
            page.get_by_role("button", name="Uninstall…").click()
            page.keyboard.type("uninstall")
            button.click()
            page.get_by_text("so nothing was deleted").wait_for(timeout=5000)
            check("asked once, and a failure is shown", asked() == 1)
            page.close()

        def edge_states():
            for theme in ("light", "dark"):
                page, _ = open_app(theme, state="empty")
                check("welcome names the folder", page.get_by_text("Or put files in your Cogdex_Sync folder").is_visible()
                      and page.get_by_role("button", name="Show in Finder").is_visible())
                nav(page, "Documents")
                check("empty documents", page.get_by_text("or put them in your Cogdex_Sync folder").is_visible())
                check("no filters when empty", page.get_by_role("group", name="Show one kind of document").count() == 0)
                nav(page, "Saved details")
                check("empty details", page.get_by_text("Nothing saved yet").is_visible())
                nav(page, "Ask")
                check("empty ask", page.get_by_text("What would you like to find?").is_visible())
                page.close()
            page, _ = open_app(state="setup")
            page.wait_for_timeout(800)
            check("setup screen shows", "download" in page.locator("main").inner_text().lower())
            page.close()
            page, backend = open_app(terms=False)
            check("terms come first", page.locator("aside").count() == 0)
            page.close()

        for scene in (screens, history_and_shortcuts, filters, saved_details, chats_and_asking,
                      popovers_and_review, faces, drag_and_drop,
                      files_arriving_together, reviews_arriving_while_one_is_open, uninstalling, edge_states):
            scenario(scene.__name__, scene)
        check(f"no console errors {errors[:3]}", not errors)
        browser.close()
    print(f"{passed} passed, {len(failures)} failed")
    sys.exit(1 if failures else 0)


run()
