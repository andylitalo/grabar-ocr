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
   - The project memories for grabar-ocr, if you have them. Treat them as leads; where they disagree with git or the docs, git and the docs win.

   Done when every open PR and every worktree is matched to a step in the plan, or named as unmatched.
2. **Plan.** Start from `AGENTS.md`: its "Current phase docs" list says which phases are live, and its "Planned:" storage items gate later steps. The maintainer's order is the staged order in `docs/backlog/README.md`. Then read the pick-up note in each live phase doc (a section named "Where this stands", "pick-up note", "Order of work" or "After the gate") and the `docs/backlog/` plan each one points to.

   Done when every live phase doc and every backlog item that is no longer blocked has been read.
3. **Reconcile.** Compare the docs with the state from step 1. List each pick-up note that is out of date: a merged PR it still calls open, a step marked next that is already done, or numbers superseded by a later report. Offer a docs fix for each. Also list each plan step that a gate or PR waits on but that no open PR, worktree or orchestrator task owns, and each stacked PR that is behind its base. Done when every pick-up note has been checked against step 1, every open PR's base checked against its base branch's head, and every step a gate waits on has a named owner or is listed.
4. **Answer.**
   - Name the next step in the staged order and the docs section it comes from.
   - Say what the user must do themselves (marking, typing, retyping, merging) and what an agent can do.
   - Flag any step whose prerequisite hasn't merged.

   If the user asked to scope the next PR, say which branch name and worktree you would create (`git worktree add -b <branch> ../grabar-ocr-<short> origin/main`). Then name any work that can run in parallel without touching the same files or data, and say why the two don't collide.
