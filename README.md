# Iris Workstation

A dark GNOME desktop with four workspace modes and a read-only dashboard for two Google Drive
files: **Iris Morning Briefing** and **Iris Nightly Briefing**. No other file can be read.

Built for Ubuntu 26.04, GNOME 50, Wayland. It uses only packages already on this computer.

## Status

| Part | State |
|---|---|
| Dashboard, parser, offline cache, launchers, settings and install tools | Built; tested with sample data |
| Google sign-in and live refresh | Built; **not yet tried with a real account** |
| Launchers, rotating wallpapers, GNOME settings, login start | Built; installed with the commands below |
| Encrypted backups | Plan only (`docs/BACKUPS.md`) |

## Commands

Everything that changes the desktop is a preview until you add `--yes`.

```
bin/iris dashboard --demo            sample data, no network
bin/iris dashboard                   the real dashboard
bin/iris status                      connection and cache state, no content
bin/iris pause | resume              automatic refresh
bin/iris mode research --dry-run     also: engineering, personal, leisure
bin/iris install [--autostart] [--yes]
bin/iris settings apply [--yes]
bin/iris settings rollback [--yes]
bin/iris uninstall [--yes]
bin/iris disconnect                  revoke Google access, delete sign-in and cache
```

Shortcuts after `settings apply`: `Super+Alt+1` to `4` switch workspace, `Super+Alt+I` opens Iris.

Modes start only apps that are not running, on the workspace you are in, and never close anything.
They refuse to start apps when less than 2.5 GB of memory is free. `--links` also opens the mode's
folder or web pages; set `research_folder` in `~/.config/iris-workstation/config.json` for Research.
Wayland does not let an app choose its own workspace.

## Wallpapers

Put images named `cyberpunk1.jpg`, `cyberpunk2.jpg` and so on, on the Desktop, then run `install --yes`.
They rotate every 30 minutes using GNOME's own slideshow format. Images are not part of this repository.

## Undo everything

```
bin/iris settings rollback --yes
bin/iris uninstall --yes
bin/iris disconnect
```

Rollback restores the values saved before `apply` and leaves alone anything you changed since.

## Tests

`/usr/bin/python3 -m pytest -p no:cacheprovider tests` uses temporary folders, in-memory GNOME
settings and no network.

See `docs/GOOGLE_SETUP.md` and `docs/ARCHITECTURE.md`.
