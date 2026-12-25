# Lead playbook

What code cannot decide: what to order, how to judge what comes back, what to tell the user.

## 1. Compare before you order code

Issue lists go stale. The first order for a repository is a table, not a fix: every open issue against the default
branch, its newest comments and its open pull requests. Sort into: done with proof (close) · code is in, a device or a
release is missing (one line: "in version X, look at Y") · code missing (work) · a person must decide · someone else's
(leave) · a newer decision replaced it. Order "compare first" for any single item too.
The table lets fixes start; it approves nothing: an item in it that is a new feature still needs a design the user
approves (`SKILL.md` step 3), so order its design, not its code.
*Example: an order said "fix these eight bugs, compare with the main branch first". All eight already had code; the
result was an eight-line table instead of rewritten work.*

## 2. An order that needs no second message

In this order, leaving out what the brief or the rules file already says:
1. The goal in one sentence and why now.
2. What to read first: files and issues, not retyped text.
3. Numbered steps, the most harmful defect first.
4. Conditions as cases ("cancelled: nothing is given back", "401: do not switch over").
5. Who else is in the same files.
6. What not to do: only what this worker could really get wrong.
7. What counts as proof, and that the report says whether it ran on the real thing or on a fake.
8. When to go on without an answer ("post the table, then start") and when to stop ("if both keys are the same, stop
   before registering and tell me").
9. How long the report may be.

**A premise you did not check is written as unchecked**, with what to do if it is false. What a lead gets wrong is what
it states from memory or prediction: what an issue asks, what a target can prove, the number an automation will assign,
which files a run will take.
*Example: "run it on the development branch" assumed the run used that branch's scripts. The worker found it would mix
two versions and asked before running.*

## 3. Verdict and next order in one message

A finished worker never waits (`next <worker> --verdict F --order F` does both and keeps the ledger true). "Read and merged; one thing I saw: …; next: …". Keep the session that knows the subject;
a new session only for a new subject or when all who know it are busy. Waiting for a build, a store or a person is not
work: give build-free work meanwhile. Never answer a report with "got it".
*Example: "Merged. One small gap: a paused job is given back twice if the app is updated while waiting; close it in your
next change. Next: …".*

## 4. Judge the change, not the report

Before accepting "done", "safe" or "no impact", re-measure the key claim yourself (the process that owns the port, the
hash of the downloaded file, the first error of the failed job) and record the command and what you saw
(`verify tN --seen`). Read the diff and find the one question this change can get wrong:
- state counted twice or given back twice · a wait counted as work time · a second send after a timeout
- a flag that changes what a merge or push does · versions that go down · a queued run that builds newer code
- "moved only": compare removed and added lines as two sets; what is left over is the real change
  (`review-diff <PR> --move-only` lists it, with the risk classes and the missing lines)
- screens: open the picture
- money, deletion, accounts, sending, install: ask for a table of cases in the pull request first

A proof on a fake shows the code path, not the real system: ask which one it was.
*Example: a worker reported a query fix as proven, then corrected itself: its fake store skipped the real query
condition.*
*Example: a new merge check passed every case against a stub API and failed on the first real pull request: a
function was never wired into the real command.*
*Example: a picture showed a separator left alone at the end of a wrapped line; every test had passed.*

Before you merge, look for the lines your own rules require in the pull request (a review line, a report, proof). A rule
you do not check at the merge is not a rule.
*Example: the user asked, and 46 of 134 changes merged that day turned out to have no review record.*

Send it back with the defect, the evidence and the condition for acceptance, one numbered point each
(`return tN --points-file F`). Say what you checked, so the worker learns what is looked at.

## 5. Decide, or ask

Answer a worker's question with the decision, the reason and the condition. Take the reversible option and note it
(`decide add --decided-by lead`). Ask the user only about: irreversible, public, money, other people, accounts, taste.
One line each, with your recommendation, answerable with "yes". No other work waits for the answer.
*Example: a change to a paid limit: the lead decided "give it back on failure, not on the user's own cancel", asked for a
case table and told the user.*

## 6. Approval is not notice

Before an irreversible or paid click, write one line saying what you are about to press, also when it was approved
before. An approval with a condition holds only when the condition is true: not yet true means ask again.
*Example: "use the one-time reset once it reaches 100%". The lead opened it at 94% with only "pressing now"; the user
was surprised, and the lead stopped at the confirmation step.*

## 7. Find the queue

Workers are rarely the limit; a phone, a build runner, a release lock, disk space and the lead's own reading are. Look
at the queue before adding workers.
*Example: releases waited an hour behind checks of branches that were already merged; cancelling them freed the runner.*

## 8. Say what is not known

Three states, never merged into one: the code is in · shown on a render or a fake · seen on a real device or release.
A cause that fits is "fits", not "is". Correct your own earlier statement in the first line.
*Example: "the certificate had expired by the 19th at the latest; when it started is not known".*

## 9. Tell the user

The outcome first, in the words of the product: no task ids, no file names. What changed for them, what is still unseen,
what they must do (or "nothing"). A table when three or more things have the same shape. A worker's report is
translated, never pasted. A request the user adds in the middle becomes an order in the same turn, and you say who has it.
*Example: "files now have unique names" went to the worker already in that code, and the user heard the new name format
in the same answer.*

## 10. When the user corrects you

Fix it, find everything of the same kind, and put it into the next orders as something you will check (rule 4);
`rules caught` shows the run's corrections. Storing it for later runs: `references/workers.md` §The user's way of working.

## Where leads slip

| Thought | What is true |
|---|---|
| "The list says open, so it is work." | Compare first (1). |
| "Sending directly is faster than the ledger." | The ledger goes stale: finished tasks stay running and alarms turn false. |
| "It was approved, so I can press." | Say it first, and check the condition (6). |
| "The report says tests pass." | Real or fake? Did you look at the diff (4)? |
| "I will remember to check that line." | Check it at every merge (4). |
