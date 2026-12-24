"""Reversible GNOME settings and per-user installation. Everything previews by default."""
import hashlib
import json
import re
import shutil
from pathlib import Path
from xml.sax.saxutils import escape

import gi

gi.require_version("Gio", "2.0")
from gi.repository import Gio, GLib  # noqa: E402

from . import APP_ID, config
from .modes import MODES

PROJECT = Path(__file__).resolve().parent.parent
IRIS = str(PROJECT / "bin" / "iris")
WALLPAPER_NAME = re.compile(r"cyberpunk(\d+)\.(jpe?g|png|webp)", re.I)
ROTATE_MINUTES, FADE_SECONDS = 30, 4
MEDIA = "org.gnome.settings-daemon.plugins.media-keys"
CUSTOM = MEDIA + ".custom-keybinding"
CUSTOM_PATH = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/iris/"


def wallpaper_dir():
    return config.data_home() / "backgrounds" / "iris"


def slideshow_path():
    """The newest installed slideshow, or None."""
    found = sorted(wallpaper_dir().glob("rotation*.xml"), key=lambda p: p.stat().st_mtime)
    return found[-1] if found else None


def point_at_slideshow(path):
    """Update wallpaper settings that already use an Iris slideshow; leave any other alone."""
    for schema in ("org.gnome.desktop.background", "org.gnome.desktop.screensaver"):
        st = _settings(schema)
        for key in ("picture-uri", "picture-uri-dark"):
            if st.props.settings_schema.has_key(key) and _is_ours(st.get_string(key)):
                st.set_string(key, path.as_uri())
    Gio.Settings.sync()


def _is_ours(uri):
    return uri.startswith(wallpaper_dir().as_uri() + "/")


def slideshow(paths):
    """GNOME's own slideshow format: no extension, timer or background process."""
    out = ["<background>", "  <starttime><year>2026</year><month>1</month><day>1</day>"
           "<hour>0</hour><minute>0</minute><second>0</second></starttime>"]
    for here, after in zip(paths, paths[1:] + paths[:1]):
        a, b = escape(str(here)), escape(str(after))
        out.append(f"  <static><duration>{ROTATE_MINUTES * 60 - FADE_SECONDS}.0</duration>"
                   f"<file>{a}</file></static>")
        out.append(f'  <transition type="overlay"><duration>{FADE_SECONDS}.0</duration>'
                   f"<from>{a}</from><to>{b}</to></transition>")
    return "\n".join(out + ["</background>", ""])


def wallpaper_files(source):
    """Numbered cyberpunk images in `source`, copied into the user's backgrounds folder."""
    found = sorted((int(m[1]), f) for f in source.iterdir()
                   if (m := WALLPAPER_NAME.fullmatch(f.name)))
    files = {wallpaper_dir() / f"{n}{f.suffix.lower()}": f for n, f in found}
    if files:
        # GNOME Shell caches a slideshow by filename, so changed content needs a new name.
        images = b"".join(hashlib.sha256(f.read_bytes()).digest() for f in files.values())
        text = slideshow(list(files))
        tag = hashlib.sha256(text.encode() + images).hexdigest()[:10]
        files[wallpaper_dir() / f"rotation-{tag}.xml"] = text
    return files


def wanted():
    """[(schema, path or None, key, GVariant)]"""
    s, b, i = (lambda v: GLib.Variant("s", v)), (lambda v: GLib.Variant("b", v)), \
        (lambda v: GLib.Variant("i", v))
    strv = lambda v: GLib.Variant("as", v)  # noqa: E731
    wall = s((slideshow_path() or wallpaper_dir() / "rotation.xml").as_uri())
    dock, wm, bg = ("org.gnome.shell.extensions.dash-to-dock", "org.gnome.desktop.wm.preferences",
                    "org.gnome.desktop.background")
    items = [
        ("org.gnome.mutter", None, "dynamic-workspaces", b(False)),
        (wm, None, "num-workspaces", i(4)),
        (wm, None, "workspace-names", strv([m["name"] for m in MODES.values()])),
        ("org.gnome.desktop.interface", None, "color-scheme", s("prefer-dark")),
        ("org.gnome.desktop.interface", None, "accent-color", s("teal")),
        (bg, None, "picture-uri", wall), (bg, None, "picture-uri-dark", wall),
        (bg, None, "picture-options", s("zoom")), (bg, None, "primary-color", s("#080B12")),
        ("org.gnome.desktop.screensaver", None, "picture-uri", wall),
        # Always visible at full height, with windows stopping at its edge.
        (dock, None, "dock-fixed", b(True)), (dock, None, "extend-height", b(True)),
        (dock, None, "dash-max-icon-size", i(36)),
        (dock, None, "transparency-mode", s("FIXED")),
        (dock, None, "background-opacity", GLib.Variant("d", 0.7)),
    ]
    for m in MODES.values():
        items.append(("org.gnome.desktop.wm.keybindings", None,
                      f"switch-to-workspace-{m['workspace']}",
                      strv([f"<Super><Alt>{m['workspace']}"] +
                           (["<Super>Home"] if m["workspace"] == 1 else []))))
    paths = _settings(MEDIA).get_strv("custom-keybindings")
    items += [
        (CUSTOM, CUSTOM_PATH, "name", s("Iris dashboard")),
        (CUSTOM, CUSTOM_PATH, "command", s(f"'{IRIS}' dashboard")),
        (CUSTOM, CUSTOM_PATH, "binding", s("<Super><Alt>i")),
        (MEDIA, None, "custom-keybindings",
         strv(paths if CUSTOM_PATH in paths else paths + [CUSTOM_PATH])),
    ]
    return items


def _settings(schema, path=None):
    found = Gio.SettingsSchemaSource.get_default().lookup(schema, True)
    if not found:
        return None
    return Gio.Settings.new_with_path(schema, path) if path else Gio.Settings.new(schema)


def changes():
    out = []
    for schema, path, key, value in wanted():
        st = _settings(schema, path)
        if not st or not st.props.settings_schema.has_key(key):
            out.append((schema, path, key, None, value))
        elif not st.get_value(key).equal(value):
            out.append((schema, path, key, st.get_value(key), value))
    return out


def conflicts():
    """Other shortcuts already using the keys we want, in every schema we can read."""
    mine = {f"<super><alt>{n}" for n in (1, 2, 3, 4, "i")}
    source, hits = Gio.SettingsSchemaSource.get_default(), []
    for schema in source.list_schemas(True)[0]:
        st = Gio.Settings.new(schema)
        for key in st.props.settings_schema.list_keys():
            value = st.get_value(key)
            if value.get_type_string() not in ("as", "s"):
                continue
            for v in value.unpack() if value.get_type_string() == "as" else [value.unpack()]:
                norm = v.lower().replace("<alt><super>", "<super><alt>")
                if norm in mine and not key.startswith("switch-to-workspace-"):
                    hits.append(f"{v} is used by {schema} {key}")
    return hits


def backup_path():
    return config.state_dir() / "gnome-backup.json"


def apply(yes=False, say=print):
    todo = changes()
    for schema, path, key, old, new in todo:
        say(f"{schema} {key}\n    {'(not available here)' if old is None else old.print_(False)}"
            f"  ->  {new.print_(False)}")
    for c in conflicts():
        say("CONFLICT: " + c)
    if not yes:
        say("Dry run: nothing was changed. Add --yes to apply.")
        return 0
    if conflicts():
        say("Not applied because of the shortcut conflict.")
        return 1
    if not slideshow_path():
        say("Run 'iris install --yes' first, so the wallpaper exists.")
        return 1
    if backup_path().exists():
        say("A settings backup already exists. Run 'iris settings rollback --yes' first.")
        return 1
    todo = [t for t in todo if t[3] is not None]
    saved = []
    for schema, path, key, _, new in todo:
        user = _settings(schema, path).get_user_value(key)
        saved.append({"schema": schema, "path": path, "key": key,
                      "old": user.print_(True) if user else None, "new": new.print_(True)})
    config.write_private(backup_path(), json.dumps(saved, indent=2))
    ok = all([_settings(s, p).set_value(k, new) for s, p, k, _, new in todo])
    Gio.Settings.sync()
    say(f"Applied. Backup: {backup_path()}" if ok else "Some keys are locked and did not change.")
    return 0 if ok else 1


def rollback(yes=False, say=print):
    try:
        saved = json.loads(backup_path().read_text("utf-8"))
    except FileNotFoundError:
        say("No settings backup: nothing to roll back.")
        return 0
    for e in reversed(saved):
        st = _settings(e["schema"], e["path"])
        now = st.get_value(e["key"])
        if not (now.equal(GLib.Variant.parse(None, e["new"], None, None))
                or now.get_type_string() == "s" and _is_ours(now.get_string())):
            say(f"keep     {e['schema']} {e['key']} (you changed it since)")
            continue
        say(f"restore  {e['schema']} {e['key']}  ->  {e['old'] or '(default)'}")
        if yes and e["old"] is None:
            st.reset(e["key"])
        elif yes:
            st.set_value(e["key"], GLib.Variant.parse(None, e["old"], None, None))
    if yes:
        Gio.Settings.sync()
        backup_path().rename(backup_path().with_suffix(".rolled-back.json"))
        say("Rolled back.")
    else:
        say("Dry run: nothing was changed. Add --yes to roll back.")
    return 0


def _entry(name, comment, args, extra=""):
    return (f'[Desktop Entry]\nType=Application\nName={name}\nComment={comment}\n'
            f'Exec="{IRIS}" {args}\nIcon=user-home-symbolic\nTerminal=false\n'
            f'Categories=Utility;\n{extra}')


def install_files(autostart=False):
    """{destination: text to write, or Path to copy}"""
    apps = config.data_home() / "applications"
    files = {apps / f"{APP_ID}.desktop": _entry(
        "Iris", "Morning and nightly briefings", "dashboard", f"StartupWMClass={APP_ID}\n")}
    for key, m in MODES.items():
        files[apps / f"{APP_ID}.{key}.desktop"] = _entry(
            f"Iris {m['name']} mode", "Start this mode's missing apps", f"mode {key}")
    desktop = Path(GLib.get_user_special_dir(GLib.UserDirectory.DIRECTORY_DESKTOP)
                   or Path.home() / "Desktop")
    files |= wallpaper_files(desktop)
    if autostart:
        files[autostart_path()] = _entry(
            "Iris (background)", "Refresh briefings after login", "dashboard --background",
            "X-GNOME-Autostart-Delay=20\n")
    return files


def autostart_path():
    return config._xdg("XDG_CONFIG_HOME", ".config") / "autostart" / f"{APP_ID}.desktop"


def install(yes=False, autostart=False, say=print):
    files = install_files(autostart)
    show = next((d for d in files if d.suffix == ".xml"), None)
    if not show and not slideshow_path():
        say("No wallpapers found: put cyberpunk1.jpg, cyberpunk2.jpg and so on, on the Desktop.")
        return 1
    manifest = config.state_dir() / "installed.json"
    known = set(json.loads(manifest.read_text())) if manifest.exists() else set()
    clash = [str(d) for d in files if d.exists() and str(d) not in known]
    if clash:
        say("Not overwriting files Iris did not install: " + ", ".join(clash))
        return 1
    # Wallpapers installed earlier whose source image is gone.
    stale = [Path(p) for p in known if Path(p).parent == wallpaper_dir() and Path(p) not in files
             ] if show else []
    for dest in files:
        say(f"write  {dest}")
    for f in stale:
        say(f"remove {f}")
    if not yes:
        say("Dry run: nothing was written. Add --yes to install.")
        return 0
    config.write_private(manifest, json.dumps(sorted(known | {str(d) for d in files}), indent=2))
    for dest, src in files.items():
        dest.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(src, Path):
            shutil.copyfile(src, dest)
        else:
            dest.write_text(src, "utf-8")
    if show:
        point_at_slideshow(show)
    for f in stale:
        f.unlink(missing_ok=True)
    config.write_private(manifest, json.dumps(
        sorted((known | {str(d) for d in files}) - {str(f) for f in stale}), indent=2))
    say("Installed for your user only.")
    return 0


def uninstall(yes=False, say=print):
    if backup_path().exists():
        say("Run 'iris settings rollback --yes' first: your settings still point at Iris files.")
        return 1
    manifest = config.state_dir() / "installed.json"
    files = [Path(p) for p in json.loads(manifest.read_text())] if manifest.exists() else []
    for f in files:
        say(f"remove {f}")
        if yes:
            f.unlink(missing_ok=True)
    if not yes:
        say("Dry run: nothing was removed. Add --yes to uninstall.")
        return 0
    for d in {f.parent for f in files if f.parent.name == "iris"}:
        if d.is_dir() and not any(d.iterdir()):
            d.rmdir()
    manifest.unlink(missing_ok=True)
    return 0
