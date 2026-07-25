# Desktop App Tutorial

This guide takes the native Spotify Exporter app from first launch to a completed export.
The screenshots come from the packaged macOS application. They use a placeholder Client
ID, demo paths, and an empty sample result; no personal Spotify records or credentials
are shown.

## 1. Install and open the app

Download the native bundle for your operating system from
[GitHub Releases](https://github.com/ahmetmelihafsar/spotify_exporter/releases), extract
it, and launch Spotify Exporter.

The macOS bundle is currently unsigned unless a release says otherwise. macOS may
therefore require **Control-click → Open** on first launch. Windows and Linux bundles are
also available from the same release.

To run from source instead:

```bash
uv sync --locked --no-dev --extra gui
uv run --extra gui spotify-gui
```

## 2. Connect a Spotify Developer app

![Spotify connection section with a sanitized Client ID placeholder](screenshots/01-spotify-connection.png)

1. Sign in to the [Spotify Developer Dashboard](https://developer.spotify.com/dashboard/)
   with the Spotify account that will perform the export.
2. Create an application with **Web API** enabled. There is no separate Spotify API
   account.
3. Add this exact Redirect URI in the application's settings and save the settings:

   ```text
   http://127.0.0.1:8080/callback
   ```

   Spotify permits HTTP for an explicit loopback IP address. Do not substitute
   `localhost`, a public website, or an HTTPS callback.
4. Copy the application's **Client ID** into the desktop app. A Client Secret is neither
   needed nor accepted because Spotify Exporter uses Authorization Code with PKCE.
5. Select **Save & Check**. The Client ID is stored in the operating system's private
   per-user configuration directory, not in the repository.

**Open Spotify Dashboard** opens the correct setup destination. **Check Setup** validates
the stored Client ID, Redirect URI, callback port, and writable token-cache location
without starting an export.

For Spotify error messages and Development Mode limitations, see
[Spotify setup and authentication](SPOTIFY_SETUP.md).

## 3. Choose what to export

![Export section with Everything selected as the data type](screenshots/02-choose-data.png)

Open **Data Type** and choose one Spotify collection or **Everything**. The available
collections include liked songs, playlists, top items, recent plays, followed artists,
saved albums, podcasts, episodes, and audiobooks.

Choose **CSV**, **JSON**, or **CSV + JSON**. **Time Range** affects top tracks and top
artists; other collections ignore it.

On the first export, the default browser opens Spotify's consent page. After approval,
Spotify returns to the temporary listener on `127.0.0.1:8080` automatically. There is no
callback URL to copy or paste. Later exports reuse the refreshable token stored in the
private user cache.

## 4. Configure output safety and history

![Everything configured for CSV and JSON with demo output and archive paths](screenshots/03-configure-export.png)

- **Output Directory** is the parent directory for generated files.
- **New timestamped folder** is the safest default: every run receives its own directory.
- **Stop if files exist** prevents accidental replacement.
- **Replace existing files** publishes each completed file atomically.
- **Resume interrupted export** continues only a compatible, incomplete run after
  verifying its manifest and existing files.
- **Local Insights** is off by default. Choose **Private on-device history** to retain
  deduplicated history in the operating system's private application-data directory.
- **Custom archive location** reveals the advanced SQLite path only when selected.
  Either enabled mode supports comparisons and the offline insights dashboard.

Archive files can contain private listening history. Keep them outside source control
and do not share them unintentionally.

## 5. Run and verify the export

![Completed empty Saved audiobooks export with a successful activity log](screenshots/04-export-complete.png)

Select **Export Data**. The Activity section reports authentication, data fetching,
writing, skipped empty datasets, the final directory, and completion status. The window
remains responsive; **Cancel** stops at the next safe checkpoint without publishing a
half-written data file.

After completion:

1. Confirm that Activity ends with **Export completed successfully!**
2. Select **Open Output Folder**.
3. Inspect `manifest.json` for the request options, timestamps, record counts, generated
   files, warnings, and failures.
4. Open the CSV or JSON files with the tool of your choice. If archiving was enabled,
   open `insights.html` locally for the private analytics dashboard.

An empty Spotify collection is a successful result. It is recorded in the manifest and
does not create a misleading empty data file.

## Privacy controls

- **Clear Spotify Login** removes only Spotify Exporter's cached OAuth token. It does not
  delete Spotify data or revoke unrelated applications.
- **Delete Archive** asks for confirmation and deletes only a database bearing Spotify
  Exporter's schema marker, plus its SQLite sidecars.
- Export directories and archives are ignored by this repository, but copies placed
  elsewhere remain the user's responsibility.
- Spotify access is read-only. The app cannot edit playlists or modify the Spotify
  library.

## Keyboard and assistive technology

Every interactive desktop control is reachable with **Tab** and **Shift+Tab**, including
buttons and selection fields on macOS. Use arrow keys to change a focused selection,
**Space** or **Enter** to activate a button, and **Escape** to close an open menu or
dialog.

The connection status, export fields, and Activity log expose semantic names and
descriptions to accessibility APIs. Status messages use text in addition to color, and
all tutorial images include descriptive alternative text.
