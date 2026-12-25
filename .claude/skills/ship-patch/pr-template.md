<!--
PR template for ship-patch, modelled on PR #2
(https://github.com/iceland101113/world_heritage_app_fastapi/pull/2).

Title: <What the change does, imperative, sentence case> (<ISSUE>)
  e.g. "Serve pages from FastAPI and build the frontend without Rails (HUID-4)"
  Use the same text as the commit subject.

Rules:
- English. Plain sentences, no marketing words.
- The opening paragraph has no heading.
- Group "What changed" by area with a bold label, e.g. **Pages (backend)**,
  **Frontend build**, **Deploy**, **CI/CD**, **Dev workflow / docs**,
  **Rails (still in the repo until Stage 3)**. Only include the groups the patch touches.
- Each bullet starts with the file or path in backticks, then says what changed
  and why. Name removed things explicitly.
- Verification lists what was actually run, with counts, plus anything NOT
  verified locally. Never claim a check that did not run.
- Delete every comment and placeholder before opening the PR.
-->
<One or two sentences of context: which stage / issue this belongs to and why it is needed.> <One sentence on the outcome: what works after this PR that did not before.>

## What changed

**<Area 1>**
- `<path/to/file>`: <what changed>. <why, or what it replaces>.
- `<path/to/other>`: <what changed>.

**<Area 2>**
- `<path>`: <what changed>.

**Dev workflow / docs**
- <README / backend/README.md / CLAUDE.md updates, new commands>.

## Verification
- <test results from ship-patch.sh test, e.g. `pytest`: 90 passed. `ruff` is clean.>
- <`vitest`: 62 passed, or "not run: the patch does not touch the frontend".>
- <Manual checks, if any (browser, curl, docker build).>
- <What was not verified locally and will be covered by CI or after deploy.>

<Optional: deploy / rollout notes, or "Screenshots are attached to ISSUE.">

Agent: Mika · Requested by: iceland101113 · Issue: <ISSUE>

🤖 Generated with [Claude Code](https://claude.com/claude-code)
