"""Google credentials in the GNOME keyring. There is deliberately no file fallback."""
import json

import gi

gi.require_version("Secret", "1")
from gi.repository import GLib, Secret  # noqa: E402

_SCHEMA = Secret.Schema.new("local.iris.Workstation", Secret.SchemaFlags.NONE,
                            {"kind": Secret.SchemaAttributeType.STRING})
_ATTRS = {"kind": "google-oauth"}


class KeyringError(Exception):
    pass


def store(client_secret, refresh_token):
    try:
        ok = Secret.password_store_sync(
            _SCHEMA, _ATTRS, Secret.COLLECTION_DEFAULT, "Iris Workstation (Google)",
            json.dumps({"client_secret": client_secret, "refresh_token": refresh_token}), None)
    except GLib.Error:
        ok = False
    if not ok:
        raise KeyringError("The keyring did not store the sign-in")


def load():
    try:
        value = Secret.password_lookup_sync(_SCHEMA, _ATTRS, None)
    except GLib.Error:
        raise KeyringError("The keyring is unavailable or locked") from None
    return json.loads(value) if value else None


def clear():
    try:
        Secret.password_clear_sync(_SCHEMA, _ATTRS, None)
    except GLib.Error:
        raise KeyringError("The keyring is unavailable or locked") from None
