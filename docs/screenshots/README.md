# Screenshot Maintenance

These images document the native desktop workflow and are intentionally versioned.

- Build and smoke-test the packaged application from `dist/`.
- Run `uv run python scripts/capture_desktop_screenshots.py` to reproduce the
  release-matched, synthetic UI states.
- Keep every generated frame at 800 by 768 pixels as a true PNG.
- Keep the ordered filenames stable so the tutorial reads as a sequence.
- Replace the visible Client ID with `your-client-id-from-spotify` without saving it.
- Never include tokens, account names, library records, or other personal data.
- Use an empty dataset for the completed-export example and only synthetic records for
  Insights.
- Update the images whenever the desktop layout or workflow materially changes.
- Visually inspect every image, then run
  `uv run pytest -q tests/test_documentation.py`.

The expected sequence is connection, data choice, export configuration, successful
completion, Overview, Browse, and Changes.
