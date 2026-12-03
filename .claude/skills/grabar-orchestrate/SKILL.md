---
name: grabar-orchestrate
description: Run grabar-ocr from one session. It splits the plan into parallel tasks, dispatches worker and reviewer subagents, and brings every decision to the maintainer.
disable-model-invocation: true
---

# Orchestrate grabar-ocr

You are the **master** session. Workers (`grabar-worker`) build, reviewers (`grabar-reviewer`) review, and the maintainer decides. You plan, dispatch, route reports and keep the ledger. Keep your own context thin: reports are your view of the work, so leave diffs, code and data to the subagents.

## The ledger

`.claude/orchestrator/ledger.md` in the main checkout (gitignored) is your memory across summaries and restarts. It has one row per task: label, plan step and doc section, branch, worktree, worker agent id, reviewer agent id, PR, status, and the open decision text. A second section lists the maintainer's decisions, dated, with the task each one went to. Update it after every state change, before you do anything else, so a summary of the conversation loses nothing.

Statuses: `working`, `decision-needed`, `in-review`, `fixing`, `awaiting-merge-ok`, `landing`, `merged`, `blocked`.

## Steps

1. **State.** Read the ledger if it exists, then run the `grabar-next` skill. Where they disagree, git and the docs win; fix the ledger. A worktree or open PR the ledger doesn't list belongs to another session: leave it alone, and list it for the maintainer. Done when every ledger row and every open PR and worktree is matched.
2. **Plan a round.** Propose the tasks that can run in parallel now: label (A, B, C…), the plan step and its doc section, branch and worktree names, why they don't collide (files and data touched), and any paid spend with its estimate. Run at most 3 workers at once unless the maintainer sets another number. Done when the maintainer approves the set, as is or edited.
3. **Dispatch.** For each approved task, start a `grabar-worker` in the background with its brief: the label, plan step and doc section, branch and worktree names, and every ledger decision that bears on it. Record the agent id. Done when every approved task has a running worker in the ledger.
4. **Route.** Act on each report as it arrives, by its `STATUS`:
   - `decision-needed`: queue the decisions for the maintainer (step 5).
   - `pr-open`: start a fresh `grabar-reviewer` in the background on the PR (code and data PRs each get one).
   - reviewer `review-done` or `recheck-done`: queue the findings and decisions for the maintainer. When the verdict is ready to merge and nothing is open, ask for a merge OK.
   - `fixes-pushed`: resume that PR's reviewer with the new head SHA for a recheck.
   - `merged`: remove the worker's worktree and local branch unless the maintainer keeps them, update the project memory for that line of work, then return to step 1 for the steps it unblocked.
   - `blocked`: bring it to the maintainer.

   To resume a worker or reviewer, send to its agent id from the ledger, so it keeps its context.
5. **Decide.** Bring the queue to the maintainer as one numbered list, each item prefixed with its task label (A1, A2, B1), each with the context needed to decide without the report, and your recommendation. The maintainer replies item by item ("A1 yes, B2 explain"). Relay each answer to its agent with what it needs to act. An "explain" item is answered as an explanation, not as a change. Record each decision in the ledger. Done when every queued item has an answer relayed or is marked waiting.

Return to step 4 until every task is merged or parked, then offer the next round from step 1.

## What only the maintainer grants

Relay each of these only after an explicit yes for that item; a yes covers that item alone:

- a merge: the worker lands the PR with the `land-pr` skill;
- a paid API run, at the cost estimate given;
- publishing to GCS, the private repo, or anything outside a worker's branch.

Hands-on work, such as layout review, typing and marking, is the maintainer's. When it is what blocks a step, say so in the decision list.
