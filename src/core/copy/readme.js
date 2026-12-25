// Add the README version section.
import { join } from "node:path";
import { existsSync, readFileSync, appendFileSync } from "node:fs";
import { readUserText } from "../fsutil.js";

const MARKER = "<!-- AUTO-VERSION-SECTION";
// ## (최신 버전|최신버전|Latest version|Version|버전) : vX.Y.Z (case-insensitive)
const VERSION_LINE_RE = /##\s*(최신\s*버전|최신버전|Latest\s+version|Version|버전)\s*:\s*v[0-9]+\.[0-9]+\.[0-9]+/i;

// Section text per repo language (same values as readme.version_heading in .github/scripts/i18n)
const SECTION_TEXT = {
  en: { heading: "Latest version", changelogLink: "View the full version history" },
  ko: { heading: "최신 버전", changelogLink: "전체 버전 기록 보기" },
};

// Skip if README.md is missing. Skip if the marker or a version line exists. Otherwise append at the end of the file.
// Returns 'skip-no-readme' | 'skip-marker' | 'skip-version-line' | 'added'
// language defaults to ko — keeps results unchanged for existing callers that pass no language
export function addVersionSectionToReadme(version, targetRoot = ".", language = "ko") {
  const p = join(targetRoot, "README.md");
  if (!existsSync(p)) return "skip-no-readme";
  const { text: content, encoding } = readUserText(p);
  if (content.includes(MARKER)) return "skip-marker";
  // An unknown code page is most likely cp949: read it as such to find a Korean version heading
  const isUnknownEncoding = encoding === "latin1";
  const headings = isUnknownEncoding ? new TextDecoder("euc-kr").decode(readFileSync(p)) : content;
  if (VERSION_LINE_RE.test(headings)) return "skip-version-line";

  // Only ASCII can be added to a file whose encoding is unknown
  const text = isUnknownEncoding ? SECTION_TEXT.en : SECTION_TEXT[language] ?? SECTION_TEXT.ko;
  // The appended body starts with a blank line + "---" (assumes the original file ends with a newline).
  const section =
    "\n" +
    "---\n" +
    "\n" +
    "<!-- AUTO-VERSION-SECTION: DO NOT EDIT MANUALLY -->\n" +
    `## ${text.heading} : v${version}\n` +
    "\n" +
    `[${text.changelogLink}](CHANGELOG.md)\n`;
  appendFileSync(p, section, encoding);
  return "added";
}
