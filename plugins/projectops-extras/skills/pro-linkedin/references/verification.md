# What has been verified, and where

Three levels: the CLI's logic was run end to end against local test pages shaped like LinkedIn; on the real site
(English interface) the screens were only **read** (opened and matched, nothing typed, saved or sent); no action has yet
been **completed** on the real site with this skill.

| Action | Test pages | Real site, read only | Not yet seen on the real site |
|---|---|---|---|
| `award-add` | passed | every box, `Save`, `Add media` → `Add an image`, image file input | media window after upload, result of saving |
| `award-edit` | passed | `/edit/forms/<id>/` and every box, `Save` | result of saving |
| `cert-add` · `cert-edit` | passed | every box of the new form (both date pairs), `Save` | edit form, result of saving |
| `post` | passed | `Start a post`, text box, `Media`, `Next`, `Post` (disabled while empty) | typed text, image preview, the published post |
| `comment` | passed | post permalink, comment box | the send button (appears only after typing), the new comment |
| `reply` | passed | finding one comment, `Reply`, its box and the `Reply` button next to it | the sent reply |
| `photo` | passed (`result_unknown` by design) | `Profile photo` → `Update` → `Upload photo` → file input | editor after upload, `Save changes` after a new file |
| `read honors` · `certifications` · `comments` | passed | the commands themselves returned the entries | — |

Seen on the real site:

- The composer's text box is named only by its placeholder (`Share your thoughts ...`).
- List pages are not built from list items; one entry is the largest box around its edit link that holds no other entry.
- A comment is an element whose `componentkey` holds `:li:comment:`, wrapped twice with the same text.
- The reply box starts with the person's mention; `fill` replaces it, so the reply is sent without a mention.
- Korean labels in `recipes.json` were not checked.

Known from that earlier run:

- Input ids on the edit forms change between visits; find boxes by their label.
- After saving a new entry the address can stay on `/forms/new/`; the entry showing in the list is the proof.
- The Google sign-in button on LinkedIn's login page lives in an iframe and opens a second window. That window can stall
  on its loading bar while it is behind the first one; bring it to the front.

So the first real use of an action is a trial: run `fill`, check the screenshot with the user, and only then `submit`.
Expect `not_found` on a label and fix it with `override`. When an action has worked on the real site, `history` shows the date on that computer.
