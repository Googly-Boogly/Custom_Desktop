"""Google desktop OAuth with the Picker, PKCE and a temporary loopback callback."""
import base64
import hashlib
import hmac
import json
import secrets
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

import requests

from . import config
from .drive import TEXT_MIMES, AuthNeeded, DriveError, ReadOnlyDrive, new_session

AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN = "https://oauth2.googleapis.com/token"
REVOKE = "https://oauth2.googleapis.com/revoke"
SCOPE = "https://www.googleapis.com/auth/drive.file"
PAGE = (b"<!doctype html><meta charset=utf-8><title>Iris</title>"
        b"<p>Iris Workstation received Google's reply. Return to the terminal.</p>")


def read_client(path):
    data = json.loads(Path(path).read_text("utf-8")).get("installed")
    if not data:
        raise DriveError('That is not a "Desktop app" OAuth client file')
    return data["client_id"], data.get("client_secret", "")


def auth_url(client_id, redirect, state, challenge):
    return AUTH + "?" + urlencode({
        "client_id": client_id, "redirect_uri": redirect, "response_type": "code",
        "scope": SCOPE, "access_type": "offline", "prompt": "consent",
        "trigger_onepick": "true", "allow_multiple": "true",
        "mimetypes": ",".join(TEXT_MIMES), "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})


class Callback:
    """Listens on 127.0.0.1 only, for one valid reply, then closes."""

    def __init__(self, state):
        self.state, self.reply = state, None
        outer = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 5

            def do_GET(self):
                url = urlsplit(self.path)
                q = {k: v[0] for k, v in parse_qs(url.query).items()}
                if url.path != "/callback" or not hmac.compare_digest(
                        q.get("state", "").encode(), outer.state.encode()):
                    self.send_error(404)
                    return
                outer.reply = q
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Referrer-Policy", "no-referrer")
                self.end_headers()
                self.wfile.write(PAGE)

            def log_message(self, *args):
                pass  # the request line holds the authorization code

        self.server = HTTPServer(("127.0.0.1", 0), Handler)
        self.redirect = f"http://127.0.0.1:{self.server.server_port}/callback"

    def wait(self, seconds=300):
        end = time.monotonic() + seconds
        self.server.timeout = 1
        try:
            while self.reply is None and time.monotonic() < end:
                self.server.handle_request()
        finally:
            self.server.server_close()
        if self.reply is None:
            raise DriveError("Timed out waiting for Google")
        return self.reply


def _post(url, data, session=None):
    try:
        r = (session or new_session()).post(url, data=data, timeout=(10, 30), allow_redirects=False)
    except requests.RequestException:
        raise DriveError("Offline: could not reach Google") from None
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.status_code != 200:
        if body.get("error") in ("invalid_grant", "invalid_client", "unauthorized_client"):
            raise AuthNeeded("Google sign-in expired: run 'iris connect' again")
        raise DriveError(f"Google sign-in failed (HTTP {r.status_code})")
    return body


def access_token(client_id, creds, session=None):
    return _post(TOKEN, {"client_id": client_id, "client_secret": creds["client_secret"],
                         "refresh_token": creds["refresh_token"],
                         "grant_type": "refresh_token"}, session)["access_token"]


def revoke(token):
    _post(REVOKE, {"token": token})


def match_files(drive, ids):
    """Accept exactly the two expected files, by title. Anything else is refused."""
    found = {}
    for file_id in ids:
        meta = drive.metadata(file_id)
        name = meta.get("name", "").strip()
        for ext in (".md", ".txt"):
            name = name.removesuffix(ext)
        kind = next((k for k, t in config.TITLES.items() if t.casefold() == name.casefold()), None)
        if kind is None or kind in found or meta.get("mimeType") not in TEXT_MIMES:
            break
        found[kind] = {"id": file_id, "mime": meta["mimeType"]}
    if len(ids) != 2 or set(found) != set(config.KINDS):
        raise DriveError("Select exactly two files: " + " and ".join(config.TITLES.values()))
    return found


def connect(client_path, open_url, say=print):
    from . import tokens
    client_id, client_secret = read_client(client_path)
    state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    cb = Callback(state)
    say("Opening Google in your browser. Select only: " + " and ".join(config.TITLES.values()))
    open_url(auth_url(client_id, cb.redirect, state, challenge))
    reply = cb.wait()
    if "error" in reply or "code" not in reply:
        raise DriveError("Google access was not granted")
    tok = _post(TOKEN, {"client_id": client_id, "client_secret": client_secret,
                        "code": reply["code"], "code_verifier": verifier,
                        "grant_type": "authorization_code", "redirect_uri": cb.redirect})
    try:
        if tok.get("scope", "").split() != [SCOPE] or not tok.get("refresh_token"):
            raise DriveError("Google returned unexpected permissions")
        ids = [i for i in reply.get("picked_file_ids", "").split(",") if i]
        if not all(map(config.valid_id, ids)):
            raise DriveError("Google returned an unexpected file ID")
        files = match_files(ReadOnlyDrive(ids, tok["access_token"]), ids)
        tokens.store(client_secret, tok["refresh_token"])
    except Exception:
        try:
            revoke(tok.get("refresh_token") or tok["access_token"])
        except DriveError:
            say("Could not revoke the unused grant; remove it at myaccount.google.com/permissions")
        raise
    cfg = config.load()
    cfg.update(client_id=client_id, files=files)
    config.save(cfg)
    say("Connected to the two briefing files.")
