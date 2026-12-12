#!/usr/bin/env bash
# Commit this repository's unstaged changes, synchronize, then push normally.
# Usage: bash push_github.sh ["commit message" [current-branch]]
set -euo pipefail

fail() { echo "Error: $*" >&2; exit 1; }
if [[ -n "${GIT_DIR:-}${GIT_WORK_TREE:-}${GIT_INDEX_FILE:-}${GIT_COMMON_DIR:-}" ]]; then
    fail "Unset Git repository/index environment overrides before publishing this repository."
fi
REPO_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
cd "$REPO_DIR"
[[ "$(git rev-parse --show-toplevel)" == "$REPO_DIR" ]] || fail "Script must be at its repository root."

# Check every fetch and push destination before changing the index or contacting a remote.
check_urls() {
    local urls url normalized
    urls="$(git remote get-url "$@" origin)" || fail "Missing origin remote."
    [[ -n "$urls" ]] || fail "Missing origin URL."
    while IFS= read -r url; do
        normalized="$(printf '%s' "$url" | tr '[:upper:]' '[:lower:]')"
        case "$normalized" in
            https://github.com/xiao-wcheng/x-fh|https://github.com/xiao-wcheng/x-fh.git|\
            git@github.com:xiao-wcheng/x-fh|git@github.com:xiao-wcheng/x-fh.git|\
            ssh://git@github.com/xiao-wcheng/x-fh|ssh://git@github.com/xiao-wcheng/x-fh.git) ;;
            *) fail "origin must point only to Xiao-Wcheng/X-fh on GitHub; found: $url" ;;
        esac
    done <<< "$urls"
}
check_urls --all
check_urls --push --all

CURRENT_BRANCH="$(git symbolic-ref --quiet --short HEAD)" || fail "Detached HEAD; check out the intended branch first."
BRANCH="${2:-$CURRENT_BRANCH}"
[[ "$BRANCH" == "$CURRENT_BRANCH" ]] || fail "Requested branch $BRANCH is not the current branch $CURRENT_BRANCH."
[[ $# -le 2 ]] || fail 'Usage: bash push_github.sh ["commit message" [current-branch]]'

for state in MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD rebase-merge rebase-apply; do
    [[ ! -e "$(git rev-parse --git-path "$state")" ]] || fail "Git operation in progress ($state); resolve or abort it first."
done
[[ -z "$(git diff --name-only --diff-filter=U)" ]] || fail "Resolve unmerged files before publishing."
git diff --cached --quiet || fail "Existing staged changes found; commit or unstage them explicitly first."

MSG="${1:-更新 $(date '+%Y-%m-%d %H:%M:%S')}"
git add -A
if ! git diff --cached --quiet; then
    git commit -m "$MSG" || fail "Commit failed; inspect staged files before retrying."
fi
# A clean tree is required by rebase. Never suppress synchronization errors.
if ! git pull --rebase origin "$BRANCH"; then
    fail "pull --rebase failed; inspect git status, resolve/abort the rebase, then retry. Nothing was pushed."
fi
git push -u origin "HEAD:refs/heads/$BRANCH" || fail "Push failed; inspect the remote and retry without force."
echo "Pushed $BRANCH to https://github.com/Xiao-Wcheng/X-fh.git"
