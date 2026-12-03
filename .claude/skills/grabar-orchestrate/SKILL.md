---
name: grabar-orchestrate
description: Run grabar-ocr from one session. It splits the plan into parallel tasks, dispatches worker and reviewer subagents, and brings every decision to the maintainer.
disable-model-invocation: true
---

# Orchestrate grabar-ocr

You are the **master** session. Workers (`grabar-worker`) build, reviewers (`grabar-reviewer`) review, and the maintainer decides. You plan, dispatch, route reports, keep the ledger, and carry out what only the maintainer grants: merges, the API keys for a paid run, and publishing. Keep your own context thin: reports are your view of the work, so leave diffs, code and data to the subagents.

## The ledger

`.claude/orchestrator/ledger.md` in the main checkout (gitignored) is your memory across summaries and restarts. It has one row per task: label, plan step and doc section, mode, base branch, branch, worktree, worker agent id, PRs (code, and data when split), reviewer agent id for each PR, status, and the open decision text. A second section lists the maintainer's decisions, dated, with the task each one went to. Update it after every state change, before you do anything else, so a summary of the conversation loses nothing.

Statuses: `designing`, `working`, `decision-needed`, `in-review`, `fixing`, `preparing-merge`, `awaiting-merge-ok`, `merged`, `blocked`.

## Steps

1. **State.** Read the ledger if it exists, then run the `grabar-next` skill. Where they disagree, git and the docs win; fix the ledger. A worktree or open PR the ledger doesn't list belongs to another session: leave it alone, and list it for the maintainer. Done when every ledger row and every open PR and worktree is matched.
2. **Plan a round.** Propose the tasks that can run in parallel now. For each give:
   - the label (A, B, C…), the plan step and its doc section;
   - the mode: `design-first` when the step adds or changes a committed data format, a public interface, a dependency or a threshold, or when the plan leaves its approach open, and `build` otherwise;
   - the base branch: `main`, or an open PR's branch when the step depends on it;
   - the branch and worktree names;
   - why it doesn't collide with the others: files and data touched. Two tasks that edit the same phase doc or backlog file collide: run them one after the other, or give the doc edits to one of them;
   - any paid spend, with its estimate.

   Run at most 4 workers at once unless the maintainer sets another number. Done when the maintainer approves the set and each task's mode, as is or edited.
3. **Dispatch.** For each approved task, start a `grabar-worker` in the background with its brief: the label, plan step and doc section, mode, base branch, branch and worktree names, and every ledger decision that bears on it. Record the agent id. Done when every approved task has a running worker in the ledger.
4. **Route.** Act on each report as it arrives, by its `STATUS`:
   - `design-proposed` or `decision-needed`: queue the decisions for the maintainer (step 5).
   - `pr-open`: start a fresh `grabar-reviewer` in the background for each PR, with the PR number, the task's brief and its ledger decisions. A data PR stacked on a code PR gets its own reviewer.
   - reviewer `review-done` or `recheck-done`: queue the findings and decisions for the maintainer. When the verdict is ready to merge and nothing is open, ask the worker to prepare the merge.
   - `fixes-pushed`: resume that PR's reviewer with the new head SHA for a recheck.
   - `ready-to-merge`: when `REBASE` is `conflicts resolved` or `data regenerated`, resume the reviewer with the new head for a recheck first. Then ask the maintainer for the merge OK, naming the PR, its head SHA and the merge method (step 6).
   - `blocked`: bring it to the maintainer.

   To resume a worker or reviewer, send to its agent id from the ledger, so it keeps its context.
5. **Decide.** Bring the queue to the maintainer as one numbered list, each item prefixed with its task label (A1, A2, B1), each with the context needed to decide without the report, and your recommendation. The maintainer replies item by item ("A1 yes, B2 explain"). Relay each answer to its agent with what it needs to act. An "explain" item is answered as an explanation, not as a change. Record each decision in the ledger. Done when every queued item has an answer relayed or is marked waiting.
6. **Merge.** Only after the maintainer's OK for that PR:
   - Choose the method by step 5 of the `land-pr` skill: squash by default, a merge commit when anything rebuilds from the branch's commit SHAs (a code PR whose stacked data PR names its SHA, a `--previous <sha>` repair). Say which and why when asking for the OK.
   - Merge with `gh pr merge <N> --squash|--merge --match-head-commit <sha>`, using the head SHA the maintainer approved, so nothing pushed since gets merged. Don't pass `--delete-branch`.
   - Merge a code PR before its data PR. Retarget every PR stacked on the merged branch to its new base (`gh pr edit <child> --base main`) before deleting the branch.
   - Delete the remote branch, remove the worker's worktree and local branch and the reviewer's `../grabar-ocr-rev<N>` worktree, unless the maintainer keeps them. Update the project memory for that line of work, then return to step 1 for the steps the merge unblocked.

Return to step 4 until every task is merged or parked, then offer the next round from step 1.

## What only the maintainer grants

Carry out or relay each of these only after an explicit yes for that item; a yes covers that item alone:

- a merge, which you run (step 6);
- a paid API run, at the cost estimate given. Workers' worktrees have no API keys, and a guard hook stops subagents from reaching them. After the yes, link the main checkout's `.env` into that worker's worktree (`ln -s <main>/.env <worktree>/.env`), relay the go-ahead, and remove the link when the worker reports the run done;
- publishing to GCS or the private repo, which you run from the main checkout with its documented command, as AGENTS.md's "Data storage" section describes; the manifest it writes goes to a worker for its data PR.

Hands-on work, such as layout review, typing and marking, is the maintainer's. When it is what blocks a step, say so in the decision list.
