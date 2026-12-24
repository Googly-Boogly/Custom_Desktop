"""GTK4/libadwaita dashboard. Document text only ever reaches Gtk.Label.set_text()."""
import re
import threading
from datetime import datetime, timedelta
from pathlib import Path

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Adw, Gdk, Gio, GLib, Gtk  # noqa: E402

from . import APP_ID, config, parse, sync  # noqa: E402

ROOT = Path(__file__).resolve().parent
SECTION_CARDS = (("priorities", "Top priorities", "morning"), ("schedule", "Schedule", "morning"),
                 ("accomplishments", "Accomplishments", "nightly"), ("next", "Next steps", "nightly"))


def day(d):
    return f"{d:%A, %B} {d.day}, {d.year}"


def clock(dt):
    return dt.strftime("%I:%M %p").lstrip("0")


def label(text, *classes, **props):
    w = Gtk.Label(xalign=0, wrap=True, **props)
    w.set_use_markup(False)
    w.set_text(text)
    for c in classes:
        w.add_css_class(c)
    return w


def vbox(spacing=8, *classes, **props):
    b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing, **props)
    for c in classes:
        b.add_css_class(c)
    return b


def block_text(b):
    if b.kind == "check":
        return ("✓  " if b.done else "○  ") + b.text
    return "•  " + b.text if b.kind == "bullet" else b.text


def demo_entries():
    now = datetime.now().astimezone()
    out = {}
    for kind in config.KINDS:
        text = (ROOT.parent / "samples" / f"{kind}.md").read_text("utf-8")
        text = text.replace("{today}", day(now)).replace("{nightly}", day(now - timedelta(days=1)))
        out[kind] = {"id": "", "text": text, "modified": now.isoformat(), "fetched": now.isoformat()}
    return out


class Window(Adw.ApplicationWindow):
    def __init__(self, app):
        super().__init__(application=app, title="Iris", default_width=1180, default_height=860)
        self.app = app
        self.add_css_class("iris")
        self.set_size_request(360, 400)
        header = Adw.HeaderBar()
        self.refresh_button = Gtk.Button(label="Refresh")
        self.refresh_button.connect("clicked", lambda *_: app.refresh())
        header.pack_end(self.refresh_button)
        self.time = label("", "clock")
        self.day = label("", "day")
        self.status = label("", "meta")
        top = vbox(2)
        for w in (self.time, self.day, self.status):
            top.append(w)
        self.cards = Gtk.Box(spacing=16, homogeneous=True)
        self.briefs = Gtk.Box(spacing=16, homogeneous=True)
        page = vbox(20, margin_top=8, margin_bottom=24, margin_start=24, margin_end=24)
        for w in (top, self.cards, self.briefs):
            page.append(w)
        view = Adw.ToolbarView(content=Gtk.ScrolledWindow(
            child=Adw.Clamp(child=page, maximum_size=1700, tightening_threshold=1500),
            hscrollbar_policy=Gtk.PolicyType.NEVER))
        view.add_top_bar(header)
        self.set_content(view)
        narrow = Adw.Breakpoint.new(Adw.BreakpointCondition.parse("max-width: 860px"))
        for box in (self.cards, self.briefs):
            narrow.add_setter(box, "orientation", Gtk.Orientation.VERTICAL)
            narrow.add_setter(box, "homogeneous", False)
        self.add_breakpoint(narrow)
        self.timer = 0
        self.connect("map", self.tick)
        self.connect("unmap", self.stop_clock)
        self.connect("close-request", self.on_close)
        self.render()

    def on_close(self, *_):
        if self.app.background:
            self.set_visible(False)
            return True
        return False

    def stop_clock(self, *_):
        if self.timer:
            GLib.source_remove(self.timer)
            self.timer = 0

    def tick(self, *_):
        self.stop_clock()
        now = datetime.now().astimezone()
        self.time.set_text(clock(now))
        self.day.set_text(day(now))
        self.show_status()
        self.render_if_date_logic_changed(now)
        self.timer = GLib.timeout_add_seconds(61 - now.second, self.on_timer)

    def on_timer(self):
        self.timer = 0
        self.tick()
        return GLib.SOURCE_REMOVE

    def render_if_date_logic_changed(self, now):
        key = tuple(parse.expected_date(k, now) for k in config.KINDS)
        if key != self.expected:
            self.render()

    def show_status(self):
        app = self.app
        times = [e["fetched"] for e in app.entries.values()]
        parts = []
        if app.demo:
            parts.append("Sample data")
        elif app.busy:
            parts.append("Refreshing…")
        elif app.paused:
            parts.append("Automatic refresh is paused")
        if app.error:
            parts.append(app.error + (". Showing the saved copy" if app.entries else ""))
        if times:
            oldest = parse.parse_time(min(times)).astimezone()
            mins = max(0, int((datetime.now().astimezone() - oldest).total_seconds() // 60))
            age = f"{mins} min" if mins < 60 else f"{mins // 60} h" if mins < 2880 else f"{mins // 1440} days"
            parts.append(f"Last successful refresh {oldest:%b} {oldest.day}, {clock(oldest)} ({age} ago)")
        else:
            parts.append("No successful refresh yet")
        self.status.set_text("  ·  ".join(parts))
        self.refresh_button.set_sensitive(not app.busy and not app.demo)

    def render(self):
        now = datetime.now().astimezone()
        self.expected = tuple(parse.expected_date(k, now) for k in config.KINDS)
        for box in (self.cards, self.briefs):
            while child := box.get_first_child():
                box.remove(child)
        info = {}
        for kind, e in self.app.entries.items():
            items = parse.blocks(e["text"])
            when, stated = parse.briefing_date(items, parse.parse_time(e["modified"]))
            info[kind] = (items, parse.sections(items), when, stated)
        for key, title, preferred in SECTION_CARDS:
            other = "nightly" if preferred == "morning" else "morning"
            kind = next((k for k in (preferred, other) if k in info and info[k][1].get(key)), None)
            self.cards.append(self.section_card(title, preferred, kind, info, key))
        for kind in config.KINDS:
            self.briefs.append(self.brief_card(kind, info.get(kind), now))
        self.show_status()

    def section_card(self, title, colour, kind, info, key):
        card = vbox(8, "card", colour, hexpand=True)
        card.append(label(title, "section"))
        if not kind:
            card.append(label("Nothing listed", "meta"))
            return card
        when = info[kind][2]
        card.append(label(f"From {kind}, {when:%b} {when.day}", "meta"))
        for b in info[kind][1][key]:
            card.append(label(block_text(b), "body"))
        return card

    def brief_card(self, kind, data, now):
        card = vbox(10, "card", kind, hexpand=True)
        head = Gtk.Box(spacing=10)
        head.append(label(config.TITLES[kind].removeprefix("Iris "), "title", hexpand=True))
        card.append(head)
        if data:
            items, _, when, stated = data
            stale = parse.is_stale(kind, when, now)
            badge = label("Stale" if stale else "Current", "badge", "warn" if stale else "fresh",
                          valign=Gtk.Align.CENTER)
            badge.set_wrap(False)
            head.append(badge)
            note = "" if stated else " (from the file's last edit)"
            card.append(label(day(when) + note, "meta"))
            if status := parse.update_status(items):
                card.append(label(status, "meta"))
            for b in items:
                if b.text.casefold() == config.TITLES[kind].casefold() or b.text == status or (
                        b.kind != "bullet" and re.fullmatch(
                            r"date\s*:.{0,40}|(morning|evening|nightly) briefing\W+[\d/-]+", b.text, re.I)):
                    continue  # already shown above
                card.append(label(block_text(b), "section" if b.kind == "heading" else "body",
                                  selectable=True, focusable=False))
        else:
            card.append(label("No saved copy yet.", "body"))
        entry = self.app.cfg["files"].get(kind)
        button = Gtk.Button(label="Open in Google Docs", halign=Gtk.Align.START, sensitive=bool(entry))
        if entry:
            url = config.web_url(entry)
            button.connect("clicked", lambda *_: Gtk.UriLauncher.new(url).launch(self, None, None))
        card.append(button)
        return card


class App(Adw.Application):
    def __init__(self, demo=False, background=False):
        flags = Gio.ApplicationFlags.NON_UNIQUE if demo else Gio.ApplicationFlags.DEFAULT_FLAGS
        super().__init__(application_id=APP_ID, flags=flags)
        self.demo, self.background, self.start_hidden = demo, background, background
        self.window, self.busy, self.error = None, False, ""
        self.failures, self.timer = 0, 0
        self.cfg = {"files": {}, "paused": False} if demo else config.load()
        self.entries = demo_entries() if demo else sync.read_cache(self.cfg)

    @property
    def paused(self):
        return self.cfg["paused"]

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.get_style_manager().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        css = Gtk.CssProvider()
        css.load_from_path(str(ROOT / "style.css"))
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(), css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        for name, keys, fn in (("refresh", ["<Control>r", "F5"], self.refresh),
                               ("quit", ["<Control>q"], self.quit)):
            action = Gio.SimpleAction.new(name, None)
            action.connect("activate", lambda *_, fn=fn: fn())
            self.add_action(action)
            self.set_accels_for_action("app." + name, keys)
        if self.background:
            self.hold()
        if not self.demo:
            self.auto_refresh()

    def do_activate(self):
        if self.start_hidden:
            self.start_hidden = False
            return
        if not self.window:
            self.window = Window(self)
            self.window.connect("destroy", lambda *_: setattr(self, "window", None))
        self.window.present()

    def auto_refresh(self):
        self.timer = 0
        try:
            self.cfg = config.load()  # picks up pause, resume and a new connection
        except (OSError, ValueError):
            self.error = "The configuration file is not valid"
            self.cfg = {**self.cfg, "paused": True}
        if self.paused:
            self.schedule()
            if self.window:
                self.window.show_status()
        else:
            self.refresh()
        return GLib.SOURCE_REMOVE

    def schedule(self):
        if self.timer:
            GLib.source_remove(self.timer)
        normal = self.cfg.get("refresh_minutes", 15) * 60
        self.timer = GLib.timeout_add_seconds(
            sync.retry_delay(self.failures, normal), self.auto_refresh)

    def refresh(self):
        if self.busy or self.demo:
            return
        self.busy = True
        if self.window:
            self.window.show_status()
        cfg, entries = self.cfg, dict(self.entries)

        def work():
            GLib.idle_add(self.finished, *sync.refresh(cfg, entries))
        threading.Thread(target=work, daemon=True).start()

    def finished(self, entries, changed, error):
        self.busy, self.entries, self.error = False, entries, error
        self.failures = self.failures + 1 if error else 0
        self.schedule()
        if self.window:
            self.window.render()
        if changed and not (self.window and self.window.is_active()):
            n = Gio.Notification.new("Iris briefing updated")  # never any content
            n.set_priority(Gio.NotificationPriority.LOW)
            self.send_notification("briefing", n)
        return GLib.SOURCE_REMOVE
