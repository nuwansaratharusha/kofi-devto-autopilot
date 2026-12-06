# Contributing to Faultless AI

Thank you for your interest in contributing to **Faultless AI** (`kofi-devto-autopilot`).

## Engineering Guardrails

1. **100% Python 3.11+ Standard Library:** Do not introduce external PyPI runtime dependencies. Every module must run cleanly on stock Python 3.11+.
2. **Deterministic Verification:** All code examples and modules must pass isolated `python3 -I` execution and the repository `unittest` suite:
   ```bash
   python3 -m unittest discover -s tests -t .
   ```
3. **Zero Secrets in Git:** Never commit `.env` files, API tokens, webhook secrets, or session cookies.

## Submitting Pull Requests

1. Fork the repository and create a focused branch from `main`.
2. Add or update deterministic unit tests under `tests/` covering your change.
3. Confirm the full `unittest` suite passes with zero warnings or network dependencies in offline mode before opening a Pull Request.
