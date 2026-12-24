"""The only code that talks to Google Drive: GET requests, for allowlisted file IDs."""
import requests

from .config import DOC_MIME, valid_id

BASE = "https://www.googleapis.com/drive/v3/files/"
TEXT_MIMES = (DOC_MIME, "text/markdown", "text/plain")
MAX_BYTES = 2 * 1024 * 1024


class DriveError(Exception):
    """Message is safe to show: it never holds content, IDs or tokens."""


class AuthNeeded(DriveError):
    pass


class NotAllowed(DriveError):
    pass


def new_session():
    s = requests.Session()
    s.trust_env = False  # ignore ~/.netrc, which could replace our Authorization header
    return s


class ReadOnlyDrive:
    def __init__(self, allowed_ids, access_token, session=None):
        self._allowed = frozenset(allowed_ids)
        self._token = access_token
        self._session = session or new_session()

    def _get(self, file_id, suffix, params):
        if file_id not in self._allowed or not valid_id(file_id):
            raise NotAllowed("Refused: that file is not on the allowlist")
        try:
            with self._session.get(
                BASE + file_id + suffix, params=params, timeout=(10, 30),
                headers={"Authorization": f"Bearer {self._token}"},
                allow_redirects=False, stream=True,
            ) as r:
                if r.status_code == 401:
                    raise AuthNeeded("Google sign-in expired")
                if r.status_code in (403, 404):
                    raise DriveError("Google refused this file (moved, replaced or access removed)")
                if r.status_code != 200:
                    raise DriveError(f"Google returned HTTP {r.status_code}")
                body = b""
                for chunk in r.iter_content(65536):
                    body += chunk
                    if len(body) > MAX_BYTES:
                        raise DriveError("The briefing is larger than the 2 MB limit")
                return body
        except requests.RequestException:
            raise DriveError("Offline: could not reach Google") from None

    def metadata(self, file_id):
        import json
        try:
            return json.loads(self._get(file_id, "", {
                "fields": "id,name,mimeType,modifiedTime,trashed"}))
        except ValueError:
            raise DriveError("Google sent an unreadable reply") from None

    def text(self, file_id, mime):
        if mime not in TEXT_MIMES:
            raise DriveError("Unsupported file type: use a Google Doc, Markdown or text file")
        if mime == DOC_MIME:
            body = self._get(file_id, "/export", {"mimeType": "text/markdown"})
        else:
            body = self._get(file_id, "", {"alt": "media"})
        return body.decode("utf-8", "replace")
