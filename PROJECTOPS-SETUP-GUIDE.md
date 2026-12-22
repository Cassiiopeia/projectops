# projectops setup guide

The install is done. Commit and push it, and the release automation works. Everything below is optional or needed only when you use that feature.

## 1. Commit, push, create the deploy branch

```bash
git add .
git commit -m "chore: set up projectops"
git push -u origin main
git fetch origin main
git push origin origin/main:refs/heads/deploy
```

You work on `main`. To release, open a pull request from `main` to `deploy`: the version is decided, release notes are written and the pull request merges itself.

- The branch names come from `version.yml`. If your install screen showed other names, use those.
- Create `deploy` only after `main` has the workflows: a release pull request runs the workflow file of the target branch.
- If you chose a development branch instead, you work on that branch and release with a pull request into `main`.

## 2. Secrets for deployment

The install screen lists the secrets your workflows need. Add them in **Settings > Secrets and variables > Actions**. Until then those workflows fail. Also fill in any `__NAME__` value the screen listed, inside `.github/workflows/`.

## 3. AI release notes (optional)

Release notes already work: they are built from your commit messages, free and without any key. For smoother wording add one secret:

| Service | Secret name | Free tier |
|---|---|---|
| [Google Gemini](https://aistudio.google.com/apikey) | `GEMINI_API_KEY` | yes |
| Groq | `GROQ_API_KEY` | yes |
| Mistral | `MISTRAL_API_KEY` | yes |
| OpenAI | `OPENAI_API_KEY` | no |
| Anthropic | `ANTHROPIC_API_KEY` | no |

A wrong key or an exceeded limit never stops a release; it falls back to the commit summary.

## 4. GitHub token (optional)

Releases work without it. Add it when branch protection blocks the automatic merge, or when follow-up workflows do not start.

1. GitHub > Settings > Developer settings > Personal access tokens (classic) > Generate new token, scopes `repo` and `workflow`.
2. In the repository, add it as the secret `_GITHUB_PAT_TOKEN`.

## 5. Create the labels (recommended)

Open the **Actions** tab > **PROJECT-SYNC-GITHUB-LABELS** > **Run workflow**, once. Without it the status labels do not exist in the repository and label-based automation is silently ignored.

## 6. CodeRabbit (only if you chose it)

Sign in at [coderabbit.ai](https://coderabbit.ai) with GitHub and enable this repository. Public repositories are free (3 reviews per hour); private ones need a paid plan.

<!-- projectops:setup-wizards -->
## Store and deployment setup wizards

Store workflows need the secrets and files these wizards produce. Open the page in a browser and follow the steps.

<!-- generated: project-types:setup-wizards -->
- **iOS TestFlight wizard**: [`.github/util/flutter/testflight-wizard/testflight-wizard.html`](.github/util/flutter/testflight-wizard/testflight-wizard.html) · [guide](https://cassiiopeia.github.io/projectops/flutter-testflight-wizard) <!-- type:flutter -->
- **Android Play Store wizard**: [`.github/util/flutter/playstore-wizard/playstore-wizard.html`](.github/util/flutter/playstore-wizard/playstore-wizard.html) · [guide](https://cassiiopeia.github.io/projectops/flutter-playstore-wizard) <!-- type:flutter -->
- **Firebase App Distribution wizard**: [`.github/util/flutter/firebase-wizard/firebase-wizard.html`](.github/util/flutter/firebase-wizard/firebase-wizard.html) · [guide](https://cassiiopeia.github.io/projectops/flutter-firebase-wizard) <!-- type:flutter -->
- **Kakao and Google sign-in wizard**: [`.github/util/flutter/oauth-wizard/oauth-wizard.html`](.github/util/flutter/oauth-wizard/oauth-wizard.html) · [guide](https://cassiiopeia.github.io/projectops/flutter-oauth-wizard) <!-- type:flutter -->
<!-- /generated -->

To see what is still missing, ask your agent "is the store deployment ready?": `pro-github` `secrets check` lists missing secrets and files without reading secret values.
<!-- /projectops:setup-wizards -->

## Check the install

```bash
npx projectops --mode doctor
```

Set `GITHUB_TOKEN` as well to check the repository settings too. Run `npx projectops` again to change options or update.

## Agent skills (optional)

`npx projectops --mode skills` installs the skills for Claude Code, Cursor, Codex, Gemini CLI, Copilot, PI and omp.

## Troubleshooting

- **A workflow does not run**: check that the branch it runs on has the workflow file.
- **`Permission denied to github-actions[bot]`**: use a classic token with `repo` and `workflow`, and check the organization token policy. Organizations also need "Allow GitHub Actions to create and approve pull requests" and "Allow auto-merge".
- **Version files disagree**: `.github/scripts/version_manager.sh sync`

[Documentation](https://cassiiopeia.github.io/projectops/) · [Report a problem](https://github.com/Cassiiopeia/projectops/issues/new/choose)
