# Backup plan (nothing here is configured)

Do not start while a long experiment is running: backups use disk, CPU and memory.

1. Choose a destination that is not this disk, such as an external drive.
2. Create an encrypted `restic` repository (already installed). Keep the password in the keyring and
   a copy somewhere off this computer.
3. Back up projects, documents and `~/.config/iris-workstation`. Exclude `.venv`, caches and the Iris cache.
4. Run `restic check`, then restore to a new empty folder and compare files before trusting it.
5. Only then consider a timer. Never add `forget` or `prune` without a separate decision.
