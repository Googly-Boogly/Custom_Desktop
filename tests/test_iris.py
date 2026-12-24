import re
import stat
import threading
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

import pytest

from iris_workstation import config, desktop, drive, modes, oauth, parse, sync

M, N, X = "m" * 30, "n" * 30, "x" * 30
MOD = datetime(2026, 12, 24, 6, 5, tzinfo=parse.CENTRAL)


def at(h, m=0):
    return datetime(2026, 12, 24, h, m, tzinfo=parse.CENTRAL)


# --- parsing ---
def test_sections_and_markup_removed():
    items = parse.blocks(
        "# Iris Morning Briefing\n**Priorities**\n1\\. Ship **it**\n- [x] [link](https://e.vil)\n"
        "## Schedule\n| Time | Item |\n|:--|--:|\n| 9 | Write |\n## Other\nhello")
    s = parse.sections(items)
    assert [b.text for b in s["priorities"]] == ["1. Ship it", "link"]
    assert s["priorities"][1].done
    assert [b.text for b in s["schedule"]] == ["9  ·  Write"]
    assert "hello" not in str(s)


def test_subheading_stays_in_section_and_tomorrow_is_next():
    s = parse.sections(parse.blocks("## Tomorrow's priorities\n### Work\n- a\n## Else\n- b"))
    assert [b.text for b in s["next"]] == ["Work", "a"] and "priorities" not in s


def test_plain_text_headings():
    s = parse.sections(parse.blocks("NEXT STEPS\n- a\nAccomplishments:\n- b"))
    assert s["next"][0].text == "a" and s["accomplishments"][0].text == "b"


def test_iris_layout():
    items = parse.blocks(
        "Iris Morning Briefing\n\nMORNING BRIEFING — 2026-12-24  \nUpdated: 6:00 a.m. Central  \n"
        "Weather: mild  \nPriorities  \n• Write: draft two pages  \n• Finish (not yet confirmed).  \n"
        "Schedule: Work 9:00–11:00 a.m.; walk at 5 p.m. Tomorrow is open.\n\n"
        "Source file check: all done in Some\\_Folder.")
    s = parse.sections(items)
    assert [b.text for b in s["priorities"]] == ["Write: draft two pages", "Finish (not yet confirmed)."]
    assert [b.text for b in s["schedule"]] == ["Work 9:00–11:00 a.m.; walk at 5 p.m. Tomorrow is open."]
    assert set(s) == {"priorities", "schedule"}
    assert parse.update_status(items) == "Updated: 6:00 a.m. Central"


def test_sentences_are_not_headings():
    text = "Status: Pending. Confirmed accomplishments come later.\nI am done with the schedule today."
    assert all(b.kind == "para" for b in parse.blocks(text))


def test_invisible_characters_removed():
    assert parse.clean("a\u202eb\x1b[31m\u200bc") == "ab[31mc"


@pytest.mark.parametrize("text,want", [
    ("**Date:** December 23, 2026", (date(2026, 12, 23), True)),
    ("2026-12-22", (date(2026, 12, 22), True)),
    ("12/21/2026", (date(2026, 12, 21), True)),
    ("# Briefing for Dec 20", (date(2026, 12, 20), True)),
    ("Dentist on Dec 29", (date(2026, 12, 24), False)),
    ("2026-99-99", (date(2026, 12, 24), False)),
])
def test_briefing_date(text, want):
    assert parse.briefing_date(parse.blocks(text), MOD) == want


def test_staleness():
    today, yesterday = date(2026, 12, 24), date(2026, 12, 23)
    assert not parse.is_stale("morning", yesterday, at(6, 10))
    assert parse.is_stale("morning", yesterday, at(6, 20))
    assert not parse.is_stale("nightly", yesterday, at(19, 0))
    assert parse.is_stale("nightly", yesterday, at(20))
    assert not parse.is_stale("nightly", today, at(20))


# --- Drive ---
class Reply:
    def __init__(self, status=200, body=b"{}"):
        self.status_code, self.body = status, body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def iter_content(self, n):
        yield self.body


class GetOnly:
    """Has no post, put, patch or delete, so any write attempt fails."""
    def __init__(self, reply=None):
        self.reply, self.calls = reply or Reply(), []

    def get(self, url, **kw):
        self.calls.append((url, kw))
        return self.reply


def test_only_allowlisted_ids_reach_the_network():
    s = GetOnly()
    d = drive.ReadOnlyDrive([M], "t", s)
    for bad in (X, "../files", M + "/../" + X, ""):
        with pytest.raises(drive.NotAllowed):
            d.metadata(bad)
    assert not s.calls
    d.metadata(M)
    d.text(M, config.DOC_MIME)
    assert [u for u, _ in s.calls] == [drive.BASE + M, drive.BASE + M + "/export"]
    assert all(kw["allow_redirects"] is False for _, kw in s.calls)


@pytest.mark.parametrize("status,err", [(401, drive.AuthNeeded), (302, drive.DriveError),
                                        (404, drive.DriveError), (500, drive.DriveError)])
def test_http_errors(status, err):
    with pytest.raises(err):
        drive.ReadOnlyDrive([M], "t", GetOnly(Reply(status))).metadata(M)


def test_size_limit():
    d = drive.ReadOnlyDrive([M], "t", GetOnly(Reply(body=b"x" * (drive.MAX_BYTES + 1))))
    with pytest.raises(drive.DriveError, match="larger"):
        d.text(M, "text/plain")


def test_source_requests_only_the_per_file_scope():
    src = "".join(p.read_text() for p in Path(drive.__file__).parent.glob("*.py"))
    assert set(re.findall(r"googleapis\.com/auth/[\w.]+", src)) == {"googleapis.com/auth/drive.file"}


# --- OAuth ---
class Named:
    def __init__(self, names):
        self.names = names

    def metadata(self, i):
        return {"name": self.names[i], "mimeType": config.DOC_MIME}


def test_match_files():
    names = {M: "Iris Morning Briefing", N: "Iris Nightly Briefing", X: "Another File"}
    assert oauth.match_files(Named(names), [N, M])["morning"]["id"] == M
    for ids in ([M], [M, X], [M, N, X], []):
        with pytest.raises(drive.DriveError):
            oauth.match_files(Named(names), ids)


def test_auth_url():
    q = parse_qs(urlsplit(oauth.auth_url("c", "http://127.0.0.1:1/callback", "s", "h")).query)
    assert q["scope"] == [oauth.SCOPE] and q["trigger_onepick"] == ["true"]
    assert q["code_challenge_method"] == ["S256"]


def test_callback_is_loopback_and_checks_state():
    cb, got = oauth.Callback("right"), {}
    assert cb.server.server_address[0] == "127.0.0.1"
    t = threading.Thread(target=lambda: got.update(cb.wait(10)))
    t.start()
    with pytest.raises(urllib.error.HTTPError):
        urllib.request.urlopen(cb.redirect + "?state=wrong&code=bad", timeout=5)
    urllib.request.urlopen(cb.redirect + "?state=right&code=good", timeout=5).read()
    t.join(10)
    assert got["code"] == "good"


# --- sync ---
CFG = {"client_id": "c", "paused": False, "refresh_minutes": 15,
       "files": {"morning": {"id": M, "mime": config.DOC_MIME},
                 "nightly": {"id": N, "mime": config.DOC_MIME}}}


class Fake:
    def __init__(self, fail=()):
        self.fail, self.reads = fail, 0

    def metadata(self, i):
        if i in self.fail:
            raise drive.DriveError("Offline: could not reach Google")
        return {"modifiedTime": "2026-12-24T12:00:00.000Z"}

    def text(self, i, mime):
        self.reads += 1
        return "hello"


def test_refresh_cache_and_offline():
    f = Fake()
    entries, changed, err = sync.refresh(CFG, {}, lambda c: f)
    assert set(changed) == set(config.KINDS) and not err and f.reads == 2
    assert stat.S_IMODE(sync.cache_path("morning").stat().st_mode) == 0o600
    assert stat.S_IMODE(config.cache_dir().stat().st_mode) == 0o700
    assert sync.read_cache(CFG) == entries
    again, changed, _ = sync.refresh(CFG, entries, lambda c: f)
    assert not changed and f.reads == 2  # unchanged files are not downloaded again
    kept, _, err = sync.refresh(CFG, again, lambda c: Fake(fail=(M, N)))
    assert kept == again and "Offline" in err


def test_unexpected_errors_do_not_leak():
    def boom(cfg):
        raise RuntimeError("secret-token")
    assert "secret-token" not in sync.refresh(CFG, {}, boom)[2]


def test_cache_for_another_file_is_ignored():
    sync.refresh(CFG, {}, lambda c: Fake())
    other = {**CFG, "files": {**CFG["files"], "morning": {"id": X, "mime": config.DOC_MIME}}}
    assert set(sync.read_cache(other)) == {"nightly"}


def test_backoff():
    delays = [sync.retry_delay(n, 900) for n in range(9)]
    assert delays[0] == 900 and delays[1:] == sorted(delays[1:]) and delays[-1] == 3600


def test_config_rejects_bad_id():
    config.write_private(config.config_dir() / "config.json", '{"files":{"morning":{"id":"../x"}}}')
    with pytest.raises(ValueError):
        config.load()


# --- modes, settings, install ---
def test_modes_never_duplicate():
    steps = modes.plan("engineering", {"pycharm", "gnome-terminal-", "firefox"})
    assert {a for a, _ in steps} == {"skip"}
    assert ("start", "spotify_spotify.desktop") in modes.plan("leisure", set())


def test_settings_apply_and_rollback(tmp_path):
    from gi.repository import Gio
    quiet = lambda *_: None  # noqa: E731
    assert Gio.SettingsBackend.get_default().__gtype__.name == "GMemorySettingsBackend"
    iface = Gio.Settings.new("org.gnome.desktop.interface")
    iface.set_string("accent-color", "orange")
    before = [(s, k, old.print_(True)) for s, _, k, old, _ in desktop.changes() if old]
    assert desktop.apply(say=quiet) == 0 and iface.get_string("accent-color") == "orange"
    assert desktop.apply(yes=True, say=quiet) == 1  # no wallpaper installed yet
    desktop.wallpaper_dir().mkdir(parents=True)
    (desktop.wallpaper_dir() / "rotation-old.xml").touch()
    assert desktop.apply(yes=True, say=quiet) == 0
    assert iface.get_string("accent-color") == "teal"
    desktop.point_at_slideshow(desktop.wallpaper_dir() / "rotation-new.xml")
    background = Gio.Settings.new("org.gnome.desktop.background")
    assert background.get_string("picture-uri-dark").endswith("/iris/rotation-new.xml")
    assert desktop.uninstall(yes=True, say=quiet) == 1  # rollback has to come first
    assert desktop.rollback(yes=True, say=quiet) == 0
    assert [(s, k, old.print_(True)) for s, _, k, old, _ in desktop.changes() if old] == before


def test_install_is_reversible(tmp_path, monkeypatch):
    quiet = lambda *_: None  # noqa: E731
    for name in ("Cyberpunk2.webp", "cyberpunk1.jpeg", "cyberpunk10.PNG", "private.jpg"):
        (tmp_path / name).touch()
    monkeypatch.setattr(desktop.GLib, "get_user_special_dir", lambda d: str(tmp_path))
    assert desktop.install(say=quiet) == 0 and not config.data_home().exists()
    assert desktop.install(True, True, quiet) == 0 and desktop.autostart_path().exists()
    show = ElementTree.parse(desktop.slideshow_path())
    assert [Path(e.text).name for e in show.iter("file")] == ["1.jpeg", "2.webp", "10.png"]
    assert all(Path(e.text).exists() for e in show.iter("file"))
    first = desktop.slideshow_path()
    (tmp_path / "cyberpunk1.jpeg").unlink()
    assert desktop.install(True, True, quiet) == 0
    assert {p.name for p in desktop.wallpaper_dir().iterdir()} == {
        "2.webp", "10.png", desktop.slideshow_path().name}
    assert desktop.slideshow_path() != first  # a reused name would keep the old pictures
    assert desktop.uninstall(True, quiet) == 0
    assert not [p for p in config.data_home().rglob("*") if p.is_file()]
    assert not desktop.autostart_path().exists()


def _lum(h):
    c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [v / 12.92 if v <= .03928 else ((v + .055) / 1.055) ** 2.4 for v in c]
    return .2126 * c[0] + .7152 * c[1] + .0722 * c[2]


@pytest.mark.parametrize("fg,bg", [
    ("#F0F4FF", "#080B12"), ("#F0F4FF", "#151B29"), ("#00E5FF", "#151B29"), ("#FF2E93", "#151B29"),
    ("#B8C2DA", "#151B29"), ("#7DF3FF", "#0B3A44"), ("#FFC2DC", "#4A1030"), ("#F0F4FF", "#222B40")])
def test_contrast_meets_wcag_aa(fg, bg):
    a, b = sorted((_lum(fg), _lum(bg)), reverse=True)
    assert (a + .05) / (b + .05) >= 4.5
