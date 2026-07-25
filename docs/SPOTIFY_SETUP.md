# Spotify setup and authentication

This guide covers the one-time Spotify Developer setup, the automatic local callback,
and the most common Dashboard and OAuth errors.

## What account is required?

There is no separate Spotify API account.

1. Use a normal Spotify account.
2. The account that owns a Development Mode app must currently have Spotify Premium.
3. Sign in to the
   [Spotify Developer Dashboard](https://developer.spotify.com/dashboard/) with that
   account.
4. Accept the latest Spotify Developer Terms if the Dashboard asks.

New applications start in Development Mode. This mode is appropriate for a personal
exporter. Spotify currently permits up to five authenticated users per Development Mode
app. The owner can add other users from the app's **Settings → User Management** page;
users who are not allowlisted can authenticate but their API calls return HTTP 403.

Spotify announced on 23 July 2026 that developers can create up to 25 Client IDs, with a
shared Development Mode quota across those apps. These platform limits can change, so
check Spotify's current
[quota mode documentation](https://developer.spotify.com/documentation/web-api/concepts/quota-modes)
if the Dashboard shows a quota or user-limit error.

Spotify also limits playlist item access to playlists owned by the authenticated user or
playlists where that user is a collaborator. Followed playlists can still appear in the
playlist metadata export while their items remain unavailable. The exporter records the
available metadata and continues past any HTTP 403 response instead of failing the whole
run. See Spotify's
[Get Playlist Items reference](https://developer.spotify.com/documentation/web-api/reference/get-playlists-items)
and
[February 2026 migration guide](https://developer.spotify.com/documentation/web-api/tutorials/february-2026-migration-guide).

## Create and configure the app

1. Open the [Developer Dashboard](https://developer.spotify.com/dashboard/).
2. Select **Create app**.
3. Enter an app name, for example `Spotify Data Exporter`.
4. Enter a short description.
5. When asked which API or SDK will be used, select **Web API**.
6. Enter the following Redirect URI if the creation form requests it:

   ```text
   http://127.0.0.1:8080/callback
   ```

7. Accept the Developer Terms and create the app.
8. Open the new app and go to **Settings**.
9. In **Redirect URIs**, paste the same URI.
10. Click **Add**. Merely typing the URI is not enough: make sure it appears as an added
    entry in the list.
11. Click **Save** at the bottom of the settings screen.
12. Copy the app's **Client ID**.

Do not copy or publish the Client Secret. The exporter uses Authorization Code with PKCE,
which is Spotify's recommended flow for desktop or other applications that cannot safely
hold a secret.

## Configure the exporter

For the packaged native app, paste the Client ID into the **Spotify connection** section
and click **Save & Check**. The setting is kept in the operating system's per-user
application configuration directory and is available on later launches. It is not
written into the application bundle or repository.

For the CLI, TUI, Web interface, or source-based development, create `.env` from the
example:

```bash
cp .env.example .env
```

Set:

```dotenv
SPOTIPY_CLIENT_ID=the_client_id_copied_from_spotify
SPOTIPY_REDIRECT_URI=http://127.0.0.1:8080/callback
```

Then run:

```bash
uv run spotify-cli --check-setup
```

If setup has not been completed yet, run `uv run spotify-cli --setup-guide`, use the
GUI's setup actions, expand **Spotify Setup** in the TUI, or call `GET /api/setup` in the
Web interface. These surfaces all use the same canonical instructions.

The check confirms that:

- a Client ID is configured;
- the redirect can be captured automatically;
- port 8080 is available;
- the token cache location can be prepared.

It cannot inspect the private Spotify Dashboard allowlist. Spotify verifies that exact
match when the browser authorization starts.

## How automatic callback capture works

On the first export:

1. The exporter validates the local settings.
2. Spotipy starts a temporary HTTP listener bound only to `127.0.0.1:8080`.
3. The default browser opens Spotify's authorization page.
4. The user approves the requested read-only scopes.
5. Spotify redirects to
   `http://127.0.0.1:8080/callback?code=...&state=...`.
6. The temporary listener captures the code automatically.
7. Spotipy verifies `state`, completes the PKCE token exchange, saves the token, and
   closes the listener.

The listener is local to the machine and exists only during login. HTTP is acceptable
here because the loopback traffic never leaves the device; Spotify explicitly exempts
literal loopback IP addresses from its HTTPS requirement.

The access token is reused and refreshed from the operating system's per-user cache.
Spotipy writes the token file with user-only permissions. Set `SPOTIPY_CACHE_PATH` only
if a custom absolute location is required.

To sign out of this application without affecting Spotify itself, run
`uv run spotify-cli --logout` or use **Clear Spotify Login** in GUI/TUI. This deletes only
the configured local token-cache file. It does not delete exports, the SQLite archive,
the Spotify Developer app, or any data in the Spotify account.

The application requests only the read scopes needed by its export features:

- `user-library-read` for saved tracks, albums, shows, episodes, and audiobooks;
- `playlist-read-private` and `playlist-read-collaborative` for playlists;
- `user-top-read` for top tracks and artists;
- `user-read-recently-played` for recent play events;
- `user-follow-read` for followed artists.

When a release adds a new read scope, Spotify may open the consent page again. This is
expected; no Client Secret is introduced and the application never requests write or
playback-control access.

## Why `127.0.0.1` may have looked invalid

Spotify tightened redirect validation beginning in April 2025. During the transition,
developers reported Dashboard and authorization failures involving `localhost`, custom
schemes, and local development. You were not the only person to encounter confusing
“HTTPS required” or “insecure redirect URI” behavior.

Spotify's current rule is:

- valid for this app: `http://127.0.0.1:8080/callback`;
- invalid: `http://localhost:8080/callback`;
- incorrect for the local listener: `https://127.0.0.1:8080/callback`;
- manual and unsupported by this app: `https://www.google.com/callback`.

The scheme, IP, port, path, letter case, and trailing slash must match the Dashboard
entry exactly.

## Troubleshooting

### The Dashboard refuses HTTP or leaves Add disabled

Check the value character by character:

```text
http://127.0.0.1:8080/callback
```

- Use `http`, not `https`.
- Use the literal `127.0.0.1`, not `localhost`.
- Include port `8080`.
- Do not add a trailing slash after `callback`.
- Click **Add**, confirm the URI appears in the list, and then click **Save**.
- Remove an old `localhost` entry if the form is still validating it.

If that exact official loopback form is still rejected, refresh the Dashboard, retry in
a private browser window, and check the
[Spotify Developer Community](https://community.spotify.com/t5/Spotify-for-Developers/bd-p/Spotify_Developer).
The UI has had transition-period validation problems, but a public HTTPS placeholder is
not a safe long-term fix.

### `INVALID_CLIENT: Invalid redirect URI`

The URI sent by the exporter is not an exact match for an added and saved Dashboard
entry. Compare `.env` and Dashboard settings, including the path and trailing slash.

### `INVALID_CLIENT: Insecure redirect URI`

The configuration usually contains `localhost`, a non-loopback HTTP domain, or the wrong
scheme. Use the exact loopback URI documented above.

### The browser shows connection refused or a 404 page

- Keep the exporter process running while approving access.
- Run `uv run spotify-cli --check-setup`.
- Ensure no other application occupies port 8080.
- Run the browser and exporter on the same computer.
- Do not use this same-device callback unchanged across SSH, containers, or another
  machine; `127.0.0.1` always refers to the machine on which it is opened.

### An older Google callback still works

That happens because Spotipy can fall back to asking for the final browser URL in a
terminal, or because an existing token is still cached. It is fragile in GUI, TUI, and
Web modes and should be migrated:

1. Add and save `http://127.0.0.1:8080/callback` in Spotify Dashboard.
2. Change `SPOTIPY_REDIRECT_URI` in `.env` to the exact same value.
3. Run `uv run spotify-cli --check-setup`.
4. Start an export and approve the new PKCE login.

The legacy project-level `.cache` file is no longer read by the exporter. After the new
login succeeds, it can be deleted securely.

## Official references

- [Spotify Web API getting started](https://developer.spotify.com/documentation/web-api)
- [Spotify app registration](https://developer.spotify.com/documentation/web-api/concepts/apps)
- [Redirect URI requirements](https://developer.spotify.com/documentation/web-api/concepts/redirect_uri)
- [Authorization Code with PKCE](https://developer.spotify.com/documentation/web-api/tutorials/code-pkce-flow)
- [Quota modes](https://developer.spotify.com/documentation/web-api/concepts/quota-modes)
