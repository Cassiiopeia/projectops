// --help text in each supported language. English is the default (see src/i18n).
//
// AI agents read this screen more than people do. So it states not only "what it does" but also
// when questions appear · what happens if omitted · what changes in the repo.
// Value lists and per-flag details live in src/core/options-schema.js (source of truth); `--mode options --json` prints them as is.
// Every flag in args.js must appear in both the English and Korean help texts — add new flags to both.
import { getLang } from "../i18n/index.js";
import { VALID_TYPES } from "../core/project-types.js";
import koreanHelp from "../i18n/help.ko.js";

// Help column where option descriptions start
const HELP_DESCRIPTION_INDENT = " ".repeat(27);
// Type ids per help line (keeps lines under 80 columns)
const TYPES_PER_HELP_LINE = 4;

// "supported:" list from the registry, wrapped and aligned under the first id
function typeListLines(prefix) {
  const lines = [];
  for (let index = 0; index < VALID_TYPES.length; index += TYPES_PER_HELP_LINE) {
    // Hangul and other wide characters take two terminal columns
    const lead = index === 0 ? prefix : " ".repeat(prefix.length + (prefix.match(/[^\x00-\x7f]/g) || []).length);
    lines.push(HELP_DESCRIPTION_INDENT + lead + VALID_TYPES.slice(index, index + TYPES_PER_HELP_LINE).join(" "));
  }
  return lines.join("\n");
}

const HELP_EN = `projectops — installs and updates GitHub automation (versioning, release notes, CI/CD, issue templates, agent skills)

Usage:
  npx projectops [options]

An AI agent or CI job should always run:   npx projectops --mode <mode> --force [flags]
and read the full option table first:      npx projectops --mode options --json

How it decides (read this before scripting)
  - No --mode, or --mode interactive: asks questions in the terminal. Needs a TTY; fails without one.
  - Any other --mode: asks NOTHING. Every value comes from the flags you pass, then the values stored in version.yml,
    then the defaults. Without a TTY, --force is also required.
  - --force: skips every confirmation (including the breaking-changes warning). It never overwrites a file you changed:
    that file is kept and a copy of the new template is saved in .github/.projectops/incoming/.
  - Running the same command twice changes nothing that is already current.

Modes  (-m, --mode MODE)
  full        everything: version.yml, workflows, scripts, issue/PR templates, setup guide (.coderabbit.yaml only with --coderabbit)
  workflows   only .github/workflows plus the scripts, config and util they use. version.yml is not regenerated:
              only its deploy block and branch keys are updated
  version     only version.yml, the README version section and the version scripts
  issues      only issue and discussion templates
  skills      install or update agent skills for supported IDEs
  doctor      read-only diagnosis of the install and repository settings. Writes nothing. Exit code 0 even when it finds problems
  options     prints every flag and every version.yml key with when-to-use, effect and default (add --json). Writes nothing
  interactive asks questions (default when no --mode is given)

Options
  -t, --type CSV           project types, comma separated, first = primary (e.g. spring,react,python)
${typeListLines("supported: ")}
                           omitted: auto-detected from files in the repo root (nothing found = basic)
                           (next was merged into react: use react for Next.js)
      --project-version V  initial version, only when version.yml does not exist yet (an existing value is always kept)
      --paths "t=p,..."    per-type project folders for monorepos, e.g. flutter=app,react=client. Folders must exist inside the repo
      --intent KIND        app | library | both | none | manual. Decides which deploy/publish questions exist.
                           omitted: inferred from --deploy/--publish
      --release-branch NAME
                           The branch that deploys. Another branch: work goes to the default branch, a default > NAME PR
                           releases, no develop. The default branch name: develop flow (develop > default PR).
                           Omitted: deploy for new installs, the stored layout for existing installs
      --label-style STYLE  en = 'status: todo' labels, ko = legacy Korean names. New installs en, existing installs keep ko
      --language LANG      en | ko. Language of issue/PR templates, bot comments and version.yml comments written into the repo
                           (not the CLI screen — that is --lang). New installs en, existing installs keep the stored value
      --issue-comment-language LANG  repo | auto | en | ko. Language of the issue helper comment (auto = the issue's own, default repo)
      --deploy TARGET      where the app is deployed, pick one: docker-ssh (SSH + Docker server workflows) | vercel | none
                           omitted: docker-ssh for spring, python, react; other types ignore it
      --deploy-style STYLE how that server deploy swaps containers: simple (one container) | nginx | traefik (zero downtime)
                           omitted: simple for new installs, existing installs keep their workflows as they are
      --template latest    templates of the main branch instead of the installer's version
      --allow-downgrade    install over a later template version
      --publish CSV        publish targets: nexus,npm,github-packages,crates,github-release. omitted: none
      --development-branch NAME   development branch, only when the default branch deploys. Default develop
      --create-development-branch   create the development branch from the default branch and push it to origin when it
                           is missing. Does nothing if it exists. A failed push does not fail the run; the summary prints
                           the command to run yourself. Layout chosen in this run: on; otherwise off
      --no-create-branch   never create or push the deploy or development branch (the summary prints the command)
      --deploy-trigger-branch / --deploy-branch   old names of --release-branch / --development-branch (deprecated)
      --secret-backup / --no-secret-backup   upload GitHub Secrets to your server over SSH (needs SERVER_* secrets). omitted: excluded
      --ai-summary / --no-ai-summary         AI change summary comment on work PRs. Works with no extra setup. omitted: included
      --coderabbit / --no-coderabbit         install .coderabbit.yaml (only --mode full). Needs the CodeRabbit GitHub app. An existing
                                             file is overwritten and saved as .bak. omitted: off, unless version.yml already stores on.
                                             This is PR code review only; release notes do not depend on it
      --projects-sync / --no-projects-sync   keep a GitHub Projects board's Status in step with issue labels. Needs the secret
                                             _GITHUB_PAT_TOKEN and variable PROJECT_URL. omitted: off for new installs, kept if installed
      --issue-assignment / --no-issue-assignment   let contributors claim 'good first issue' / 'help wanted' issues with
                                             /assign; claims with no PR are released after 7 days. omitted: off for new installs, kept if installed
      --ci-minutes-saver / --no-ci-minutes-saver   private repos: CI on PRs only, docs-only changes skipped,
                                             iOS CI build and secret backup on manual dispatch only. omitted: off
      --remove-legacy      rename retired old-generation workflows to .bak so they stop running next to their replacements.
                           omitted: they stay and are only listed (an old deploy workflow may be your only live deployment)
      --nexus / --no-nexus, --npm-publish / --no-npm-publish  (deprecated: use --publish nexus / --publish npm)
      --force, -y, --yes   skip every confirmation, use defaults for anything not given
      --json               with --mode options: JSON instead of text
      --lang en|ko         language of the CLI screen (default: system language, en in CI and with --force)
  -v, --version            print the projectops version
  -h, --help               show this help

Where results go
  stderr          a completion summary: files kept, retired workflows still installed, workflows not installed and why,
                  placeholders still to fill (__NAME__), secrets to register, next steps
  .github/.projectops/logs/        why each decision was made (.log for people, .jsonl for programs)
  .github/.projectops/incoming/    new template copies of files that were kept or not installed
  exit code       0 = completed, 1 = invalid arguments or a failed run (the message says which)

Examples
  npx projectops --mode options --json                         # every option, value, default and effect (read-only)
  npx projectops --mode doctor                                 # diagnose this install (read-only)
  npx projectops --mode full --force                           # install or update everything, stack auto-detected
  npx projectops --mode full --force --type spring,react       # explicit stacks
  npx projectops --mode workflows --force                      # refresh only workflows, scripts and config
  npx projectops --mode workflows --force --remove-legacy      # also retire old-generation workflows
  npx projectops --mode full --force --coderabbit              # also install the CodeRabbit review config
  npx projectops --mode workflows --type flutter --paths "flutter=app" --force
  GITHUB_TOKEN=ghp_... npx projectops --mode doctor            # include repository settings
`;

export function helpText(lang = getLang()) {
  return lang === "ko" ? koreanHelp(typeListLines("지원: ")) : HELP_EN;
}
