import argparse
import sys

from . import config
from .modes import MODES


def main(argv=None):
    p = argparse.ArgumentParser(prog="iris", description="Iris Workstation")
    sub = p.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dashboard", help="open the dashboard")
    d.add_argument("--demo", action="store_true", help="sample data, no network")
    d.add_argument("--background", action="store_true", help="start hidden and keep refreshing")
    c = sub.add_parser("connect", help="choose the two files in Google")
    c.add_argument("--client", required=True, help="Desktop app OAuth client JSON")
    sub.add_parser("disconnect", help="revoke access, forget the sign-in and delete the cache")
    sub.add_parser("status", help="show state, without content")
    sub.add_parser("pause", help="stop automatic refresh")
    sub.add_parser("resume", help="restart automatic refresh")
    m = sub.add_parser("mode", help="start a mode's missing apps")
    m.add_argument("name", choices=MODES)
    m.add_argument("--links", action="store_true", help="also open its folders and web pages")
    m.add_argument("--dry-run", action="store_true")
    m.add_argument("--force", action="store_true", help="ignore the free memory check")
    s = sub.add_parser("settings", help="preview, apply or roll back GNOME settings")
    s.add_argument("action", choices=("apply", "rollback"))
    s.add_argument("--yes", action="store_true")
    i = sub.add_parser("install", help="add launchers and wallpapers for your user")
    i.add_argument("--autostart", action="store_true")
    i.add_argument("--yes", action="store_true")
    u = sub.add_parser("uninstall", help="remove what install added")
    u.add_argument("--yes", action="store_true")
    a = p.parse_args(argv)
    try:
        return run(a) or 0
    except KeyboardInterrupt:
        return 130
    except Exception as e:
        from .drive import DriveError
        from .tokens import KeyringError
        known = isinstance(e, (DriveError, KeyringError, OSError, ValueError))
        print(f"iris: {e if known else type(e).__name__}", file=sys.stderr)
        return 1


def run(a):
    if a.cmd == "dashboard":
        from .app import App
        return App(a.demo, a.background).run(["iris"])
    if a.cmd == "mode":
        from .modes import run as run_mode
        return run_mode(a.name, a.links, a.dry_run, a.force)
    if a.cmd in ("settings", "install", "uninstall"):
        from . import desktop
        if a.cmd == "settings":
            return (desktop.apply if a.action == "apply" else desktop.rollback)(a.yes)
        if a.cmd == "install":
            return desktop.install(a.yes, a.autostart)
        return desktop.uninstall(a.yes)
    if a.cmd == "connect":
        from gi.repository import Gio
        from .oauth import connect
        return connect(a.client, lambda u: Gio.AppInfo.launch_default_for_uri(u, None))
    if a.cmd == "disconnect":
        return disconnect()
    cfg = config.load()
    if a.cmd in ("pause", "resume"):
        cfg["paused"] = a.cmd == "pause"
        config.save(cfg)
        print("Automatic refresh " + ("paused" if cfg["paused"] else "resumed")
              + " (an open dashboard notices at its next scheduled refresh)")
        return 0
    from . import sync
    cached = sync.read_cache(cfg)
    print("connected:", "yes" if len(cfg["files"]) == 2 else "no")
    print("paused:   ", "yes" if cfg["paused"] else "no")
    for kind in config.KINDS:
        print(f"{kind + ':':10}", "saved copy from " + cached[kind]["fetched"]
              if kind in cached else "no saved copy")
    return 0


def disconnect():
    from . import oauth, sync, tokens
    from .drive import DriveError
    creds = tokens.load()
    if creds:
        try:
            oauth.revoke(creds["refresh_token"])
        except DriveError:
            print("Could not revoke online. Remove access at myaccount.google.com/permissions")
        tokens.clear()
    sync.clear_cache()
    cfg = config.load()
    cfg.update(client_id="", files={})
    config.save(cfg)
    print("Sign-in and saved briefings removed.")
