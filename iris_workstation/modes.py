"""Workspace modes: start missing apps, never close or duplicate anything."""
import os
from pathlib import Path

from . import config

MIN_FREE_MB = 2500
FIREFOX = ("firefox_firefox.desktop", ("firefox",))
TERMINAL = ("org.gnome.Terminal.desktop", ("gnome-terminal-",))
PYCHARM = ("pycharm_pycharm.desktop", ("pycharm",))

# (desktop file, process names). Linux truncates process names to 15 characters.
MODES = {
    "research": {"workspace": 1, "name": "Research",
                 "apps": [FIREFOX, TERMINAL, ("org.gnome.Papers.desktop", ("papers",))],
                 "open": []},
    "engineering": {"workspace": 2, "name": "Engineering",
                    "apps": [PYCHARM, TERMINAL, FIREFOX], "open": []},
    "personal": {"workspace": 3, "name": "Personal",
                 "apps": [("local.iris.Workstation.desktop", ()), FIREFOX,
                          ("org.gnome.Calendar.desktop", ("gnome-calendar",))],
                 "open": ["https://drive.google.com/", "https://calendar.google.com/"]},
    "leisure": {"workspace": 4, "name": "Leisure",
                "apps": [FIREFOX, ("spotify_spotify.desktop", ("spotify",)),
                         ("discord_discord.desktop", ("Discord",))], "open": []},
}


def running_names():
    names = set()
    for p in Path("/proc").iterdir():
        try:
            if p.name.isdigit() and p.stat().st_uid == os.getuid():
                names.add((p / "comm").read_text().strip())
        except OSError:
            pass
    return names


def free_mb():
    for line in Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemAvailable:"):
            return int(line.split()[1]) // 1024
    return 0


def plan(mode, running, links=False):
    """Return [(action, target)], action being 'start', 'skip' or 'open'."""
    steps = [("skip" if any(n[:15] in running for n in names) else "start", app)
             for app, names in MODES[mode]["apps"]]
    targets = list(MODES[mode]["open"])
    if mode == "research" and (folder := config.load()["research_folder"]):
        targets.append(Path(folder).expanduser().as_uri())
    return steps + [("open", u) for u in targets if links]


def run(mode, links=False, dry_run=False, force=False, say=print):
    steps = plan(mode, running_names(), links)
    for action, target in steps:
        say(f"{action:5}  {target}" + ("  (already running)" if action == "skip" else ""))
    if dry_run:
        say("Dry run: nothing was started.")
        return 0
    if (free := free_mb()) < MIN_FREE_MB and not force and any(a != "skip" for a, _ in steps):
        say(f"Only {free} MB of memory is free, so nothing was started (this protects running "
            "experiments). Use --force to override.")
        return 1
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib
    failed = 0
    for action, target in steps:
        try:
            if action == "start":
                info = Gio.DesktopAppInfo.new(target)
                if not info:
                    raise ValueError
                info.launch([], None)
            elif action == "open":
                Gio.AppInfo.launch_default_for_uri(target, None)
        except (GLib.Error, TypeError, ValueError):
            say(f"Could not open {target} (is it installed?)")
            failed = 1
    return failed
