#!/usr/bin/env bash
# ship-patch.sh — apply a patch from a Multica issue, commit it, push it and open a PR.
#
# The fixed git steps live here; the ship-patch skill (../SKILL.md) drives them and
# writes the commit message and PR body. Every step either finishes or puts the repo
# back where it was, so a failure never leaves a half-applied patch behind.
#
#   ship-patch.sh preflight --patch FILE [--branch NAME] [--base main]
#   ship-patch.sh prepare   --patch FILE  --branch NAME  [--base main]
#   ship-patch.sh test
#   ship-patch.sh commit    --message-file FILE
#   ship-patch.sh publish   --title TITLE --body-file FILE
#   ship-patch.sh abort
#   ship-patch.sh status
#
# Written for the bash 3.2 that ships with macOS.

set -Eeuo pipefail   # -E: the ERR rollback trap in 'prepare' also fires inside functions

die()  { printf '\n✖ %s\n' "$*" >&2; exit 1; }
info() { printf '• %s\n' "$*"; }
ok()   { printf '✔ %s\n' "$*"; }
warn() { printf '! %s\n' "$*" >&2; }

ROOT=$(git rev-parse --show-toplevel 2>/dev/null) || die "Not inside a git repository. cd into world_heritage_app_fastapi first."
cd "$ROOT"
STATE_DIR=$(git rev-parse --git-path ship-patch)
case "$STATE_DIR" in /*) ;; *) STATE_DIR="$ROOT/$STATE_DIR" ;; esac
STATE_FILE="$STATE_DIR/state"
RESULTS_FILE="$STATE_DIR/test-results.md"

PATCH="" BRANCH="" BASE="main" MESSAGE_FILE="" TITLE="" BODY_FILE=""

parse_args() {
  while [ $# -gt 0 ]; do
    case "$1" in
      --patch)        PATCH=${2:?--patch needs a file}; shift 2 ;;
      --branch)       BRANCH=${2:?--branch needs a name}; shift 2 ;;
      --base)         BASE=${2:?--base needs a branch}; shift 2 ;;
      --message-file) MESSAGE_FILE=${2:?--message-file needs a file}; shift 2 ;;
      --title)        TITLE=${2:?--title needs text}; shift 2 ;;
      --body-file)    BODY_FILE=${2:?--body-file needs a file}; shift 2 ;;
      *) die "Unknown argument: $1" ;;
    esac
  done
}

# ---------------------------------------------------------------- state ----

save_state() {
  mkdir -p "$STATE_DIR"
  {
    printf 'PATCH=%q\n' "$PATCH"
    printf 'BRANCH=%q\n' "$BRANCH"
    printf 'BASE=%q\n' "$BASE"
    printf 'ORIGINAL=%q\n' "$ORIGINAL"
  } > "$STATE_FILE"
}

load_state() {
  [ -f "$STATE_FILE" ] || die "No patch in progress. Run 'prepare' first."
  # shellcheck disable=SC1090
  . "$STATE_FILE"
  local current
  current=$(git symbolic-ref --quiet --short HEAD || true)
  [ "$current" = "$BRANCH" ] || die "Expected to be on '$BRANCH' (from 'prepare') but HEAD is '${current:-detached}'. Check out '$BRANCH', or run 'abort'."
}

clear_state() { rm -rf "$STATE_DIR"; }

# --------------------------------------------------------------- checks ----

repo_slug() {
  local url
  url=$(git config --get remote.origin.url) || die "No 'origin' remote."
  url=${url%.git}
  case "$url" in
    git@github.com:*)     printf '%s' "${url#git@github.com:}" ;;
    ssh://git@github.com/*) printf '%s' "${url#ssh://git@github.com/}" ;;
    https://github.com/*) printf '%s' "${url#https://github.com/}" ;;
    *) printf '' ;;  # not GitHub: publish still pushes, but cannot build a PR URL
  esac
}

# Percent-encode stdin for a URL query value (byte by byte, so UTF-8 is safe).
urlencode() { perl -0777 -pe 's/([^A-Za-z0-9._~-])/sprintf("%%%02X", ord($1))/ge'; }

# GitHub rejects very long URLs, so a long PR body cannot travel in the link.
MAX_PR_URL=7500

# Compare URL that opens GitHub's "new pull request" form with title and body
# filled in. Fails when the link would be too long or cannot be encoded.
prefilled_pr_url() {
  local slug=$1 title body url
  title=$(printf '%s' "$TITLE" | urlencode) || return 1
  body=$(urlencode < "$BODY_FILE") || return 1
  url="https://github.com/$slug/compare/$BASE...$BRANCH?expand=1&title=$title&body=$body"
  [ "${#url}" -le "$MAX_PR_URL" ] || return 1
  printf '%s' "$url"
}

check_clean() {
  local dirty
  dirty=$(git status --porcelain --untracked-files=normal)
  if [ -n "$dirty" ]; then
    printf '%s\n' "$dirty" >&2
    die "The working tree is not clean (files above). Commit them, or set them aside with
  git stash push -u -m before-ship-patch
and run again. Nothing was changed."
  fi
  local gd
  gd=$(git rev-parse --git-dir)
  for f in MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD rebase-merge rebase-apply; do
    [ -e "$gd/$f" ] && die "A merge / rebase / cherry-pick / 'git am' is in progress ($f). Finish or abort it first. Nothing was changed."
  done
  return 0
}

check_patch_file() {
  [ -n "$PATCH" ] || die "--patch is required."
  [ -f "$PATCH" ] || die "Patch file not found: $PATCH"
  [ -s "$PATCH" ] || die "Patch file is empty: $PATCH"
  PATCH=$(cd "$(dirname "$PATCH")" && pwd)/$(basename "$PATCH")
  grep -q '^diff --git ' "$PATCH" || die "$PATCH does not look like a git patch (no 'diff --git' lines)."
}

check_branch_name() {
  [ -n "$BRANCH" ] || return 0
  git check-ref-format --branch "$BRANCH" >/dev/null 2>&1 || die "'$BRANCH' is not a valid branch name."
  [ "$BRANCH" != "$BASE" ] || die "The branch must not be '$BASE'."
  if git show-ref --verify --quiet "refs/heads/$BRANCH"; then
    die "Local branch '$BRANCH' already exists. Pick another --branch, or delete it: git branch -D $BRANCH"
  fi
  if git ls-remote --exit-code --heads origin "$BRANCH" >/dev/null 2>&1; then
    die "Branch '$BRANCH' already exists on GitHub. Pick another --branch."
  fi
}

check_identity() {
  local name email
  name=$(git config user.name || true)
  email=$(git config user.email || true)
  [ -n "$name" ] && [ -n "$email" ] || die "git user.name / user.email are not set, so git cannot commit. Set your own identity, e.g.
  git config --global user.name \"Your Name\"
  git config --global user.email you@example.com"
  info "Commits will be authored by: $name <$email>"
}

report_gh() {
  if ! command -v gh >/dev/null 2>&1; then
    warn "GitHub CLI (gh) is not installed: the PR will not be opened automatically. 'publish' will push the branch and print a GitHub link with the PR title and description filled in. (Install: brew install gh && gh auth login)"
  elif ! gh auth status >/dev/null 2>&1; then
    warn "gh is installed but not logged in: 'publish' will print the GitHub URL instead of opening the PR. (Run: gh auth login)"
  else
    ok "gh is installed and logged in: 'publish' will open the PR."
  fi
}

# Check the patch against origin/BASE in a throwaway index: no checkout, no file changes.
check_applies_to_remote_base() {
  info "Fetching origin/$BASE ..."
  git fetch --quiet origin "$BASE" || die "git fetch origin $BASE failed (network or permissions?). Nothing was changed."
  local tmp_index out
  tmp_index="$(git rev-parse --git-dir)/ship-patch-index.$$"
  GIT_INDEX_FILE="$tmp_index" git read-tree "origin/$BASE"
  if ! out=$(GIT_INDEX_FILE="$tmp_index" git apply --cached --check "$PATCH" 2>&1); then
    rm -f "$tmp_index"
    printf '%s\n' "$out" >&2
    die "The patch does not apply to the latest origin/$BASE (git apply --check output above).
Usually $BASE moved after the patch was made, or the patch was already applied/merged.
Nothing was changed. Ask Mika on the issue for a patch rebased on the current $BASE."
  fi
  rm -f "$tmp_index"
  ok "Patch applies cleanly to origin/$BASE ($(git rev-parse --short "origin/$BASE"))."
}

# ------------------------------------------------------------- commands ----

cmd_preflight() {
  check_patch_file
  check_clean
  check_branch_name
  check_identity
  report_gh
  check_applies_to_remote_base
  ok "Preflight passed. Nothing was changed."
}

cmd_prepare() {
  [ -n "$BRANCH" ] || die "--branch is required (e.g. feature/fastapi-deploy)."
  [ ! -f "$STATE_FILE" ] || die "A previous ship-patch run is still in progress ($(grep '^BRANCH=' "$STATE_FILE")). Finish it, or run 'abort'."
  check_patch_file
  check_clean
  check_branch_name
  check_identity
  check_applies_to_remote_base

  ORIGINAL=$(git symbolic-ref --quiet --short HEAD || git rev-parse HEAD)
  local created=0
  rollback() {
    trap - ERR
    warn "Rolling back ..."
    git reset --quiet --hard || true
    git clean -fdq || true
    git checkout --quiet "$ORIGINAL" 2>/dev/null || git checkout --quiet "$BASE" || true
    if [ "$created" = 1 ]; then git branch -D "$BRANCH" >/dev/null 2>&1 || true; fi
    clear_state
    warn "Back on '$(git symbolic-ref --quiet --short HEAD || git rev-parse --short HEAD)', no branch left behind."
  }
  trap 'rollback' ERR

  info "git checkout $BASE && git pull --ff-only"
  git checkout --quiet "$BASE"
  if ! git pull --quiet --ff-only origin "$BASE"; then
    trap - ERR
    git checkout --quiet "$ORIGINAL" 2>/dev/null || true
    die "Local '$BASE' has commits that are not on origin/$BASE, so it cannot fast-forward. Sort out '$BASE' first. Nothing was changed."
  fi

  git checkout --quiet -b "$BRANCH"
  created=1
  save_state

  # Not inside $(...): the subshell would inherit the ERR trap and roll back twice.
  if ! git apply --index "$PATCH"; then
    rollback
    die "git apply failed (output above). Rolled back."
  fi
  trap - ERR

  ok "Created '$BRANCH' from $BASE ($(git rev-parse --short HEAD)) and applied $(basename "$PATCH")."
  echo
  echo "Changed files (staged):"
  git diff --cached --stat
  echo
  git diff --cached --name-status
}

cmd_test() {
  load_state
  mkdir -p "$STATE_DIR"
  local files backend=0 frontend=0 failed=0
  files=$(git diff --cached --name-only HEAD; git diff --name-only HEAD)
  printf '%s\n' "$files" | grep -q '^backend/' && backend=1
  printf '%s\n' "$files" | grep -Eq '^(app/frontend/|package\.json$|yarn\.lock$|vite\.config\.ts$|postcss\.config\.js$)' && frontend=1

  : > "$RESULTS_FILE"
  run() { # label, dir, command...
    local label=$1 dir=$2 log rc summary
    shift 2
    log="$STATE_DIR/$(printf '%s' "$label" | tr -c 'a-zA-Z0-9' '_').log"
    info "Running: (cd $dir && $*)"
    set +e
    (cd "$ROOT/$dir" && "$@") > "$log" 2>&1
    rc=$?
    set -e
    summary=$(grep -E '([0-9]+ (passed|failed|error)|Tests +[0-9]+|All checks passed|Found [0-9]+ error)' "$log" | tail -1 | sed -e "s/$(printf '\033')\\[[0-9;]*m//g" -e 's/^[ =]*//' -e 's/[ =]*$//')
    if [ $rc -eq 0 ]; then
      ok "$label passed${summary:+: $summary}"
      printf -- '- `%s`: passed%s\n' "$label" "${summary:+ ($summary)}" >> "$RESULTS_FILE"
    else
      failed=1
      warn "$label FAILED (exit $rc). Last lines (full log: $log):"
      tail -25 "$log" >&2
      printf -- '- `%s`: **failed** (exit %s)%s\n' "$label" "$rc" "${summary:+, $summary}" >> "$RESULTS_FILE"
    fi
  }
  skip() { warn "$1 skipped: $2"; printf -- '- `%s`: not run (%s)\n' "$1" "$2" >> "$RESULTS_FILE"; }

  if [ $backend = 1 ]; then
    if command -v uv >/dev/null 2>&1; then
      run "uv run pytest" backend uv run pytest -q
      if command -v uvx >/dev/null 2>&1; then run "uvx ruff check" backend uvx ruff check .; fi
    else
      skip "uv run pytest" "uv is not installed"
    fi
  fi
  if [ $frontend = 1 ]; then
    if [ ! -d "$ROOT/node_modules" ]; then
      skip "yarn vitest run" "node_modules missing, run yarn install"
    else
      run "yarn vitest run" . yarn --silent vitest run --dom
    fi
  fi
  if [ $backend = 0 ] && [ $frontend = 0 ]; then
    info "The patch changes neither backend/ nor the frontend: no test suite applies."
    printf -- '- No test suite applies: the patch changes neither `backend/` nor the frontend.\n' >> "$RESULTS_FILE"
  fi

  echo
  echo "Results (saved to $RESULTS_FILE for the PR's Verification section):"
  cat "$RESULTS_FILE"
  return $failed
}

cmd_commit() {
  load_state
  [ -n "$MESSAGE_FILE" ] && [ -s "$MESSAGE_FILE" ] || die "--message-file is required and must not be empty."
  check_identity
  git add -A
  git diff --cached --quiet && die "Nothing to commit on '$BRANCH'."
  git commit --quiet -F "$MESSAGE_FILE"
  ok "Committed $(git rev-parse --short HEAD) on '$BRANCH':"
  git log -1 --format='  %an <%ae>%n  %s'
}

cmd_publish() {
  load_state
  [ -n "$TITLE" ] || die "--title is required."
  [ -n "$BODY_FILE" ] && [ -s "$BODY_FILE" ] || die "--body-file is required and must not be empty."
  [ -z "$(git status --porcelain --untracked-files=normal)" ] || die "There are uncommitted changes on '$BRANCH'. Run 'commit' first."
  [ "$(git rev-list --count "$BASE..HEAD")" -gt 0 ] || die "'$BRANCH' has no commits on top of $BASE. Run 'commit' first."

  local slug
  slug=$(repo_slug)
  info "git push -u origin $BRANCH"
  git push --quiet -u origin "$BRANCH" || die "git push failed. The commit is safe on local '$BRANCH'; fix the problem (auth? network?) and run 'publish' again."
  ok "Pushed '$BRANCH'."

  local url=""
  if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
    [ -n "$slug" ] || die "origin is not a GitHub remote, so gh cannot open the PR. The branch is pushed."
    url=$(gh pr create --repo "$slug" --base "$BASE" --head "$BRANCH" --title "$TITLE" --body-file "$BODY_FILE") \
      || die "gh pr create failed (output above). The branch is pushed; open the PR at https://github.com/$slug/compare/$BASE...$BRANCH?expand=1"
    clear_state
    echo
    ok "PR opened: $url"
  else
    clear_state
    echo
    warn "gh is not available, so the PR was not opened automatically."
    if [ -n "$slug" ] && url=$(prefilled_pr_url "$slug"); then
      echo "Open this link (title and description are filled in) and click 'Create pull request':"
      echo
      echo "$url"
      echo
      echo "→ Then paste the link of the new PR back on the Multica issue."
      return 0
    fi
    if [ -n "$slug" ]; then
      echo "1. Open: https://github.com/$slug/compare/$BASE...$BRANCH?expand=1"
    else
      echo "1. origin is not on GitHub: open a PR from '$BRANCH' into '$BASE' on your Git host."
    fi
    echo "2. Title:"
    echo
    echo "$TITLE"
    echo
    echo "3. Description (copy everything between the lines; also saved in $BODY_FILE):"
    echo "----------------------------------------------------------------------"
    cat "$BODY_FILE"
    echo "----------------------------------------------------------------------"
    url="(the PR you just opened on GitHub)"
  fi
  echo
  echo "→ Paste the PR link back on the Multica issue: $url"
}

cmd_abort() {
  [ -f "$STATE_FILE" ] || die "No patch in progress, nothing to abort."
  # shellcheck disable=SC1090
  . "$STATE_FILE"
  if git ls-remote --exit-code --heads origin "$BRANCH" >/dev/null 2>&1; then
    die "'$BRANCH' is already pushed to GitHub; abort only undoes local, unpushed work. Close the PR / delete the remote branch on GitHub instead."
  fi
  git reset --quiet --hard
  git clean -fdq
  git checkout --quiet "$ORIGINAL" 2>/dev/null || git checkout --quiet "$BASE"
  git branch -D "$BRANCH" >/dev/null 2>&1 || true
  clear_state
  ok "Aborted: deleted local '$BRANCH' and returned to '$(git symbolic-ref --quiet --short HEAD || git rev-parse --short HEAD)'."
}

cmd_status() {
  if [ -f "$STATE_FILE" ]; then
    cat "$STATE_FILE"
    [ -f "$RESULTS_FILE" ] && { echo; cat "$RESULTS_FILE"; }
  else
    echo "No patch in progress."
  fi
}

[ $# -ge 1 ] || die "Usage: ship-patch.sh {preflight|prepare|test|commit|publish|abort|status} [options]"
COMMAND=$1
shift
parse_args "$@"
case "$COMMAND" in
  preflight) cmd_preflight ;;
  prepare)   cmd_prepare ;;
  test)      cmd_test ;;
  commit)    cmd_commit ;;
  publish)   cmd_publish ;;
  abort)     cmd_abort ;;
  status)    cmd_status ;;
  *) die "Unknown command: $COMMAND" ;;
esac
