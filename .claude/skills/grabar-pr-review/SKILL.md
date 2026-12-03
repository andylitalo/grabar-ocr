---
name: grabar-pr-review
description: Review a grabar-ocr pull request (code, data, docs/plan, or experiment) for consistency, accuracy, code cleanliness and soundness of approach. Use when asked to "review PR N" in this repo, or whether it is ready to merge.
---

# Review a grabar-ocr PR

The review produces **findings**. Nothing is committed, pushed or posted until the user replies to them.

## Setup

1. Read `AGENTS.md` and the doc sections the PR touches or claims to advance (usually a phase doc's "Where this stands" or a `docs/backlog/` file). Read the PR body and any linked or stacked PRs.
2. Check out the head in your own worktree: `git worktree add --detach ../grabar-ocr-rev<N> origin/<branch>`. Symlink gitignored crops and renders from the main checkout when a check needs them. Engine venvs (`.venv_ml`, `dev/lineseg_survey/.venv-hyocr`) stay in the main checkout.
3. Classify the PR as **code**, **data**, **docs/plan** or **experiment**. A PR can be more than one; apply each matching checklist.

## Guardrails

These hold for the whole review:

- Run only free, local code. Any check that needs a paid API (Gemini, OpenAI, Anthropic) goes into the findings as a proposal, with a cost estimate.
- Keep scripts in a tmp dir. If a command rewrites `data/` or `reports/` (`ceiling score`, `migrate repair`, `rules`), restore those paths with `git checkout` afterwards.
- Leave the live layout-review server (port 8092) and worktrees owned by other sessions untouched.
- Every numeric claim gets recomputed from the committed files, not trusted.

## Checklists

**Every PR.** Apply this before the kind-specific checklists. Every review covers four lenses, each with a finding or a sentence saying it passed:
- **Consistency.** The change follows `AGENTS.md`'s conventions and the way sibling modules already name and structure the same things (writers through `jsonfmt`, locks through the existing helpers, paths and settings as elsewhere). Code, docstrings, tests, doc edits and the PR body agree with each other.
- **Accuracy.** Every claim in a docstring, comment, doc edit or the PR body matches what the code and data actually do. Recompute the numbers.
- **Cleanliness.** No dead code, leftover parameters or imports, copies of logic an existing helper provides, unclear names, or functions doing several jobs. Tests are clear and not redundant. Leave style noise on lines the PR doesn't touch alone.
- **Soundness of approach.** The design serves the step's goal in the simplest robust way. Name a simpler or sturdier alternative when there is one, and what happens on failure midway, on a rerun and under concurrent use.
- When AGENTS.md lists frozen paths, grep the diff for any new reader or writer of them.
- A stacked PR's base and place in the order match the bottom PR's `## Stack` section.
- The diff edits only the files the brief gives this task. Its doc edits update its own step's status only, in its subsection or existing bullet. New bullets in shared notes, shared pick-up notes, "Next" lists and the staged order belong to the orchestrator.

**Code.**
- Correctness on edge cases.
- Writes to hash-pinned data go through their guards (the `paddle-filled` baseline sha256, the frozen Phase 4 sets).
- Reruns are idempotent and writes are atomic.
- Paid work survives Ctrl+C.
- Tests use tmp dirs, never the committed `data/`.
- Check reuse against existing helpers instead of copies.
- List changed functions that no test covers. The CodeGraph index lives only in the main checkout and reflects `main`, so query it there for callers of changed functions, and use grep in the review worktree for functions the PR adds.
- Run the suite: `uv run --extra dev pytest`.

**Data.** Check that the PR is data only and agrees with the code on `main`.
- Rerun the rebuild command from the PR body and diff the result against the PR.
- `test_verified_lines_reproduce` and the baseline manifest pass.
- No hash-pinned file changed.
- Stale and superseded records are kept, not dropped.
- Spot-check a sample of records; don't read them line by line.
- New committed output dirs are marked `linguist-generated`.

**Docs/plan.** Check consistency and accuracy against the repo.
- Every number matches the committed data and reports, and the arithmetic adds up.
- No contradiction with other phase docs, `AGENTS.md` or recorded decisions.
- Statistics are stated as what they are: an error bound is the upper end of a 95% CI, with a finite-population correction where the population is the book.
- "Next" lists name every step that the new decisions add.
- Citations are verified online (year, authors).

**Experiment.** Check how strongly the results support the conclusion.
- The method can be reproduced from the committed code and data.
- Comparisons are like-for-like: same lines, same scoring, the same part of the line counted.
- Report confidence intervals, and precision and recall for any flagging rule.
- Cut claims that go further than the data. Note negative results as findings worth recording, not as failures.

## Findings

Report findings ranked most severe first, as a numbered list. Each finding gives `file:line`, a concrete failure scenario and a recommended fix. After the findings, list in a separate numbered block the open decisions the user must make. Ideas from the literature, or improvements outside the PR's goal, go in a third block marked out of scope.

The review is done when every checklist item for the PR's kinds has either a finding or a sentence saying it passed. End by saying whether the PR is ready to merge. Leave the review worktree in place for follow-up fixes. Session cleanup removes it. When the user replies item by item, items they ask you to "explain" are explained, not implemented.
