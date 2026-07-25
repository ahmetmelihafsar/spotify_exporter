# Export schema contracts

`manifest.json` declares `schema_version`. Version 2 is the current public contract.
Machine-readable Draft 2020-12 schemas live in `schemas/`:

- `manifest.schema.json`;
- `liked_songs.schema.json`;
- `recently_played.schema.json`.

The two event/library schemas cover the datasets most likely to be consumed incrementally.
Other normalized datasets remain stable within schema version 2 and are documented by
their CSV headers and JSON object keys. A future breaking field change requires a manifest
schema-version increment, a changelog entry, new fixtures, and migration guidance.

Spotify may omit fields in Development Mode. An omitted numeric metric is represented by
JSON `null` and an empty CSV cell; it is never changed to a fabricated zero. Truly
countable values such as `duration_ms` remain integers where Spotify provides them.

The files under `tests/fixtures/anonymized_export/` are entirely synthetic. CI validates
them against the checked-in schemas, so examples, implementation, and contract cannot
drift independently. They contain no user IDs, credentials, tokens, or personal export
records.
