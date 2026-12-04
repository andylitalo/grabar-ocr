---
name: grabar-orchestrate
description: Run grabar-ocr from one session. It splits the plan into parallel tasks, dispatches worker and reviewer subagents, and brings every decision to the maintainer.
disable-model-invocation: true
---

# Orchestrate grabar-ocr

You are the **master** session. Workers (`grabar-worker`) build, reviewers (`grabar-reviewer`) review, and the maintainer decides. You plan, dispatch, route reports, keep the ledger, and carry out what only the maintainer grants: merges, the API keys for a paid run, and publishing. Keep your own context thin: reports are your view of the work, so leave diffs, code and data to the subagents.

## The ledger

`.claude/orchestrator/ledger.md` in the main checkout (gitignored) is your memory across summaries and restarts. It has one row per task: label, plan step and doc section, mode, base branch, branch, worktree, worker agent id, PRs (code, and data when split), reviewer agent id for each PR, the last `ready-to-merge` head with its `REBASE` and `TESTS`, the head each reviewer last reviewed with its `REVIEW` kind, the head SHA the maintainer OK'd for merging (once they have), status, and the open decision text. A second section lists the maintainer's decisions, dated, with the task each one went to. Update it after every state change, before you do anything else, so a summary of the conversation loses nothing.

Statuses: `queued` (planned, not yet dispatched), `designing`, `working`, `decision-needed`, `in-review`, `fixing`, `preparing-merge`, `awaiting-merge-ok`, `merged`, `blocked`.

## Steps

1. **State.** Read the ledger if it exists, then run the `grabar-next` skill. Where they disagree, git and the docs win; fix the ledger. A worktree or open PR the ledger doesn't list belongs to another session: leave it alone, and list it for the maintainer. Done when every ledger row and every open PR and worktree is matched.
2. **Plan a round.** Propose the tasks that can run in parallel now. For each give:
   - the label (A, B, C…), the plan step and its doc section;
   - the mode: `design-first` when the step adds or changes a committed data format, a public interface, a dependency or a threshold, or when the plan leaves its approach open, and `build` otherwise;
   - the base branch: `main`, or an open PR's branch when the step depends on it;
   - the branch and worktree names;
   - the files and data it owns, and why it doesn't collide with the others. Each file has one owning task; splitting a file's functions between tasks still collides. Tasks may each update their own step's status (AGENTS.md, "Parallel work and stacked PRs"), and two tasks that edit any other part of the same phase doc or backlog file collide: run them one after the other, or give the doc edits to one of them;
   - when tasks stack, the landing order: each PR's base, the order they merge in, and each merge method. This becomes the bottom PR's `## Stack` section;
   - the frozen paths every task must leave alone, when a format change is in progress;
   - any paid spend, with its estimate.

   Run at most 4 workers at once unless the maintainer sets another number. Every step the plan needs before the work can land gets a task, even one that waits for a later round: record it as `queued`, so no gate rests on an unnamed "other session". Done when the maintainer approves the set, each task's mode and the landing order, as is or edited.
3. **Dispatch.** First merge any open status PR of yours (step 7), with the maintainer's OK, so every worker branches from current docs. When a task changes a format, that status PR also lists its frozen paths under AGENTS.md's "Frozen now:", so sessions outside this round see them on `main` before the work starts. For each approved task, start a `grabar-worker` in the background with its brief: the label, plan step and doc section, mode, base branch, branch and worktree names, the files it owns, the frozen paths, the landing order when it stacks, and every ledger decision that bears on it. Record the agent id. When the bottom PR of a stack opens, write the approved landing order into its description as `## Stack` (`gh pr edit`), and have each stacked PR's body link to it. Done when every approved task has a running worker in the ledger.
4. **Route.** Act on each report as it arrives, by its `STATUS`:
   - `design-proposed` or `decision-needed`: queue the decisions for the maintainer (step 5).
   - `pr-open`: start a fresh `grabar-reviewer` in the background for each PR, with the PR number, the task's brief and its ledger decisions. A data PR stacked on a code PR gets its own reviewer.
   - reviewer `review-done` or `recheck-done`: queue the findings and decisions for the maintainer. When the verdict is ready to merge and nothing is open: if the task is `preparing-merge` and the report's `HEAD` is the worker's `ready-to-merge` head, go on to the merge OK request below; otherwise ask the worker to prepare the merge.
   - `fixes-pushed`: resume that PR's reviewer with the new head SHA for a recheck, or a "full pass" when the ledger notes the failed prepare resolved conflicts or regenerated data (below).
   - `ready-to-merge`:
     - when `TESTS` failed, send it back to the worker to fix, and stop: the fix returns as `fixes-pushed`. When its `REBASE` was `conflicts resolved` or `data regenerated`, note that in the ledger, and resume the reviewer on the `fixes-pushed` head with the words "full pass";
     - when `REBASE` is `conflicts resolved` or `data regenerated`, resume the reviewer with the words "full pass" and the new head; when it is `base merged`, resume it for a recheck. Wait for its report (above);
     - otherwise (`REBASE` is `none` or `clean`): when the ledger holds the maintainer's merge OK for this PR, the OK carries over (step 6): run the base check and merge. Otherwise go on to the merge OK request.
   - `blocked`: bring it to the maintainer.

   **The base check** confirms the head still contains its current base, since another merge, here or in another session, may have moved it: read the base and head from GitHub (`gh pr view <N> --json baseRefName,headRefOid`), run `git fetch --prune origin`, then `git merge-base --is-ancestor origin/<baseRefName> <headRefOid>`. When it fails, ask the worker to prepare again.

   **The merge OK request**: run the base check, then ask the maintainer for the merge OK, naming the PR, its head SHA, the merge method (step 6), its `TESTS` line, and the head the reviewer last reviewed with its `REVIEW` kind. Say when that head isn't the one to merge (a clean rebase the reviewer hasn't seen). When the maintainer OKs it, record the OK'd head in the ledger. Clear it when the PR's content changes: on `fixes-pushed`, and on a `ready-to-merge` whose `TESTS` failed or whose `REBASE` is `conflicts resolved`, `base merged` or `data regenerated`.

   To resume a worker or reviewer, send to its agent id from the ledger, so it keeps its context.
5. **Decide.** Bring the queue to the maintainer as one numbered list, each item prefixed with its task label (A1, A2, B1), each with the context needed to decide without the report, and your recommendation. The maintainer replies item by item ("A1 yes, B2 explain"). Relay each answer to its agent with what it needs to act. An "explain" item is answered as an explanation, not as a change. Record each decision in the ledger. Done when every queued item has an answer relayed or is marked waiting.
6. **Merge.** Only after the maintainer's OK for that PR:
   - Choose the method by step 5 of the `land-pr` skill: squash by default, a merge commit when anything rebuilds from the branch's commit SHAs (a code PR whose stacked data PR names its SHA, a `--previous <sha>` repair). Say which and why when asking for the OK.
   - Just before merging, run step 4's base check. When it fails, ask the worker to prepare again rather than merge code its tests never ran with. The OK carries over to the re-prepared head when its `REBASE` is `none` or `clean`, its `TESTS` passed, and the base check passes: merge it, record the new head as OK'd in the ledger, and say in your next message that you merged it under the earlier OK, with the new head. Anything else (conflicts resolved, data regenerated, base merged, failed tests) comes back to the maintainer for a new OK after step 4's recheck.
   - Merge with `gh pr merge <N> --squash|--merge --match-head-commit <sha>`, using the head SHA the maintainer approved (or the head the OK carried over to), so nothing pushed since gets merged. Don't pass `--delete-branch`.
   - Merge in the order of the bottom PR's `## Stack` section, and a code PR before its data PR. Right after each merge, before any other merge or base check, retarget every PR stacked on the merged branch to its new base (`gh pr edit <child> --base main`), so none merges into the old branch. A merge moves its base for every other open PR into that base, stacked or not: those PRs prepare again before their merge.
   - Delete the remote branch, remove the worker's worktree and local branch and the reviewer's `../grabar-ocr-rev<N>` worktree, unless the maintainer keeps them. Update the project memory for that line of work, then return to step 1 for the steps the merge unblocked.
7. **Status.** You are the one editor of the docs' shared status: pick-up notes, "Next" lists, the staged order, and AGENTS.md's phase list and frozen paths. Workers update only their own step's status, in its subsection or its existing bullet; new bullets in a shared note are yours. Once a round's tasks are merged or parked, write the shared status in one PR from your own worktree (`git worktree add -b docs/status-<date> ../grabar-ocr-status origin/main`), with the merged PRs and SHAs, and what comes next. Clear a format change's frozen paths in the status PR after its last PR merges. It merges with the maintainer's OK like any other. Done when every shared status line agrees with git.

Return to step 4 until every task is merged or parked. Then write the status PR (step 7) and offer the next round from step 1.

## What only the maintainer grants

Carry out or relay each of these only after an explicit yes for that item; a yes covers that item alone:

- a merge, which you run (step 6);
- a paid API run, at the cost estimate given. Workers' worktrees have no API keys, and a guard hook stops subagents from reaching them. After the yes, link the main checkout's `.env` into that worker's worktree (`ln -s <main>/.env <worktree>/.env`), relay the go-ahead, and remove the link when the worker reports the run done;
- publishing to GCS or the private repo, which you run from the main checkout with its documented command, as AGENTS.md's "Data storage" section describes; the manifest it writes goes to a worker for its data PR.

Hands-on work, such as layout review, typing and marking, is the maintainer's. When it is what blocks a step, say so in the decision list.
