# Security

## Reporting a problem

Please report security problems privately, through GitHub: open the **Security** tab of this repository and choose **Report a vulnerability**. Don't open a public issue for them.

Tell us what you found, how to reproduce it (a small `scene.json` or scan file helps), and what an attacker gets. This is a small project kept up on a best-effort basis; we read every report and will tell you what we decide.

## What we care about most

fitout reads files that came from somewhere else, and some of what it makes gets emailed around. The places that matter:

- **Scan readers** (`tools/scanio.py`, `tools/ingest.py`): a malformed or hostile scan file should fail with a clear message, never run code, write outside the output folder, or hang.
- **The walkthrough builder** (`viewer/build.mjs`): a `scene.json` is data. The HTML it builds must not run anything the scene says, and the build must refuse to inline files that aren't images. `tests/test_viewer.mjs` checks this.
- **Redaction** (`tools/redact.py`): a redacted slice must hold nothing from outside its box. `tests/test_redact.py` checks this.

## Supported versions

Fixes go into the latest release only.
