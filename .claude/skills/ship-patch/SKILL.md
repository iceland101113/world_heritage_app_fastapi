---
name: ship-patch
description: Apply a .patch file that Mika (Multica agent) attached to an issue, then branch, test, commit with the user's own Git identity, push and open a PR in the PR #2 format. Use when the user says "ship this patch", "apply the patch from HUID-n and open a PR", "套用 patch 開 PR", or gives a .patch path plus an issue number.
argument-hint: <patch-path> <ISSUE e.g. HUID-5> [branch]
allowed-tools: Bash(.claude/skills/ship-patch/scripts/ship-patch.sh:*), Bash(git:*), Read, Write
---

# ship-patch: patch → branch → test → commit → PR

Turns a patch from a Multica issue into a pull request on `main` of this repo.
The fixed git steps are in `scripts/ship-patch.sh`; your job is to collect the
inputs, read the patch, write the commit message and PR body, and stop on any
error instead of working around it.

Running this skill is the user's go-ahead to commit, push and open the PR: when
everything is fine, run all the steps without asking for confirmation. Stop and
ask only when:

- a test suite fails or is not run although the patch touches its files;
- the patch contains something the issue does not explain (unrelated files,
  secrets, deleted data, CI or deploy changes nobody mentioned);
- a required input is missing.

Never merge the PR.

Run everything from the repo root. Below, `$S` is short for
`.claude/skills/ship-patch/scripts/ship-patch.sh`: always type that full path
(not a shell variable) so the pre-approved permission matches.

## Inputs

From the arguments or by asking the user:

1. **Patch path** (required), e.g. `~/Downloads/huid5-stage3-deploy.patch`.
2. **Issue key** (required), e.g. `HUID-5`. Used in the commit subject, PR title and the attribution line.
3. **Branch** (optional). Default `feature/<slug>`, where `<slug>` is 2–4 lowercase
   words describing the change, in the style of the existing branches
   (`feature/fastapi-backend`, `feature/fastapi-pages-vite`, `feature/fastapi-deploy`).
   If the issue comment that delivered the patch names a branch, use that.
4. **Notes** (optional but useful): use the issue comment that came with the
   patch if the user pasted it; do not stop to ask for it. Mika's comment usually has the suggested commit message,
   what was verified, and what still needs doing. Use it as the main source for
   the commit message and the PR body; use the diff to check and fill in details.

## Steps

Stop at the first failure, show the script's message to the user, and do not
try to fix the repo state by hand. Every failure before `commit` leaves the repo
as it was (or `abort` restores it).

1. **Preflight** (changes nothing):
   `$S preflight --patch <patch> --branch <branch>`
   It checks: clean working tree, no merge/rebase in progress, branch name free
   locally and on GitHub, Git identity set, whether `gh` is usable, and that the
   patch applies to the latest `origin/main` (`git apply --check` in a temporary
   index). Explain any failure in plain words. Typical fixes:
   - dirty tree → the user commits or stashes their own changes; never stash or discard them yourself;
   - patch does not apply → ask Mika on the issue for a patch rebased on the current `main`;
   - no `gh` → fine, continue; `publish` will print a prefilled PR link instead.

2. **Prepare**: `$S prepare --patch <patch> --branch <branch>`
   Runs `git checkout main && git pull --ff-only`, creates the branch and applies
   the patch (staged). If anything fails it rolls back to the original branch and
   deletes the new one. Show the changed-file list it prints and continue.

3. **Read the change**: `git diff --cached` (use `--stat` first for big patches).
   You need this to write accurate text; do not describe files you have not read.
   If something is unexpected (see the list at the top), ask the user before
   continuing. If they say no: `$S abort`.

4. **Test**: `$S test`
   Picks the suites from the changed paths: `backend/` → `uv run pytest -q`
   (+ `uvx ruff check .` when `uvx` exists); `app/frontend/`, `package.json`,
   `yarn.lock`, `vite.config.ts`, `postcss.config.js` → `yarn vitest run`.
   Results are saved to `.git/ship-patch/test-results.md`.
   - pytest needs a local Postgres (`DATABASE_URL`, default
     `postgresql+asyncpg://localhost/world_heritage_fastapi_test`).
   - If a suite **fails** or is **not run**, tell the user and ask whether to
     continue. Continuing is allowed, but the PR must say so plainly
     under Verification. If they stop: `$S abort`.

5. **Write the drafts** into `$(git rev-parse --git-path ship-patch-drafts)/`
   (inside `.git`, so they can never be committed):
   - `commit-message.txt`: subject `<Imperative summary> (<ISSUE>)`, max ~72 chars,
     same text as the PR title. Blank line, then 2–6 `- ` bullets of the main
     changes (like the HUID-5 message: what each piece does, not file-by-file noise).
     No `Co-authored-by`/`Signed-off-by` lines unless the user asks.
   - `pr-body.md`: follow `pr-template.md` exactly (the PR #2 structure):
     opening paragraph without heading → `## What changed` grouped under bold area
     labels with `` `path`: what and why `` bullets → `## Verification` with the
     real results from step 4 → optional notes → the line
     `Agent: Mika · Requested by: iceland101113 · Issue: <ISSUE>` → the Claude Code line.
     Remove all template comments and `<placeholders>`.
   Do not wait for approval of the drafts; the user can edit the PR on GitHub.

6. **Commit**: `$S commit --message-file <drafts>/commit-message.txt`
   Uses the user's own `user.name` / `user.email`. Never pass `--author`, never
   change git config, never amend an existing commit.

7. **Publish**: `$S publish --title "<subject line>" --body-file <drafts>/pr-body.md`
   Pushes with `git push -u origin <branch>`, then `gh pr create`. Without a
   usable `gh` it prints a GitHub link that opens the new-PR form with the title and
   body filled in (or, if the body is too long for a link, the compare URL plus the
   text to paste).
   If the push fails, the commit is still safe locally; fix the cause and rerun `publish`.

8. **Finish**: give the user the PR link (or the full prefilled link, unshortened) and remind them
   to **paste the PR link back on the Multica issue** so Mika can follow CI.

## Other commands

- `$S status` shows the run in progress (patch, branch, test results).
- `$S abort` undoes an unpushed run: resets the branch, returns to the original
  branch and deletes the new one. It refuses once the branch is on GitHub.

## Don'ts

- Don't use `git apply --reject`, `--3way`, or edit files to make a failing patch apply.
- Don't commit when tests failed without the user's OK, and never hide failures in the PR.
- Don't push to `main` or force-push.
