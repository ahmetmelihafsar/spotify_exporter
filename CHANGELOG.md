# Changelog

## Unreleased

- Fixed a reproducible macOS accessibility crash in Changes by replacing the dynamic
  nested tree with a flat screen-reader-friendly table and loading comparisons only
  after an export run is explicitly selected.
- Clarified Overview accuracy with the exact observed play window, Spotify's
  50-event Recently Played request limit, full-track-duration listening estimate, the
  separate Top Items time range, and an explicit note that collection counts can overlap.
- Reworked Browse around user-facing collections and items, added item-type and
  Spotify-link filters, replaced raw JSON with readable details, and added a validated
  **Open in Spotify** action.
- Removed Overview's horizontal page overflow with a compact responsive hour grid and
  explicit no-horizontal-scroll behavior, while clarifying rank semantics in Browse
  and Changes.

## 0.4.0 - 2026-07-25

- Expanded the screenshot-led desktop tutorial and README preview with deterministic,
  sanitized Overview, Browse, and Changes examples.
- Added documentation checks that guard the expected screenshot set, format, dimensions,
  size, and tutorial references.
- Improved desktop keyboard navigation and screen-reader context with an explicit focus
  order, focusable controls, accessible names, and accessible descriptions.
- Fixed desktop controls overlapping at narrow window sizes, reduced excessive input and
  button padding, and reserved space for complete combo-box labels.
- Replaced raw optional archive paths in the native interfaces with an explicit local
  insights preference, a private default location, and an advanced custom-path mode.
- Added typed, bounded archive overview, record-page, run-history, and change-query
  interfaces to the shared core, including Unicode-aware local search.
- Added an accessible native Insights workspace with Overview, Browse, and Changes
  destinations, local-only archive status, and a direct path back to Export.
- Added a responsive local listening overview with archive metrics, top tracks and
  artists, hour and weekday charts, and complete textual equivalents for every value.
- Added a private archive browser with Unicode-aware search, dataset and sort filters,
  bounded pagination, resilient record labels, and an on-selection JSON detail view.
- Added paginated local export history with completed and partial statuses, per-dataset
  additions/removals/updates, rank movement, and explicit recent-play append-only context.
- Hardened local insights with read-only SQLite connections, SQL-side listening
  aggregation, complete change counts with bounded details, privacy-safe worker logging,
  clean background shutdown, and explicit invalid/missing archive states.

## 0.3.0 - 2026-07-25

- Added recent plays, saved albums, followed artists, saved shows, saved episodes, and
  saved audiobooks as first-class exports across every interface.
- Added the required read-only Spotify scopes.
- Changed API metrics omitted by Spotify from a misleading zero to `null` and advanced
  the export schema to version 2.
- Added an opt-in transactional SQLite archive with stable record identities, immutable
  run snapshots, deduplication, and incremental recent-play cursors.
- Added automatic run comparisons, ranking movements, archive search primitives, JSON
  insights, and a dependency-free local HTML analytics dashboard.
- Added centralized cancellable retries for transient Spotify failures and explicit
  handling for account-level `QUOTA_EXCEEDED` responses.
- Added manifest-backed `resume` mode that verifies prior outputs and skips only
  completely written, request-compatible datasets.
- Added local archive summary/search/open commands, guarded archive deletion, token-cache
  logout controls, and GUI/TUI output-folder and privacy actions.
- Added background Web API jobs, replayable SSE progress, cooperative cancellation, and
  local archive summary, search, dashboard, and guarded privacy endpoints.
- Added published schema contracts, synthetic fixtures, SQLite schema guards, native
  desktop packaging, and tag-driven cross-platform GitHub Releases.
- Fixed overwrite exports so an empty result removes stale dataset files instead of
  presenting data from an earlier run as current.
- Added packaged-app Client ID storage and refreshed the native GUI with clearer labels,
  stable spacing, connection status, and a focused dark visual hierarchy.
- Fixed Windows archive deletion and made release tests and continuous integration
  explicitly cross-platform.

## 0.2.0 - 2026-07-25

- Added automatic PKCE loopback authentication and setup diagnostics.
- Added playlist track exports with Spotify's current Development Mode limitations.
- Added timestamped runs, atomic files, explicit overwrite policy, and manifests.
- Added partial-failure isolation for inaccessible playlists and `all` exports.
- Added structured progress, cooperative cancellation, and playlist track streaming.
- Added optional GUI, TUI, and Web dependency sets.
- Added GitHub Actions CI and complete CLI, TUI, GUI, Web, core, and exporter tests.

## 0.1.0

- Initial multi-interface Spotify exporter.
