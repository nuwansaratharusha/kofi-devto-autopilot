# Security Policy

## Supported Versions

| Version | Python Runtime | Supported |
| :--- | :--- | :---: |
| `main` (1.x) | Python 3.11+ (100% Standard Library) | Yes |

## Security Architecture

Faultless AI reference modules and automation pipelines follow strict defensive defaults:

- **Zero Third-Party Supply-Chain Surface:** `0` external `pip` runtime dependencies (`pyproject.toml` `dependencies = []`).
- **Isolated Sandbox Execution:** Embedded tutorial code blocks execute inside isolated `python3 -I` subprocesses prior to publication.
- **Constant-Time Webhook Verification:** Payment and webhook handlers enforce `hmac.compare_digest` with replay-window and atomic SQLite nonce deduplication.

## Reporting a Vulnerability

Please **do not** open a public GitHub issue for suspected security vulnerabilities.

Instead, report security findings privately via GitHub's **Report a vulnerability** advisory tab on this repository or contact **Tharusha Nuwansara** (`Faultless AI`) with reproduction steps. You will receive an acknowledgment within 48 hours.
