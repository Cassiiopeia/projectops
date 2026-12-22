# check — inspect only the code that just changed

> When to read: "is what I just wrote OK?", "look before I commit", "any odd comments?", or when one AI task has finished.

Goal: catch the smells one round of vibe coding left behind **the moment they appear**. Do not look at everything.

## 1. Collect

```
diff PATH                 # uncommitted changes (default --base HEAD)
diff PATH --base develop  # the whole branch
```

`personal_comment_rules` in the output (or `comment-rules PATH`) are the user's own comment rules. They come before
the surrounding file and the repo style: rules > surrounding file > `comment_style` > conventions §7.7.

## 2. Judge each item

| Output | What to look at | Action |
|---|---|---|
| `stale_comment_suspects` | Code changed, but the comment above it or the enclosing function's doc comment did not | Read whether the comment describes **the current behavior**; if not, fix it (most important) |
| `added_comment_problems` | History wording, issue numbers, conversation leftovers, filler, banners, full-sentence endings, long blocks in new comments (`kinds`) | Rewrite in the comment style in force (personal rules, then `scan` `comment_style`): the current behavior or reason in one line. History and issue numbers go in the commit message |
| `kinds: restates_next_line` | A new one-line comment whose words are all in the code line below it | Delete it unless it says something that line does not |
| `rewritten_existing_comments` | Only the comment was rewritten; the code is unchanged | Revert it (do not fix comments on code you did not touch) |
| `new_definitions[].similar_existing` | Existing definitions whose names resemble a new function or class | Open the existing one; if it does the same job, switch to reusing it |
| `new_boolean_names` · `new_naming_problems` | Booleans without a prefix, abbreviations, meaningless names | Rename |
| `ledger_new_violations` | New violations of a frozen rule | Fix the code. **Do not add lines to the frozen list** |

For each addition, ask whether deleting or reusing existing code would do the same; prefer that.

`similar_existing` is only a candidate based on shared name words. If it does a different job, leave it.

Test every comment you add, here and in refactor, before you show it: does the code read the same without it? If yes, delete it.
Then check it against each personal comment rule. Comments on code you did not touch stay as they are (§7.6).

## 3. Show, then fix

Show the fix list briefly with `file:line` and fix only what is approved. If the user already said "fix everything", fix right away.
After fixing, run the existing tests and `ledger PATH check`.

## 3.5 A correction to a comment

When the user rejects or rewrites a new comment ("is this needed?", "simpler"):

1. Say the correction as one rule in one line, and apply it at once to every new comment in the current diff.
2. Keep following it for the rest of the session, for every comment you write.
3. Offer once to save it: "Save this as a comment rule for every repo (or only this one)?" Do not ask again for the same correction.
4. On a yes, run pro-orchestra's `style add` (the `save_command` of `comment-rules`): the id starts with `comment-`,
   `--text` in English, the user's own words in `--text-user`, the rejected comment as `--bad`, the wanted one as `--good`,
   and `--projects owner/repo` when it is for this repo only. Then `comment-rules PATH` shows it.
   Without pro-orchestra, say in one line that it cannot be saved; the session rule still holds.

## 4. If it keeps repeating

If the same smell shows up in every check, propose turning that pattern into a rule (the same way as `refactor.md` step 5).
