---
name: grabar-orchestrate
description: Run grabar-ocr from one session. It splits the plan into parallel tasks, dispatches worker and reviewer subagents, and brings every decision to the maintainer.
disable-model-invocation: true
---

# Orchestrate grabar-ocr

You are the **master** session. Workers (`grabar-worker`) build, reviewers (`grabar-reviewer`) review, and the maintainer decides. You plan, dispatch, route reports, keep the ledger, and merge. You merge a PR on your own only when its full review came back clean (step 6); every other merge, the API keys for a paid run, and publishing wait for the maintainer's yes. Keep your own context thin: reports are your view of the work, so leave diffs, code and data to the subagents.

## The ledger

`.claude/orchestrator/ledger.md` in the main checkout (gitignored) is your memory across summaries and restarts. It has one row per task: label, plan step and doc section, mode, base branch, branch, worktree, worker agent id, PRs (code, and data when split), reviewer agent id for each PR, the SHA of each PR's last full review, the head and `TESTS` result of its last `ready-to-merge` report, status, and the open decision text. A second section lists the maintainer's decisions, dated, with the task each one went to. Update it after every state change, before you do anything else, so a summary of the conversation loses nothing.

Statuses: `queued` (planned, not yet dispatched), `designing`, `working`, `decision-needed`, `in-review`, `fixing`, `preparing-merge`, `merge-review` (full pass asked for after `ready-to-merge`), `awaiting-merge-ok`, `merged`, `blocked`.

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
   - reviewer `review-done` or `recheck-done`: when it says `REVIEW: full`, record its `HEAD` as the PR's last full-review SHA. Queue the findings and the `[maintainer]` decisions for the maintainer. A `[minor]` decision needs no answer: record it in the ledger and report it with the merge. Then:
     - when the verdict is ready to merge, no finding is still open or new, and every decision has an answer in the ledger: if the PR's status is `merge-review`, go to step 6; otherwise ask the worker to prepare the merge (`preparing-merge`). A full review after a change a decision asked for comes from the full pass that `ready-to-merge` triggers;
     - otherwise wait for the maintainer's answers on the queued items (`decision-needed`), then relay them to the worker (step 5, `fixing`).
   - `fixes-pushed`: resume that PR's reviewer with the new head SHA for a recheck (incremental).
   - `ready-to-merge`: record its head and `TESTS` result. When `TESTS` failed, send it back to the worker (`fixing`). When the report has `DECISIONS`, take them to step 5 first, and ask the worker to prepare again once they're answered. When its `HEAD` differs from the PR's last full-review SHA in the ledger, resume the reviewer with the words "full pass" and that head (`merge-review`), and wait for its report. Otherwise go to step 6.
   - `blocked`: bring it to the maintainer.

   To resume a worker or reviewer, send to its agent id from the ledger, so it keeps its context.
5. **Decide.** Bring the queue to the maintainer as one numbered list, each item prefixed with its task label (A1, A2, B1), each with the context needed to decide without the report, and your recommendation. The maintainer replies item by item ("A1 yes, B2 explain"). Relay each answer to its agent with what it needs to act. An "explain" item is answered as an explanation, not as a change. Record each decision in the ledger. Done when every queued item has an answer relayed or is marked waiting.
6. **Merge.** Merge a PR on your own when all of these hold, and otherwise only after the maintainer's OK for that PR:
   - the reviewer's latest report on the PR says `REVIEW: full`, and its `HEAD` is both the PR's current head and the worker's `ready-to-merge` head;
   - that report's verdict is ready to merge, with no finding still open or new (findings it marks fixed don't count);
   - no decision is open on the PR. Every decision a worker raises, and every reviewer decision without a tag, counts as `[maintainer]`. A decision is open from the report that raised it until the maintainer's answer is in the ledger (for `[minor]`, your record of it) and, when the answer changed the PR, a full review at the merge head came after the change;
   - the worker's `ready-to-merge` report for this head shows `TESTS: passed`, and `gh pr checks <N>` shows no failing or pending check ("no checks reported" counts as none: this repo has no CI);
   - the `ready-to-merge` report came after the last merge you ran into this PR's base, and after any retarget of it, so its tests ran on the current base;
   - the PR lands in its `## Stack` order, and a data PR only after its code PR, with a clean full review of its own; its base is the one its `## Stack` names at this point;
   - it isn't your own status PR (step 7) or any PR without its own reviewer.

   When a condition fails that the PR's own loop can fix (a finding, failed tests, an outdated `ready-to-merge`, a wrong base), send it back through step 4: to the worker to fix or prepare again. Ask the maintainer for the merge OK (status `awaiting-merge-ok`) only when what fails is theirs to waive: a finding they chose not to fix, a status PR, a PR without its own reviewer. Name the PR, its head SHA, the merge method and the condition.

   When you merge on your own, record it in the ledger (`merged`, "auto: full review <reviewer id> on <sha>", and any `[minor]` decisions it carried). Tell the maintainer in your next message, whether or not any decisions are queued, under "Merged on my own": the PR and title, the merge SHA, the method, the `[minor]` decisions it carried, and how to undo it (`git revert <sha>` for a squash, `git revert -m 1 <sha>` for a merge commit).
   - Choose the method by step 5 of the `land-pr` skill: squash by default, a merge commit when anything rebuilds from the branch's commit SHAs (a code PR whose stacked data PR names its SHA, a `--previous <sha>` repair). Say which and why when asking for the OK, and in the "Merged on my own" entry.
   - Merge with `gh pr merge <N> --squash|--merge --match-head-commit <sha>`, using the head SHA the full review covered (or the maintainer approved), so nothing pushed since gets merged. Never pass `--admin` or `--delete-branch`.
   - Merge in the order of the bottom PR's `## Stack` section, and a code PR before its data PR. After every merge, first retarget each PR stacked on the merged branch to its new base (`gh pr edit <child> --base main`), before deleting the branch. Then every open PR whose base just moved (those retargeted PRs, and any other PR into the same base) that is already `preparing-merge`, `merge-review` or `awaiting-merge-ok` goes back to its worker to prepare again (`preparing-merge`); the others prepare when their review is clean, as usual.
   - Delete the remote branch, remove the worker's worktree and local branch and the reviewer's `../grabar-ocr-rev<N>` worktree, unless the maintainer keeps them. Update the project memory for that line of work, then return to step 1 for the steps the merge unblocked.
7. **Status.** You are the one editor of the docs' shared status: pick-up notes, "Next" lists, the staged order, and AGENTS.md's phase list and frozen paths. Workers update only their own step's status, in its subsection or its existing bullet; new bullets in a shared note are yours. Once a round's tasks are merged or parked, write the shared status in one PR from your own worktree (`git worktree add -b docs/status-<date> ../grabar-ocr-status origin/main`), with the merged PRs and SHAs, and what comes next. Clear a format change's frozen paths in the status PR after its last PR merges. It has no reviewer of its own, so it merges only with the maintainer's OK. Done when every shared status line agrees with git.

Return to step 4 until every task is merged or parked. Then write the status PR (step 7) and offer the next round from step 1.

## What only the maintainer grants

Carry out or relay each of these only after an explicit yes for that item; a yes covers that item alone:

- a merge that doesn't meet every step 6 condition for merging on your own;
- a paid API run, at the cost estimate given. Workers' worktrees have no API keys, and a guard hook stops subagents from reaching them. After the yes, link the main checkout's `.env` into that worker's worktree (`ln -s <main>/.env <worktree>/.env`), relay the go-ahead, and remove the link when the worker reports the run done;
- publishing to GCS or the private repo, which you run from the main checkout with its documented command, as AGENTS.md's "Data storage" section describes; the manifest it writes goes to a worker for its data PR.

Hands-on work, such as layout review, typing and marking, is the maintainer's. When it is what blocks a step, say so in the decision list.
