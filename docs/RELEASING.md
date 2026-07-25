# Releasing Spotify Exporter

## Local desktop build

Install the locked GUI and development dependencies, then run:

```bash
./scripts/build_desktop.sh
```

PyInstaller writes an onedir application under `dist/`. On macOS this additionally
creates `dist/Spotify Exporter.app`. The local build is unsigned unless it is signed
separately with an Apple Developer ID certificate.

## Desktop documentation screenshots

When the desktop workflow or visual layout changes:

1. Build and launch the packaged application instead of a source-only window.
2. Recreate the four documented states in `docs/screenshots/`:
   `01-spotify-connection.png`, `02-choose-data.png`,
   `03-configure-export.png`, and `04-export-complete.png`.
3. Replace the real Client ID with `your-client-id-from-spotify` in the visible field
   without saving it. Do not show account names, library records, tokens, or other
   personal data.
4. Keep screenshots at 800 by 768 pixels and visually inspect every image.
5. Run `uv run pytest -q tests/test_documentation.py`.

The final success example should use a dataset that returns no personal records. The
checked-in tutorial explains that all visible values are sanitized.

## Tagged releases

1. Update `project.version`, `CHANGELOG.md`, and the version in
   `packaging/spotify_exporter.spec`.
2. Run the complete quality gate documented in `README.md`.
3. Commit the release metadata.
4. Create and push an annotated tag such as `v0.3.0`.

The Release workflow builds native bundles on macOS, Linux, and Windows, builds the wheel
and source distribution, and creates a private GitHub Release containing all artifacts.
No release is published merely by pushing `master`.

## Optional macOS signing and notarization

Unsigned macOS artifacts are produced when Apple credentials are absent. To enable
Developer ID signing and Apple notarization, configure these GitHub Actions secrets:

- `MACOS_CERTIFICATE_BASE64`: base64-encoded Developer ID Application `.p12`;
- `MACOS_CERTIFICATE_PASSWORD`: password protecting the `.p12`;
- `MACOS_KEYCHAIN_PASSWORD`: ephemeral CI keychain password;
- `APPLE_SIGNING_IDENTITY`: complete Developer ID Application identity;
- `APPLE_ID`: notarization Apple ID;
- `APPLE_APP_PASSWORD`: app-specific password;
- `APPLE_TEAM_ID`: Apple Developer team identifier.

The workflow imports the certificate into an ephemeral runner keychain, signs with the
hardened runtime, waits for notarization, staples the ticket, and only then creates the
release ZIP. Secrets and certificates are never written to the repository or artifacts.
