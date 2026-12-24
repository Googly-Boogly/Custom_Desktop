# Connect the two briefing files

1. In [Google Cloud Console](https://console.cloud.google.com/), create a project, for example "Iris Workstation".
2. Enable **Google Drive API** and **Google Picker API**.
3. Under **Google Auth Platform**, set up the app as *External* and add only the scope
   `https://www.googleapis.com/auth/drive.file`.
4. Under **Audience**, publish the app to **In production**. In *Testing*, sign-in expires after 7 days.
   Google may show an "unverified app" notice; check that it names your own project.
5. Under **Clients**, create a client of type **Desktop app** and download its JSON file. Keep it
   outside this project.
6. Run `bin/iris connect --client /path/to/client.json`.
7. In the browser, sign in and select **only** Iris Morning Briefing and Iris Nightly Briefing.
8. Run `bin/iris dashboard`. Then delete the JSON file: its secret is now in the keyring.

Any other selection is refused, the new grant is revoked and nothing is saved.

## If something goes wrong

- **"Google refused this file"**: Iris probably made a new file instead of editing the old one. Access
  belongs to a file, not its name, so Iris must update the same two files. Run `connect` again.
- **"Sign-in expired"**: run `connect` again.
- **Unsupported type**: the files must be Google Docs, Markdown or plain text, not Word files.
- **Without OAuth**: bookmark the two files in Firefox. Do not broaden the scope or share the files.
