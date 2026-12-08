#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
EXPORTS_ROOT="$(cd "$SCRIPT_DIR/../.." && pwd)"
DRY_RUN=0

for arg in "$@"; do
  case "$arg" in
    --dry-run)
      DRY_RUN=1
      ;;
    -h|--help)
      echo "Usage: $0 [--dry-run]"
      exit 0
      ;;
    *)
      echo "Unknown argument: $arg" >&2
      exit 2
      ;;
  esac
done

# 1. Safety gate: NEVER allow nested .git inside exports/
if [[ -d "$SCRIPT_DIR/.git" ]] || [[ -n "$(find "$EXPORTS_ROOT" -name .git 2>/dev/null)" ]]; then
  echo "ERROR: Nested .git directory found under $EXPORTS_ROOT" >&2
  exit 1
fi

# 2. Hygiene gate: zero parent-repo slug mentions inside standalone kit
FORBIDDEN_SLUG="kofi-""devto-autopilot"
if grep -rn --exclude-dir=__pycache__ "$FORBIDDEN_SLUG" "$SCRIPT_DIR" >/dev/null 2>&1; then
  echo "ERROR: Forbidden reference '$FORBIDDEN_SLUG' detected inside $SCRIPT_DIR" >&2
  grep -rn --exclude-dir=__pycache__ "$FORBIDDEN_SLUG" "$SCRIPT_DIR" >&2
  exit 1
fi

# 3. Run isolated unit & concurrency tests (without writing bytecode into source kit)
python3 -B -I -m unittest discover -s "$SCRIPT_DIR/tests" -t "$SCRIPT_DIR" -v

# 4. Stage cleanly in temporary directory outside exports/
STAGE_DIR="$(mktemp -d "${TMPDIR:-/tmp}/faultless-guardrails.XXXXXX")"
cleanup() {
  rm -rf "$STAGE_DIR"
}
trap cleanup EXIT

tar -C "$SCRIPT_DIR" \
  --exclude='__pycache__' \
  --exclude='*.pyc' \
  --exclude='.DS_Store' \
  --exclude='*.db' \
  --exclude='*.db-wal' \
  --exclude='*.db-shm' \
  -cf - . | tar -C "$STAGE_DIR" -xf -

(
  cd "$STAGE_DIR"
  git init -b main >/dev/null
  git config user.name "${GIT_AUTHOR_NAME:-Tharusha Nuwansara}"
  git config user.email "${GIT_AUTHOR_EMAIL:-contact@zipsolutions.lk}"
  git add -A
  git commit -m "Initial release: faultless-guardrails v0.1.0" >/dev/null

  REMOTE_URL="https://github.com/${GITHUB_OWNER:-nuwansaratharusha}/faultless-guardrails.git"
  if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "DRY RUN OK: staged commit $(git rev-parse --short HEAD) in $STAGE_DIR (target: $REMOTE_URL)"
    git status --short
  else
    git remote add origin "$REMOTE_URL"
    git push -u origin main
  fi
)
