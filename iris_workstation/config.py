"""Paths, configuration and private file writes. Secrets never go in here."""
import json
import os
import re
import tempfile
from pathlib import Path

KINDS = ("morning", "nightly")
TITLES = {"morning": "Iris Morning Briefing", "nightly": "Iris Nightly Briefing"}
DOC_MIME = "application/vnd.google-apps.document"
FILE_ID = re.compile(r"[A-Za-z0-9_-]{20,128}")


def _xdg(var, default):
    return Path(os.environ.get(var) or Path.home() / default)


def config_dir():
    return _xdg("XDG_CONFIG_HOME", ".config") / "iris-workstation"


def cache_dir():
    return _xdg("XDG_CACHE_HOME", ".cache") / "iris-workstation"


def state_dir():
    return _xdg("XDG_STATE_HOME", ".local/state") / "iris-workstation"


def data_home():
    return _xdg("XDG_DATA_HOME", ".local/share")


def valid_id(value):
    return isinstance(value, str) and FILE_ID.fullmatch(value) is not None


def write_private(path, text):
    """Atomic write; directory 0700, file 0600."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.chmod(path.parent, 0o700)
    fd, tmp = tempfile.mkstemp(dir=path.parent)  # mkstemp creates 0600
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise


def load():
    try:
        raw = json.loads((config_dir() / "config.json").read_text("utf-8"))
    except FileNotFoundError:
        raw = {}
    files = {}
    for kind in KINDS:
        entry = raw.get("files", {}).get(kind)
        if entry:
            if not valid_id(entry.get("id")):
                raise ValueError(f"config.json: the {kind} file ID is not valid")
            files[kind] = {"id": entry["id"], "mime": entry.get("mime", DOC_MIME)}
    return {
        "client_id": raw.get("client_id", ""),
        "files": files,
        "refresh_minutes": min(60, max(10, int(raw.get("refresh_minutes", 15)))),
        "paused": bool(raw.get("paused", False)),
        "research_folder": str(raw.get("research_folder", "")),
    }


def save(cfg):
    write_private(config_dir() / "config.json", json.dumps(cfg, indent=2) + "\n")


def web_url(entry):
    if not valid_id(entry["id"]):
        raise ValueError("invalid file ID")
    if entry["mime"] == DOC_MIME:
        return f"https://docs.google.com/document/d/{entry['id']}/edit"
    return f"https://drive.google.com/file/d/{entry['id']}/view"
