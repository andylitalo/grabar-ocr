---
name: grabar-next
description: Work out where grabar-ocr stands and what comes next. Use when the user asks "what's next?", "merged N, what now?", "which loose ends are tied up?", or wants the next PR scoped or parallel work split out.
---

# What's next in grabar-ocr

The plan lives in the docs. This skill reads the current state and answers from it, without relying on what a past session remembered.

1. **State.** Gather all of these:
   - `git fetch` and `git log --oneline -15 origin/main`
   - `gh pr list --state open` and `gh pr list --state merged --limit 10`
   - `git worktree list`
   - The project memories for grabar-ocr, if you have them

   Done when every open PR and every worktree is matched to a step in the plan, or named as unmatched.
2. **Plan.** Read the pick-up notes, each named "Where this stands" or "pick-up note":
   - `docs/phase_11_ocr_comparison.md` (OCR, the book-wide run)
   - `docs/phase_12_hosted_labeler.md` (the labeler, "Order of work")
   - `docs/phase_9_line_segmentation_review.md` ("After the gate")
   - `docs/backlog/` (book structure, region-keyed migration)

   Also read `AGENTS.md`'s phase lines and its storage plans, because some are timed. Answer files move to `grabar-ocr-private` at the region-keyed migration. The book-wide outputs need GCS before that run.
3. **Reconcile.** Compare the docs with the state from step 1. List each pick-up note that is out of date: a merged PR it still calls open, a step marked next that is already done, or numbers superseded by a later report. Offer a docs fix for each.
4. **Answer.**
   - Name the next step in the maintainer's order and the docs section it comes from.
   - Say what the user must do themselves (marking, typing, retyping, merging) and what an agent can do.
   - Flag any step whose prerequisite hasn't merged.

   If the user asked to scope the next PR, say which branch name and worktree you would create (`git worktree add -b <branch> ../grabar-ocr-<short> origin/main`). Then name any work that can run in parallel without touching the same files or data, and say why the two don't collide.
