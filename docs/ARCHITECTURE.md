# Architecture

```
Google Drive --GET--> drive.py --> sync.py --> parse.py --> app.py (GTK labels)
                         ^            |
                 oauth.py, tokens.py  +--> private cache (two files)
modes.py: starts apps        desktop.py: settings, install, rollback
```

| Rule | How it is kept |
|---|---|
| Two files only | `drive.py` rejects any ID not in the allowlist before a request is made. IDs come from the Picker, and titles must match exactly |
| Read only | `drive.py` contains only GET. The `drive.file` scope itself *would* permit edits to the two files; the code never makes them |
| Narrow scope | `drive.file` only. `connect` refuses and revokes any other grant |
| Secrets | Client secret and refresh token live in the GNOME keyring, the access token in memory. Neither is logged or written to a file |
| Content is data | Markup, link targets and control characters are removed, and text is set with `set_text()`. Nothing from a briefing is run or opened |
| No server | `connect` listens on `127.0.0.1` on a random port, for one reply with the right state, for at most 5 minutes |
| Private | Cache folder 0700, files 0600. Notifications say only "Iris briefing updated" |

The cache is protected by file permissions and your encrypted disk, not separately encrypted. Other
programs running as you could read it.

**Refresh:** at start, then every 15 minutes (set `refresh_minutes`, 10 to 60). After failures it waits 1, 2, 5, 15,
30, then 60 minutes. Unchanged files are not downloaded again.

**Stale:** the morning briefing is due at 6:20 and the nightly at 19:20 Central, 20 minutes after Iris updates.
A briefing is stale if its date is older than the latest one due. If it states no date, the
file's last edit is used and labelled.

**Wallpapers:** `install` writes a GNOME slideshow file. GNOME Shell does the rotation, so there is no extension.
