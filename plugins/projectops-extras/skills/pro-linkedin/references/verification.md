# What has been verified, and where

Two different things: the CLI's logic was run end to end against local test pages shaped like LinkedIn; the labels
and addresses for the real site are mostly taken from general knowledge and not yet seen there.

| Action | Test pages | Real site with this skill | Earlier observation on the real site |
|---|---|---|---|
| `award-add` | passed | not run | Added once by hand-driven browser control: address, field labels, `Add media` → `Add an image` → `Save` → `Save` |
| `award-edit` | passed | not run | Edited once: `/edit/forms/<id>/`, change, one `Save` |
| `post` · `comment` · `reply` | passed | not run | none |
| `cert-add` · `cert-edit` | passed | not run | none |
| `photo` | passed | not run | none |
| `read honors` · `certifications` · `comments` | passed | not run | none |

Known from that earlier run:

- Input ids on the edit forms change between visits; find boxes by their label.
- After saving a new entry the address can stay on `/forms/new/`; the entry showing in the list is the proof.
- In a fresh pro-launch window the Google sign-in button on LinkedIn's login page once showed empty. If it does, the user can sign in with email and password, or the window can be opened without stealth (`web open --no-stealth`) after `web close`.

So the first real use of an action is a trial: run `fill`, check the screenshot with the user, and only then `submit`.
Expect `not_found` on a label and fix it with `override`. When an action has worked on the real site, `history` shows the date on that computer.
