// Simple copy functions (always-overwrite kind): scripts, config, issue, discussion, setup guide.
import { join, basename } from "node:path";
import { chmodSync, readdirSync, readFileSync, writeFileSync } from "node:fs";
import { PATHS } from "../paths.js";
import { exists, copyFileSync, copyDirSync, writeText } from "../fsutil.js";
import { ensureIgnoreLines } from "./gitignore.js";
import { collectReferencedScripts } from "./script-references.js";
import { t } from "../../i18n/index.js";

// iOS Fastfile template: source (Flutter wizard) > generated copy under .github/scripts (read by expo_app.py)
const FASTFILE_TEMPLATE_SOURCE = ".github/util/flutter/testflight-wizard/templates/Fastfile.ios.template";
const FASTFILE_TEMPLATE_COPY = "ios_fastlane/Fastfile.ios.template";

// .github/scripts/.gitignore: Python bytecode caches made when the scripts run
const SCRIPTS_GITIGNORE = "__pycache__/\n*.pyc\n";

// Always overwrite only the version management/release note scripts + chmod +x.
// version_manager is a .sh (delegating shim) + .py (real logic) pair — both must be copied to work.
// The changelog provider ladder (5 .py files) is called by the RELEASE-CHANGELOG workflow fallback-summary,
// so it must be copied too for release note generation to work in user projects.
// issue_helper.py is called by the SUH-ISSUE-HELPER workflow — must be copied with it.
export function copyScripts(tempDir, targetRoot = ".") {
  const scripts = [
    "version_manager.sh", "version_manager.py",
    "changelog_manager.py",
    "truncate_release_notes.sh", "truncate_release_notes.py",
    "issue_helper.py",
    // Shared GitHub REST calls. issue_helper, changelog_notice, pr_summary_comment, dispatch_downstream,
    // close_issues_on_release and store_deploy_config import it, so without it all those workflows break.
    "github_api.py",
    // Called when the release workflow merges without a PAT and then wakes follow-up workflows.
    "dispatch_downstream.py",
    // Called when the AI PR SUMMARY workflow writes or updates the summary comment.
    "pr_summary_comment.py",
    // Called when the QA issue bot builds its post text. Language is options.language in version.yml.
    "qa_bot_messages.py",
    // Reports how the release notes were made and suggests alternatives when AI was unavailable.
    "changelog_notice.py",
    // Called when the Flutter build workflow settles .env and dart-define in one place.
    // Does nothing in repos without the config (.github/config/build-profile.json).
    "apply_build_profile.py",
    // A push run of a store workflow waits for its version bump (imported by store_build_guard.py).
    "version_bump_wait.py",
    // Build number rules for iOS/Android test builds and iOS releases. The only home of the numbering rules.
    "build_number.py",
    // Step outputs ($GITHUB_OUTPUT) + JSON result line, imported by build_number, ios_release and expo_app
    "github_output.py",
    // App Store Connect lookups. Used by ios_release.py, so it must be copied with it.
    "asc_client.py",
    // Says what to run when an iOS job got no runner.
    "ios_runner_help.py",
    // Lowest Xcode per date for iOS uploads, read by ios_runner_help.py.
    "ios_upload_requirements.json",
    // Whether App Store screenshots changed (by checksum); app Fastfiles that upload pictures call it.
    "ios_screenshots.py",
    // iOS version pre-check, upload rejection classification, retries from archive to upload.
    "ios_release.py",
    // Pure rules imported by ios_release.py (version closing, upload error classification, IPA check), copied with it.
    "ios_release_rules.py",
    // Xcode selection for Flutter iOS builds (empty = latest on the runner) and missing SDK diagnosis. The only home of the selection rules.
    "select_xcode.py",
    // React Native Expo build helpers: package manager, app config, version into app.json, iOS signing files
    "expo_app.py",
    // Closes issues labelled done when a release is merged. Works only in repos with the close_on_release option on.
    "close_issues_on_release.py",
    // Issue claiming (/assign) logic, loaded by PROJECT-COMMON-ISSUE-ASSIGNMENT through require(), which the
    // copy guard does not see. Does nothing unless that optional workflow is installed.
    "issue_assignment.cjs",
    // Reads the Play Store/TestFlight deploy mode from the code config (.github/config/store-deploy.json).
    "store_deploy_config.py",
    // show, check and set for that config (called through store_deploy_config.py): what an automatic release does, what would override it.
    "store_deploy_switchboard.py",
    // Holds Play uploads while the first production review runs (android.wait_for_review). Does nothing when off.
    "play_review_gate.py",
    // Release-notes block of a release PR body: markers, readers of other tools, safe writing. Imported by changelog_manager and store_notes.
    "release_notes.py",
    // Prepares store release notes per language. Does nothing without store_locales in version.yml.
    "store_notes.py",
    // Starts the built AAB on an emulator before the Play upload (Flutter and Expo Play workflows).
    "android_smoke.py",
    // Store review policy, decision rules and the submit queue (App Store version in review). Called by the iOS deploy
    // workflows, the store-queue workflow and the Fastfile. Also copied into the pro-changelog-deploy skill (sync_extras.py).
    "store_review.py",
    // Tester notes for Firebase App Distribution and TestFlight test builds Imports i18n/messages.py.
    "test_build_notes.py",
    // Restores Firebase config files from secrets in the Flutter build workflows (CI, Android, iOS).
    "firebase_config_files.py",
    // Flutter CI toolchain version check.
    "toolchain_versions.py",
    "changelog_providers/_common.py", "changelog_providers/ladder.py",
    "changelog_providers/commit.py", "changelog_providers/copilot.py",
    "changelog_providers/openai_compatible.py",
  ];
  // Guard: any script a template workflow calls, and the local files it loads, is copied even when
  // the list above misses it. The list stays the documented set; add new scripts to it with a reason.
  const scriptsToCopy = new Set([...scripts, ...collectReferencedScripts(tempDir)]);
  let copied = 0;
  for (const s of scriptsToCopy) {
    const src = join(tempDir, PATHS.scriptsDir, s);
    if (exists(src)) {
      const dst = join(targetRoot, PATHS.scriptsDir, s);
      copyFileSync(src, dst);
      try { chmodSync(dst, 0o755); } catch { /* chmod is meaningless on Windows etc. */ }
      copied++;
    }
  }
  // Shared iOS Fastfile (wizard template = single source). React Native Expo repos have no .github/util/flutter,
  // so expo_app.py reads this generated copy. Never edit the copy by hand.
  const fastfileTemplate = join(tempDir, FASTFILE_TEMPLATE_SOURCE);
  if (exists(fastfileTemplate)) {
    copyFileSync(fastfileTemplate, join(targetRoot, PATHS.scriptsDir, FASTFILE_TEMPLATE_COPY));
    copied++;
  }
  // Message catalog: scripts read it at runtime. Copying the whole folder instead of a list
  // lets a translator add a single json file without changing anything else.
  const i18nSrc = join(tempDir, PATHS.scriptsDir, "i18n");
  if (exists(i18nSrc)) {
    for (const f of readdirSync(i18nSrc)) {
      if (!/\.(py|json|cjs)$/.test(f)) continue; // Skip __pycache__ etc. (cjs: workflow comment runtime)
      copyFileSync(join(i18nSrc, f), join(targetRoot, PATHS.scriptsDir, "i18n", f));
      copied++;
    }
  }
  // The scripts folder carries its own ignore rule (same pattern as logs/ and incoming/, root .gitignore untouched):
  // running the scripts writes __pycache__ next to them, which commit steps staging everything would pick up
  ensureIgnoreLines(join(targetRoot, PATHS.scriptsDir, ".gitignore"), SCRIPTS_GITIGNORE);
  return copied;
}

// Overwrite the whole .github/config folder. Skip if missing.
export function copyConfigFolder(tempDir, targetRoot = ".") {
  const src = join(tempDir, ".github", "config");
  if (!exists(src)) return false;
  copyDirSync(src, join(targetRoot, ".github", "config"));
  return true;
}

// Remove the assignees line from issue templates copied into the user repo.
// The source names this repo's owner, who must not become the assignee of new issues in someone else's repo.
// Assignees are set by the issue helper and QA bot from version.yml settings.
// Only lines in the front matter (between the first and second ---) — the same text in the body is left alone.
// Returns repo-root relative paths of changed files. Must be called after the overlay is applied (the overlay puts it back).
export function stripIssueTemplateAssignees(targetRoot = ".") {
  const dir = join(targetRoot, ".github", "ISSUE_TEMPLATE");
  if (!exists(dir)) return [];
  const changed = [];
  for (const name of readdirSync(dir).filter((f) => f.endsWith(".md"))) {
    const file = join(dir, name);
    const text = readFileSync(file, "utf8");
    const m = text.match(/^(---\r?\n)([\s\S]*?)(\r?\n---)/);
    if (!m) continue;
    const front = m[2].split(/\r?\n/).filter((l) => !/^assignees:/.test(l)).join("\n");
    if (front === m[2]) continue;
    writeFileSync(file, text.replace(m[0], `${m[1]}${front}${m[3]}`));
    changed.push(`.github/ISSUE_TEMPLATE/${name}`);
  }
  return changed;
}

// Overwrite all of .github/ISSUE_TEMPLATE/ + PULL_REQUEST_TEMPLATE.md.
export function copyIssueTemplates(tempDir, targetRoot = ".") {
  const srcIssue = join(tempDir, ".github", "ISSUE_TEMPLATE");
  // Files starting with `projectops-` are this repo's (projectops itself) issue forms and are not copied to user repos.
  if (exists(srcIssue)) copyDirSync(srcIssue, join(targetRoot, ".github", "ISSUE_TEMPLATE"), { filter: (src) => !basename(src).startsWith("projectops-") });
  const srcPr = join(tempDir, ".github", "PULL_REQUEST_TEMPLATE.md");
  if (exists(srcPr)) copyFileSync(srcPr, join(targetRoot, ".github", "PULL_REQUEST_TEMPLATE.md"));
}

// All of .github/DISCUSSION_TEMPLATE/. Skip if missing.
export function copyDiscussionTemplates(tempDir, targetRoot = ".") {
  const src = join(tempDir, ".github", "DISCUSSION_TEMPLATE");
  if (!exists(src)) return false;
  copyDirSync(src, join(targetRoot, ".github", "DISCUSSION_TEMPLATE"));
  return true;
}

// Writes .github/PROJECTOPS-SETUP-GUIDE.md (not the root: that is the project's public front page), keeping only
// the type-tagged lines of the repo's types. Skip if the source is missing.
export const SETUP_GUIDE_NAME = "PROJECTOPS-SETUP-GUIDE.md";
export const SETUP_GUIDE_PATH = `.github/${SETUP_GUIDE_NAME}`;
// The guide follows the repo language: English at the template root, translations beside the language overlays
const TRANSLATED_GUIDES = { ko: join(".github", "i18n", "PROJECTOPS-SETUP-GUIDE.ko.md") };

export function copySetupGuide(tempDir, targetRoot = ".", typeIds = [], language = "en") {
  const translated = TRANSLATED_GUIDES[language] ? join(tempDir, TRANSLATED_GUIDES[language]) : "";
  const src = translated && exists(translated) ? translated : join(tempDir, SETUP_GUIDE_NAME);
  if (!exists(src)) return false;
  const filtered = filterSetupGuideByTypes(readFileSync(src, "utf8"), typeIds);
  writeText(join(targetRoot, SETUP_GUIDE_PATH), relinkSetupGuide(filtered, targetRoot));
  // An older install left a copy at the root: the user's file, so only say it is there
  if (exists(join(targetRoot, SETUP_GUIDE_NAME))) console.error(t("done.guideRootCopy", { old: SETUP_GUIDE_NAME, path: SETUP_GUIDE_PATH }));
  return true;
}

// Relative link and its " · " separator: [text](target)
const GUIDE_LINK = /\[[^\]]*\]\((?![a-z]+:|#)([^)\s]+)\)( · )?/gi;

// Root-relative links > links relative to .github/; a link whose target was not installed is removed
export function relinkSetupGuide(text, targetRoot = ".") {
  return text.replace(GUIDE_LINK, (match, target) => {
    const [path] = target.split("#");
    if (!exists(join(targetRoot, path))) return "";
    const relative = path.startsWith(".github/") ? target.slice(".github/".length) : `../${target}`;
    return match.replace(`](${target})`, `](${relative})`);
  });
}

// Section markers: <!-- projectops:<name> --> ... <!-- /projectops:<name> -->, removed whole when no tagged line is kept
const GUIDE_SECTION_START = /^<!-- projectops:[a-z-]+ -->$/;
const GUIDE_SECTION_END = /^<!-- \/projectops:[a-z-]+ -->$/;
const GUIDE_TYPE_TAG = / <!-- type:([a-z0-9-]+) -->$/;
// Generated block bounds: template-only, meaningless in the installed guide
const GUIDE_GENERATED_MARKER = /^<!-- (generated: [^>]+|\/generated) -->$/;

/**
 * Guide text > guide for these types: tagged lines of other types dropped, tags and markers removed,
 * sections left with no tagged line removed whole
 */
export function filterSetupGuideByTypes(text, typeIds = []) {
  const output = [];
  let section = null; // { lines, keptTaggedCount } while inside a section
  for (const line of text.split("\n")) {
    if (GUIDE_SECTION_START.test(line)) {
      section = { lines: [], keptTaggedCount: 0 };
      continue;
    }
    if (section && GUIDE_SECTION_END.test(line)) {
      if (section.keptTaggedCount > 0) output.push(...section.lines);
      section = null;
      continue;
    }
    if (GUIDE_GENERATED_MARKER.test(line)) continue;
    const target = section ? section.lines : output;
    const tag = line.match(GUIDE_TYPE_TAG);
    if (!tag) {
      target.push(line);
      continue;
    }
    if (!typeIds.includes(tag[1])) continue;
    target.push(line.slice(0, tag.index));
    if (section) section.keptTaggedCount += 1;
  }
  if (section) output.push(...section.lines);
  return output.join("\n");
}
