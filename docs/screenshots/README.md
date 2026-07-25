# Screenshot Maintenance

These images document the native desktop workflow and are intentionally versioned.

- Capture the packaged application from `dist/`, not a source-only window.
- Use an 800 by 768 pixel window and save true PNG files.
- Keep the ordered filenames stable so the tutorial reads as a sequence.
- Replace the visible Client ID with `your-client-id-from-spotify` without saving it.
- Never include tokens, account names, library records, or other personal data.
- Use an empty dataset for the completed-export example.
- Update the images whenever the desktop layout or workflow materially changes.
- Visually inspect every image, then run
  `uv run pytest -q tests/test_documentation.py`.

The expected sequence is connection, data choice, export configuration, and successful
completion.
