"""The review page in a terminal, for remote sessions. It shows the words of aef/view.py and signs through the same service."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any, ClassVar

import psycopg
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.content import Content
from textual.screen import ModalScreen, Screen
from textual.theme import Theme
from textual.widgets import Button, Footer, Input, Label, OptionList, Static, TabbedContent, TabPane
from textual.widgets.option_list import Option

from aef import view
from aef.core.governance.decisions import IntegrityError
from aef.core.governance.keys import WrongPassphrase
from aef.service import Service
from aef.view import safe

ERRORS = (WrongPassphrase, IntegrityError, ValueError, RuntimeError, OSError, psycopg.Error)
TABS = {"waiting": "Waiting", "decided": "Decided", "problems": "Problems", "yours": "Yours", "use": "In use", "results": "Results", "activity": "Activity", "key": "Your key"}
THEME = Theme(name="aef", primary="#2dd4bf", accent="#f59e0b", error="#f87171", warning="#fbb040", background="#0c0e11", surface="#171b1f", panel="#22282d", foreground="#e8ebed", dark=True)


def words(*parts: str | tuple[str, str]) -> Content:
    """Text with a style for each part. Nothing in it is read as markup."""
    return Content.assemble(*(Content(safe(p)) if isinstance(p, str) else Content.styled(safe(p[0]), p[1]) for p in parts))


def badge(kind: dict[str, Any]) -> tuple[str, str]:
    """The sort of proposal. Filled when approving puts it to use, as on the page."""
    return (f" {kind['label']} ", "bold $background on $primary") if kind["live"] else (f"[{kind['label']}]", "bold $accent")


class Ask(ModalScreen[Any]):
    """One question that ends in a signature. It stays open until the work is done or the owner cancels."""

    # pi-lens-ignore: python-mutable-class-attr -- Textual wants it on the class, and nothing changes it
    BINDINGS: ClassVar = [Binding("escape", "cancel", "Cancel")]
    # pi-lens-ignore: python-mutable-class-attr -- only read, never changed
    LABELS: ClassVar = {"reason": "Reason (optional)", "passphrase": "Your passphrase", "fresh": "New passphrase, 10 or more characters", "again": "The same again"}

    def __init__(self, head: str, text: str, button: str, fields: list[str], do: Callable[[dict[str, str]], Any]) -> None:
        super().__init__()
        self.head, self.text, self.button, self.fields, self.do = head, text, button, fields, do
        self.busy = False

    def compose(self) -> ComposeResult:
        with VerticalScroll(id="ask"):
            yield Static(words((self.head, "bold")))
            yield Static(words(self.text), classes="soft")
            for name in self.fields:
                yield Label(self.LABELS[name])
                yield Input(id=name, password=name != "reason", max_length=500)
            yield Static(id="problem")
            with Horizontal(classes="buttons"):
                yield Button(self.button, id="go", variant="primary")
                yield Button("Cancel", id="cancel")

    def on_mount(self) -> None:
        self.query_one(f"#{next(f for f in self.fields if f != 'reason')}").focus()

    @on(Input.Submitted)
    def following(self, event: Input.Submitted) -> None:
        """Enter goes to the next field, and signs in the last one."""
        place = self.fields.index(event.input.id or "")
        if place + 1 < len(self.fields):
            self.query_one(f"#{self.fields[place + 1]}").focus()
        else:
            self.submit()

    @on(Button.Pressed, "#go")
    def submit(self) -> None:
        if self.busy:
            return
        values = {name: self.query_one(f"#{name}", Input).value for name in self.fields}
        if "fresh" in values and len(values["fresh"]) < 10:
            self.fail("Use at least 10 characters.")
        elif values.get("fresh") != values.get("again"):
            self.fail("The two new passphrases do not match.")
        else:
            self.busy = True
            self.query_one("#go", Button).disabled = True
            self.query_one("#problem", Static).update("Working…")
            self.finish(values)

    @work(thread=True)
    def finish(self, values: dict[str, str]) -> None:
        try:
            done = self.do(values)
        except ERRORS as error:
            self.app.call_from_thread(self.fail, str(error))
        else:
            self.app.call_from_thread(self.dismiss, done or True)

    def fail(self, problem: str) -> None:
        self.busy = False
        self.query_one("#go", Button).disabled = False
        self.query_one("#problem", Static).update(words((problem, "$error")))

    @on(Button.Pressed, "#cancel")
    def action_cancel(self) -> None:
        if not self.busy:  # A signature on its way cannot be called back.
            self.dismiss(None)


class Proposal(Screen[None]):
    """Everything about one proposal. What is signed is exactly what was loaded here."""

    # pi-lens-ignore: python-mutable-class-attr -- Textual wants it on the class, and nothing changes it
    BINDINGS: ClassVar = [
        Binding("a", "decide('approve')", "Approve"),
        Binding("r", "decide('reject')", "Reject"),
        Binding("v", "decide('revoke')", "Revoke"),
        Binding("c", "copy", "Copy message"),
        Binding("escape,q", "app.pop_screen", "Back", key_display="esc"),
    ]
    # pi-lens-ignore: python-mutable-class-attr -- Textual wants it on the class, and nothing changes it
    HORIZONTAL_BREAKPOINTS = [(0, "-narrow"), (120, "-wide")]

    def __init__(self, service: Service, proposal: str) -> None:
        super().__init__()
        self.service, self.proposal = service, proposal
        self.full: dict[str, Any] | None = None
        self.card: dict[str, Any] = {"actions": []}

    def compose(self) -> ComposeResult:
        yield Static("Reading…", id="title")
        with VerticalScroll(id="sheet"), Horizontal(id="columns"):
            yield Vertical(id="facts")
            yield Vertical(id="proof")
        yield Footer()

    def on_mount(self) -> None:
        self.query_one("#sheet").focus()
        self.read()

    @work(thread=True, exclusive=True)
    def read(self) -> None:
        try:
            full = self.service.proposal(self.proposal)
            card = view.card(full)
        except ERRORS as error:
            self.app.call_from_thread(self.query_one("#title", Static).update, words((str(error), "$error")))
        else:
            self.app.call_from_thread(self.fill, full, card)

    async def fill(self, full: dict[str, Any], card: dict[str, Any]) -> None:
        self.query_one("#title", Static).update(words(badge(card["kind"]), f"  {card['state']}  ", (full["id"], "dim"), "\n", (full["title"], "bold")))
        facts, proof = self.query_one("#facts"), self.query_one("#proof")
        await facts.remove_children()
        await proof.remove_children()
        if after := card["next"]:
            lines: list[str | tuple[str, str]] = [(after["head"], "bold $primary"), *(f"\n{n}. {step}" for n, step in enumerate(after["steps"], 1))]
            if after["message"]:
                lines += [("\n\nMessage for your agent (c copies it)\n", "bold $primary"), after["message"]]
            await facts.mount(Static(words(*lines), classes="next"))
        await facts.mount_all([Static(words((name, "dim"), f"\n{value}"), classes="fact") for name, value in card["facts"]])
        await proof.mount_all([Static(words((part["head"], "bold")), classes="head") if "head" in part else self.box(part) for part in card["proof"]])
        self.full, self.card = full, card
        self.refresh_bindings()

    def box(self, part: dict[str, Any]) -> Static:
        lines: list[str | tuple[str, str]] = []
        for look, text in part["texts"]:
            lines += ["\n" if lines else "", (text.rstrip("\n"), "$primary") if look == "cmd" else text.rstrip("\n")]
        if part["note"]:
            lines += [("\n" + part["note"], "dim"), (part["check"], "dim" if part["good"] else "bold $error")]
        return Static(words(*lines), classes="box")

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action == "copy":
            return bool((self.card.get("next") or {}).get("message"))
        return action != "decide" or any(a["action"] == parameters[0] for a in self.card["actions"])

    def action_copy(self) -> None:
        self.app.copy_to_clipboard(self.card["next"]["message"])
        self.notify("Copied. If pasting does not work, your terminal does not allow it: select the text instead.")

    def action_decide(self, action: str) -> None:
        full, chosen = self.full, next(a for a in self.card["actions"] if a["action"] == action)
        if full is None:
            return
        if not self.service.key.exists:
            self.notify("Make your owner key first, under Your key.", severity="warning")
            return

        def sign(values: dict[str, str]) -> Any:
            return self.service.decide(full["id"], action, values["passphrase"], full["content_hash"], values["reason"])

        self.app.push_screen(Ask(chosen["head"], chosen["text"], f"{chosen['label']} and sign", ["reason", "passphrase"], sign), self.decided)

    def decided(self, done: dict[str, Any] | None) -> None:
        if not done:
            return
        self.card = {"actions": []}
        self.refresh_bindings()
        self.read()
        if isinstance(self.app, Review):
            hosts = done.get("hosts")
            self.app.tell(f"Your decision is saved, but one host could not be told. {' '.join(hosts)} Run: aef server sync" if hosts else "")
            self.app.load()
        self.notify("Your decision is signed and saved." + (" What to do now is at the top." if done["status"] == "approved" else ""))
        self.query_one("#sheet").scroll_home(animate=False)


class Review(App[None]):
    TITLE = "Agent Evolution Framework"
    ENABLE_COMMAND_PALETTE = False
    # pi-lens-ignore: python-mutable-class-attr -- Textual wants it on the class, and nothing changes it
    BINDINGS: ClassVar = [
        *(Binding(str(n), f"tab('{name}')", show=False) for n, name in enumerate(TABS, 1)),
        Binding("1-8", "none", "Sections", key_display="1-8"),
        Binding("ctrl+r", "load", "Refresh"),
        Binding("q", "quit", "Quit"),
    ]
    CSS = """
    #top { height: auto; padding: 0 1; }
    #brand { height: 2; }
    #mark { width: 7; }
    #integrity, .soft, #subline { color: $text-muted; }
    #integrity.bad, #alarm { color: $error; text-style: bold; }
    #alarm, #told { display: none; margin-top: 1; }
    #told { color: $warning; }
    #alarm.on, #told.on { display: block; }
    #headline { margin-top: 1; }
    TabbedContent { height: 1fr; margin-top: 1; }
    TabPane { padding: 0 1; }
    OptionList { border: none; background: $background; height: 1fr; padding: 0; }
    OptionList > .option-list--option { padding: 0 1; }
    OptionList > .option-list--option-highlighted, OptionList:focus > .option-list--option-highlighted { background: $panel; color: $foreground; }
    #keys OptionList { height: auto; max-height: 12; }
    .note { margin: 1 0; color: $text-muted; }
    .list { margin-bottom: 1; }
    #title { padding: 1 2; background: $surface; }
    #sheet { padding: 1 2; }
    #columns { height: auto; layout: vertical; }
    #facts, #proof { height: auto; }
    .fact { margin-bottom: 1; }
    .next { border-left: outer $primary; background: $surface; padding: 0 1; margin-bottom: 1; }
    .head { margin-bottom: 1; }
    .box { border-left: outer $accent; background: $surface; padding: 0 1; margin-bottom: 1; }
    .-wide #columns { layout: horizontal; }
    .-wide #facts { width: 2fr; margin-right: 3; }
    .-wide #proof { width: 3fr; }
    Ask { align: center middle; }
    #ask { width: 76; max-width: 96%; height: auto; max-height: 96%; padding: 1 2; background: $surface; border: round $primary; }
    #ask Label { margin-top: 1; }
    #ask #problem { min-height: 1; margin-top: 1; }
    .buttons { height: auto; }
    .buttons Button { margin-right: 2; }
    """

    def __init__(self, service: Service, proposal: str | None = None) -> None:
        super().__init__()
        self.service, self.first = service, proposal
        self.shown: Any = None

    def compose(self) -> ComposeResult:
        with Vertical(id="top"):
            with Horizontal(id="brand"):
                yield Static(words(("•", "$accent"), ("   ╱\n", "bold $primary"), (" •", "$accent"), (" ╱", "bold $primary")), id="mark")
                with Vertical():
                    yield Static(words((self.TITLE or "", "bold")))
                    yield Static(id="integrity")
            yield Static(id="alarm")
            yield Static(id="told")
            yield Static("Reading the record…", id="headline")
            yield Static(id="subline")
        with TabbedContent(id="tabs"):
            for name, title in TABS.items():
                with TabPane(title, id=name):
                    if name == "key":
                        with VerticalScroll(id="keys"):
                            yield Static(id="keynote", classes="note")
                            with Horizontal(classes="buttons"):
                                yield Button("Make your owner key", id="make", variant="primary")
                                yield Button("Change passphrase", id="change")
                            yield OptionList(id="passkeys", markup=False)
                    elif name in ("yours", "use", "results", "activity"):
                        with VerticalScroll():
                            yield Static(id=f"{name}-text", classes="list")
                    else:
                        yield Static(id=f"{name}-note", classes="note")
                        yield OptionList(id=f"{name}-list", markup=False)
        yield Footer()

    def on_mount(self) -> None:
        self.register_theme(THEME)
        self.theme = "aef"
        self.query_one("#waiting-list").focus()
        self.load()
        self.set_interval(20, self.look_again)
        if self.first:
            self.open(self.first)

    def look_again(self) -> None:
        """Show what the agent proposed meanwhile, but never while the owner reads or signs."""
        if len(self.screen_stack) == 1:
            self.load()

    def action_load(self) -> None:
        self.load()

    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        """Keys of the first screen do nothing, and are not listed, while a proposal is open."""
        return action not in ("tab", "none", "load") or len(self.screen_stack) < 2

    def action_none(self) -> None:
        pass

    def action_tab(self, name: str) -> None:
        if len(self.screen_stack) > 1:
            return
        self.query_one("#tabs", TabbedContent).active = name
        inside = self.query_one(f"#{name}").query("OptionList, VerticalScroll, Button")
        next(w for w in inside if w.can_focus and w.display).focus()

    def tell(self, text: str) -> None:
        told = self.query_one("#told", Static)
        told.update(words(text))
        told.set_class(bool(text), "on")

    @work(thread=True, exclusive=True, group="load")
    def load(self) -> None:
        try:
            data = self.service.overview()
            seen = view.overview(data)
        except ERRORS as error:
            self.call_from_thread(self.unreadable, str(error))
        else:
            self.call_from_thread(self.fill, data, seen)

    def unreadable(self, error: str) -> None:
        self.shown = None
        self.query_one("#headline", Static).update("The record could not be read.")
        self.query_one("#subline", Static).update(words((error, "$error")))

    def fill(self, data: dict[str, Any], seen: dict[str, Any]) -> None:
        now = (seen, data["integrity"], data["passkeys"])
        if now == self.shown:
            return
        self.shown = now
        home = self.screen_stack[0]

        def put(name: str, *parts: str | tuple[str, str]) -> None:
            home.query_one(f"#{name}", Static).update(words(*parts))

        broken = data["integrity"]
        put("integrity", seen["integrity"])
        home.query_one("#integrity").set_class(bool(broken), "bad")
        put("alarm", "\n".join(["The record does not add up, so nothing in it is trusted", *broken]))
        home.query_one("#alarm").set_class(bool(broken), "on")
        put("headline", (seen["headline"][0], "bold"), (seen["headline"][1], "bold $accent"))
        put("subline", seen["subline"])

        waiting = [p for p in seen["proposals"] if p["state"] == "Waiting"]
        decided = [p for p in seen["proposals"] if p["state"] != "Waiting"]
        home.query_one("#tabs", TabbedContent).get_tab("waiting").label = Content(f"Waiting ({len(waiting)})")
        put(
            "waiting-note",
            "The label says what you would approve. Filled: it is put to use. In brackets: nothing your agent uses changes yet. Enter opens one."
            if waiting
            else "Nothing is waiting. A proposal appears when the same failure shows up in two separate sessions.",
        )
        put("decided-note", "Enter opens one. It says what is left to do, and an approval can be revoked there." if decided else "You have not decided anything yet.")
        self.rows("waiting-list", [(p["id"], words(badge(p["kind"]), (f"  {p['kind']['effect']}\n", "dim"), (p["title"], "bold"), "\n", (f"{p['short']}\n", "dim"))) for p in waiting])
        self.rows("decided-list", [(p["id"], words(badge(p["kind"]), f"  {p['state']}", (f"  {p['kind']['effect']}\n", "dim"), (p["title"], "bold"), "\n", (f"{p['short']}\n", "dim"))) for p in decided])

        put("problems-note", seen["chartnote"])
        sessions = data["sessions"][-60:]
        rows = []
        for n, p in enumerate(seen["rows"]):
            hits = set(p["tasks"])
            strip = [("█", "$accent" if p["recurring"] else "$foreground 60%") if s["task_id"] in hits else ("·", "dim") for s in sessions]
            rows.append((f"{p['proposal'] or ''}#{n}", words((p["title"], "bold" if p["recurring"] else ""), (f"  {p['count']}" + ("" if p["recurring"] else ", not recurring") + "\n", "dim"), *strip, "\n")))
        self.rows("problems-list", rows)

        mine: list[str | tuple[str, str]] = [("Yours to fix\n", "bold"), (seen["yoursnote"] + "\n\n", "dim")]
        for p in seen["yours"]:
            hits = set(p["tasks"])
            mine += [(p["state"], "dim" if p["quiet"] else "bold $warning"), "  ", (p["title"], "" if p["quiet"] else "bold"), "\n"]
            mine += [("█", "$foreground 60%" if p["quiet"] else "$accent") if s["task_id"] in hits else ("·", "dim") for s in sessions]
            mine += [f"\n{p['seen']}\n", ("What you can do: ", "bold $primary"), p["suggestion"], "\n"]
            for entry in p["log"]:
                said = " ".join(" ".join(text for _, text in entry["texts"]).split())
                mine.append((f"  {entry['note']}{said[:160]}{'…' if len(said) > 160 else ''}\n", "dim"))
            mine.append("\n")
        put("yours-text", *mine)
        home.query_one("#tabs", TabbedContent).get_tab("yours").label = Content(f"Yours ({sum(not p['quiet'] for p in seen['yours'])})")

        use: list[str | tuple[str, str]] = []
        for name, title in (("skills", "Skills in use"), ("servers", "Servers in use"), ("knowledge", "Approved knowledge")):
            use += [(f"{title}\n", "bold"), *(part for text, more in seen[name] for part in (f"  {text}\n", (f"  {more}\n" if more else "", "dim"))), "\n"]
        put("use-text", *use, ("In memory\n", "bold"), *(f"  {count:>5}  {name}\n" for name, count in seen["memory"]))
        lines: list[str | tuple[str, str]] = []
        for part in seen["results"]:
            lines.append((f"{part['head']}\n", "bold"))
            for text, more in part["items"]:
                lines += [f"  {text}\n", *((f"    {row}\n", "dim") for row in more.split("\n") if row)]
            lines.append("\n")
        put("results-text", *lines)
        put("activity-text", *(part for text, at in seen["activity"] for part in (f"{text}\n", (f"{datetime.fromisoformat(at).astimezone():%Y-%m-%d %H:%M:%S}\n\n", "dim"))))

        passkeys = data["passkeys"]
        home.query_one("#make").display = not data["key"]
        home.query_one("#change").display = bool(data["key"])
        home.query_one("#passkeys").display = bool(passkeys)
        put(
            "keynote",
            "You approve here with your passphrase. Passkeys work only in the browser, and you add them on the review page (aef ui up)." + (" Enter on a passkey removes it." if passkeys else "")
            if data["key"]
            else "Make your owner key first. Nothing can be approved without it. Do this now, before an agent on this machine could. There is no way to recover the passphrase.",
        )
        self.rows("passkeys", [(p["id"], words(f"Passkey {n}, added {datetime.fromisoformat(p['added']).astimezone():%Y-%m-%d %H:%M}")) for n, p in enumerate(passkeys, 1)])

    def rows(self, name: str, rows: list[tuple[str, Content]]) -> None:
        """Fill a list and keep the cursor on the same row."""
        box = self.screen_stack[0].query_one(f"#{name}", OptionList)
        place = box.highlighted
        before = box.get_option_at_index(place).id if place is not None else None
        box.set_options([Option(text, id=key) for key, text in rows])
        if rows:
            box.highlighted = next((n for n, (key, _) in enumerate(rows) if key == before), 0)

    def open(self, proposal: str) -> None:
        self.push_screen(Proposal(self.service, proposal))

    @on(OptionList.OptionSelected)
    def chosen(self, event: OptionList.OptionSelected) -> None:
        key = event.option_id or ""
        if event.option_list.id == "passkeys":
            self.remove_passkey(key, event.option_index + 1)
        elif proposal := key.split("#")[0]:
            # pi-lens-ignore: python-path-traversal -- opens a view, not a file
            self.open(proposal)
        else:
            self.notify("Nothing is proposed for this one.")

    def ask(self, head: str, text: str, button: str, fields: list[str], do: Callable[[dict[str, str]], Any]) -> None:
        def after(done: Any) -> None:
            if done:
                self.notify("Done.")
                self.load()

        self.push_screen(Ask(head, text, button, fields, do), after)

    def remove_passkey(self, passkey: str, number: int) -> None:
        text = "It can no longer approve anything here. Your browser or device keeps its own copy until you delete it there."
        self.ask(f"Remove passkey {number}", text, "Remove it", ["passphrase"], lambda v: self.service.remove_passkey(v["passphrase"], passkey))

    @on(Button.Pressed, "#make")
    def make_key(self) -> None:
        self.ask("Make your owner key", "There is no way to recover the passphrase.", "Make the key", ["fresh", "again"], lambda v: self.service.create_key(v["fresh"]))

    @on(Button.Pressed, "#change")
    def change(self) -> None:
        text = "Your key and everything you approved stay the same. The old passphrase stops working."
        self.ask("Change passphrase", text, "Change it", ["passphrase", "fresh", "again"], lambda v: self.service.set_passphrase(v["passphrase"], v["fresh"]))
