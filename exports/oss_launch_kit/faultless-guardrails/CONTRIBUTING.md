# Contributing to Faultless Guardrails

Thank you for helping keep `faultless-guardrails` minimal, fast, and dependency-free.

## Core Policies

1. **Python 3.11+ Standard Library Only:**
   - Zero third-party runtime dependencies (`dependencies = []` in `pyproject.toml`).
   - All code and tests must execute cleanly inside an isolated `python3 -I` interpreter.
2. **Thread-Safety & Atomic SQLite Semantics:**
   - All SQLite mutations must run under explicit `BEGIN IMMEDIATE` transactions with `WAL`, `synchronous=NORMAL`, and `busy_timeout=5000`.
   - Reject `bool` wherever integer counts, token limits, or cent caps are expected (`isinstance(v, bool)`).
   - Validate webhook signatures and timestamp windows before touching the nonce replay store.
3. **Zero Secrets Policy:**
   - Never commit API keys, webhook secrets, `.env` files, or `.db` state files.
   - Always use ephemeral `tempfile.TemporaryDirectory()` or `:memory:` databases in tests.

## Running the Test Suite

From the repository root:

```bash
python3 -I -m unittest discover -s tests -v
```

Every pull request must include deterministic unit tests (using injectable `clock` callables where time advances) and concurrency tests for shared-state changes.
