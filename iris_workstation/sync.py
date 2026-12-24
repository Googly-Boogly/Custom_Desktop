"""Refresh and offline cache for the two briefings only."""
import json
from datetime import datetime, timezone

from . import config, oauth
from .drive import AuthNeeded, DriveError, ReadOnlyDrive

BACKOFF = (60, 120, 300, 900, 1800, 3600)


def retry_delay(failures, normal):
    return normal if failures == 0 else max(BACKOFF[min(failures, len(BACKOFF)) - 1], 60)


def cache_path(kind):
    if kind not in config.KINDS:
        raise ValueError(kind)
    return config.cache_dir() / f"{kind}.json"


def read_cache(cfg):
    out = {}
    for kind, entry in cfg["files"].items():
        try:
            data = json.loads(cache_path(kind).read_text("utf-8"))
            if data["id"] == entry["id"]:
                data["text"], data["modified"], data["fetched"]  # must all exist
                out[kind] = data
        except (OSError, ValueError, KeyError, TypeError):
            pass
    return out


def clear_cache():
    for kind in config.KINDS:
        cache_path(kind).unlink(missing_ok=True)


def refresh(cfg, cached, make_drive=None):
    """Return (entries, changed kinds, error message or ''). Old data survives any failure."""
    if set(cfg["files"]) != set(config.KINDS) or not (make_drive or cfg["client_id"]):
        return cached, [], "Not connected to Google yet"
    try:
        drive = (make_drive or _drive)(cfg)
    except Exception as e:
        return cached, [], _message(e)
    entries, changed, error = dict(cached), [], ""
    for kind, want in cfg["files"].items():
        try:
            meta = drive.metadata(want["id"])
            if meta.get("trashed"):
                raise DriveError(f"The {kind} briefing is in the Drive trash")
            old = cached.get(kind)
            if old and old["modified"] == meta["modifiedTime"]:
                entry = dict(old)
            else:
                entry = {"id": want["id"], "modified": meta["modifiedTime"],
                         "text": drive.text(want["id"], want["mime"])}
                changed.append(kind)
            entry["fetched"] = datetime.now(timezone.utc).isoformat()
            config.write_private(cache_path(kind), json.dumps(entry))
            entries[kind] = entry
        except Exception as e:
            error = _message(e)
    return entries, changed, error


def _message(e):
    from .tokens import KeyringError
    # Other exceptions could quote content or tokens, so only their type is shown.
    return str(e) if isinstance(e, (DriveError, KeyringError)) else f"Refresh failed ({type(e).__name__})"


def _drive(cfg):
    from . import tokens
    creds = tokens.load()
    if not creds:
        raise AuthNeeded("Not signed in: run 'iris connect'")
    return ReadOnlyDrive([f["id"] for f in cfg["files"].values()],
                         oauth.access_token(cfg["client_id"], creds))
