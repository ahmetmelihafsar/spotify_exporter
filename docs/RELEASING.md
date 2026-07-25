# Releasing Spotify Exporter

## Local desktop build

Install the locked GUI and development dependencies, then run:

```bash
./scripts/build_desktop.sh
```

PyInstaller writes an onedir application under `dist/`. On macOS this additionally
creates `dist/Spotify Exporter.app`. The local build is unsigned unless it is signed
separately with an Apple Developer ID certificate.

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
