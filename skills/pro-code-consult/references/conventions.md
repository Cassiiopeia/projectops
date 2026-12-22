# Coding rules and clean code principles (shared by Flutter · Spring · Python · JavaScript)

This document gives one set of criteria for judging code on any stack.
There is one goal: **code where fixing one place fixes everything correctly, and where names alone show the meaning.**
An Apple-style redesign could be applied to dozens of screens at once because colors, spacing and components lived in one common place.
Apply the same approach to every area (design, API, config, assets, copy).

---

## 1. Three core principles

1. **Single Source of Truth**
   Keep the source of a value, rule or asset in one place only. Everything else references that source or is generated from it. Hand-made copies always drift apart eventually.
2. **Extract on the third (Rule of Three)**
   - Up to **2 places**, keep the code or value where it is. Premature abstraction is harder to read.
   - When a **3rd place** appears, extract it to a common point right away. Do not postpone.
   - Exception: brand assets (logo, colors, fonts), config values (URLs, key names, bundle IDs) and legal text get a single source from the start, **even at 2 places**. When they drift, users notice immediately or it causes an outage.
3. **The name is the explanation**
   The name alone must tell you what something is and what it does. Long names are fine. If a comment has to supplement a name, rename it.

---

## 2. Naming

### 2.1 Common rules
| Target | Rule | Good | Bad |
|---|---|---|---|
| Boolean variables, properties, getters | Start with `is` / `has` / `can` / `should` | `isDarkMode`, `hasUnreadNotification`, `canSubmitAnswer`, `shouldShowOnboarding` | `dark`, `flag`, `loaded`, `check` |
| Functions, methods | Start with a verb that says what it does | `fetchDailyQuestionSet`, `calculatePassReadinessPercent`, `saveSelectedThemeMode` | `data()`, `process()`, `handle()`, `doIt()` |
| Boolean-returning functions | Phrased as a question | `isAnswerCorrect(...)`, `hasExpiredToken()` | `checkAnswer(...)` (you cannot tell what it returns) |
| Collections | Plural, or `...List` / `...ById` | `questionSummaries`, `topicNameById` | `qList`, `data`, `arr` |
| Numbers with units | Unit as a suffix | `timeoutSeconds`, `bottomInsetPixels`, `retryDelayMilliseconds` | `timeout`, `delay` |
| Event handlers | `on` + event | `onThemeModeSelected`, `onSubmitButtonPressed` | `click`, `cb` |
| Conversion functions | `to...` / `from...` | `toQuestionDetailResponse`, `fromJson` | `conv`, `map2` |

### 2.2 Forbidden
- **No abbreviations.** Spell out `svc`, `repo`, `mgr`, `btn`, `idx`, `tmp`, `res`, `cnt`, `q`, `ctx` (except where it is a framework convention).
  - Only industry-standard abbreviations are allowed: `id`, `url`, `api`, `json`, `http`, `sql`, `ui`, `dto`, `jwt`, `uuid`.
- No meaningless names: `data`, `info`, `item`, `value`, `temp`, `result`, `manager`, `helper`, `util`. Do not use them alone; say what of what (`questionDetailData` → `questionDetail`).
- No negative booleans: use `isVisible` instead of `isNotVisible`, and negate at the call site.
- Names that show ownership only through a prefix (`AppButton`) are for design system components only. Everywhere else, use a name that shows the role.

### 2.3 Files and types
- One main type per file. **Name the file after the main type** (`question_detail_page.dart` ↔ `QuestionDetailPage`, `QuestionService.java`, `question_service.py` ↔ `QuestionService`).
- Use role suffixes consistently.

| Role | Flutter | Spring | Python |
|---|---|---|---|
| Screen | `...Page` | — | — |
| Reusable UI | `...Widget` / design system `App...` | — | — |
| State | `...Provider` / `...Notifier` | — | — |
| Request entry point | — | `...Controller` | `..._router` |
| Business rules | `...Service` / `...UseCase` | `...Service` | `..._service` |
| Storage access | `...Repository` | `...Repository` | `..._repository` |
| External system calls | `...Client` / `...Api` | `...Client` | `..._client` |
| Request/response shapes | `...Request` / `...Response` | `...Request` / `...Response` | `...Request` / `...Response` |

### 2.4 Per-language casing
- Flutter/Dart: types `UpperCamelCase`, members `lowerCamelCase`, files `snake_case.dart`, constants also `lowerCamelCase`.
- Spring/Java: types `UpperCamelCase`, members `lowerCamelCase`, constants `UPPER_SNAKE_CASE`, packages lowercase.
- Python: types `UpperCamelCase`, functions and variables `snake_case`, constants `UPPER_SNAKE_CASE`, booleans also start with `is_...` / `has_...`.

---

## 3. Architecture: layers and dependency direction

### 3.1 Four layers (a concept shared by every stack)
```
Presentation           →  Application          →  Domain          ←  Infrastructure
screens·controllers·routers  use cases·services   rules·models       DB·HTTP·files·external APIs
```
- Dependencies point **from outside to inside only**. The domain knows nothing.
- The presentation layer does not call infrastructure (DB, HTTP client) directly. It always goes through the application layer.
- Data crossing a layer is converted to that layer's shape. API response JSON does not travel all the way down to a screen widget.

| Concept | Flutter | Spring | Python (FastAPI) |
|---|---|---|---|
| Presentation | `presentation/pages`, `presentation/widgets` | `controller` | `routers` |
| State | `presentation/providers` (Riverpod) | — | — |
| Application | `domain/usecases` or `application` | `service` | `services` |
| Domain | `domain/models` | `domain` / `entity` | `domain` / `models` |
| Infrastructure | `data/repositories`, `data/sources`, `core/network` | `repository`, `client`, `config` | `repositories`, `clients`, `config` |
| Common | `core/` (config, errors, formatting), `presentation/design/` (design system) | `common/` (responses, exceptions, validation) | `core/` (config, exceptions, logging) |

### 3.2 Cross-cutting concerns live in one place
Do not implement these per screen or per feature. Put them in one common point from the start.
- **Error handling**: `@RestControllerAdvice` in Spring, an exception handler in FastAPI, a network-layer interceptor plus one common error converter in Flutter.
- **Response format**: one shape for success and failure responses.
- **Auth tokens**: attach and refresh them in one place, the HTTP client.
- **Loading / error / empty-state UI**: one common widget reused by every screen.
- **Date, number and time formatting**: one formatter.
- **Logging**: one logger configuration.

### 3.3 Size and responsibility
- A file or class has one responsibility. Over **300 lines**, consider splitting; over 500 lines, always split.
- A function does one thing. If its description needs "and", split it in two.
- Do not put business rules (score calculation, sort criteria, validation) in a screen file. Move them to the application layer.

---

## 4. Design system (stacks with UI)

This is the structure that let the Apple-style redesign change everything at once. All UI code follows it.

1. **Tokens**: define colors, spacing, font sizes, corner radii, shadows and animation durations in one place (`design/tokens`).
   - Define light and dark values together inside the token.
2. **Theme**: combine tokens into light/dark themes. Decide dark mode only through one common getter (for example `context.isDark`).
3. **Components**: UI used 3 or more times, such as buttons, cards, list rows, sheets and logos, becomes a design system component.
4. **Screens** only combine tokens and components.

**Forbidden**
- Do not write color values (`Color(0xFF...)`, `#FFFFFF`, `Colors.white`), numeric spacing (`EdgeInsets.all(13)`) or font sizes directly in screen code. If the token you need does not exist, add the token first.
- Do not load assets (logos, icons) by path directly in screens (`Image.asset('assets/logo.png')`). Go through a component (`AppLogo`).

---

### 4.1 Enforce rules with tests
A rule that exists only in a document will break at least once. When you create a common point, block code that bypasses it with an **architecture rule test**.
- Example: forbid direct use of `showModalBottomSheet(`, `ListTile(`, `Color(0x`, `Image.asset(` in screen (feature) code. Allow only the common components (`showAppBottomSheet`, `GroupedListRow`, tokens, `AppLogo`).
- Exceptions exist only as an **explicit list** inside the test. Each exception gets a comment with the reason.
- Enforce layer dependency direction the same way: ArchUnit for Spring, an import-check test (or import-linter) for Python, a source-scan test for Flutter.
- Thanks to these tests, new screens and features follow the same structure automatically.

### 4.2 Format of an extraction proposal
When you propose extracting common code or refactoring, show it in this order and get approval.
1. **Repeated pattern survey**: what repeats, in how many places, and how the copies differ, with evidence
2. **Layer**: the folder structure for the common code
3. **New common components**: what each one handles in one place
4. **Name table**: current name, new name, what the name alone tells you
5. **Scope**: keep behavior the same and change structure only, using existing tests as the safety net
6. **Rule test**: what to forbid and what to allow as exceptions
7. **Documents**: architecture documents and decision records
8. **Not doing**: state excessive tooling and out-of-scope work

## 5. Brand assets, config and copy: a single source across platforms

If the same logo lives separately in Flutter assets, the iOS launch screen, Android resources, the web, the admin page and store images, you will always miss the rest when you fix one.

- **Keep one source folder** (for example `brand/` at the repo root). Keep the logo sources (transparent background, light and dark), icon sources and color definitions only here.
- Make each platform copy with **a script that generates it from the source**. Never edit copies by hand.
  - Example: `brand/generate_platform_assets.py` → Flutter `assets/`, iOS `LaunchImage` and `AppIcon`, Android `mipmap`, web `favicon`.
- Config values (API address, bundle ID, app name, version) also have one source. Each platform reads that value.
- Legal text (terms of service, privacy policy) and the API contract (request/response shapes, error codes) also have one source. Generate client types from the server's OpenAPI spec.

---

## 6. Constants and magic values
- Give meaningful numbers and strings a named constant (`maximumDailyQuestionCount = 3`).
- Put a constant where its scope fits.
  - Used only inside one class: put it in that class.
  - Used in several places: put it in a common constants file.
  - Used across platforms: put it in the single source from chapter 5.
- Manage string identifiers such as storage keys, event names and route paths in one constants place (`AppRoutes`, `StorageKeys`).

---

## 7. Comments

A comment is for the next reader, who has the code but not your session, your issue tracker or your memory.
It holds what the code cannot say by itself. Everything else belongs in names, commits or PR descriptions.

### 7.1 What a comment holds
- What this code does now, when the name and signature are not enough.
- A reason the code cannot show (a constraint, a trade-off, an external quirk), in one line.
- The meaning of values, codes, flags and units, next to them: `// mode: 1 practice, 2 exam, 3 all`, `// max upload size (10 MB)`.
- Places that must change together: `// build.gradle.kts reads this path relative to android/app`.
- For a long function, a short header per block, so the headers alone read as the algorithm.

### 7.2 Match the style the repo already uses
- Use the repo's comment language, doc comment form (JSDoc, docstring, Javadoc, `///`) and typical length. `scan` reports them in `comment_style`.
- Follow the surrounding file first, then the repo. Do not introduce a second style.
- The user's own comment rules (pro-code-consult `comment-rules`) come before both: user's rules > surrounding file > repo > 7.7.
  They shape new comments only; comments on code you did not touch stay as they are (7.6).
- Only when the repo has no clear style (no `comment_style.by_language` entry), use 7.7.

### 7.3 Values and linked locations
- Put the unit in the name when possible: `TOKEN_VALID_SECONDS`, `MAX_UPLOAD_BYTES`.
- For config keys, say where the value lives and what its values mean.
- For paths and formats, give the real shape: `// backup: {home}/backup/{name}_{yyyyMMddHHmmss}`.

### 7.4 Do not write
- **Issue or PR numbers** (`#123`, `(#123)`, `issue 42`). History lives in commits, PRs and `git blame`.
  A link to an external bug or upstream issue is fine when the code works around it.
- **History**: old behavior, what changed, what was fixed or refactored (`// previously X, now Y`, `// no longer`).
- **Conversation leftovers**: `// as discussed`, `// per your request`, `// we decided`. The reader was not in the session.
- **Filler**: `// This function handles ...`, `// Note that ...`, `// It is important ...`, "ensures", "robust", "seamless".
- Comments that restate the name (`// saves the user` above `saveUser()`), comments longer than the code they describe,
  a comment on every line, decorative banners, authors, commented-out code.

### 7.5 Reasons (WHY)
- Write a reason only when the code cannot show it, in one line, in the present tense.
- State the constraint, not the story of how it was found: `// Windows cmd.exe needs one quoted command string`.

### 7.6 When you change code
- Do not rewrite comments on code you did not touch.
- Check the comment above the code you changed and the enclosing function's doc comment. A comment that describes old
  behavior is worse than none. Remove issue numbers and history from those comments while you are there.

### 7.7 Example style (only when the repo has none)
One way to keep comments short. It is an example, not a rule; the repo's own style (7.2) wins.
```java
/**
 * Grade one answer: validate > run in sandbox > compare results > save score
 */
// Validate request (required fields, allowed characters, size, duplicates)
// Refresh cache once if anything was saved
```
- Doc comments as one line; steps written with `>`; conversions as `input > output`.
- Lists of handled cases in parentheses; counts when there are several: `3 conditions: A, B, C`.

### 7.8 Log messages
- Write logs in English with a fixed feature prefix: `[question grade] rejected 400 : answer is empty`
- For rejections and failures, include the status code and cause; sanitize external input before putting it in.
- For key changes, log before and after values: `replaced : serial A -> B`

---

## 8. How to spot refactoring targets

When you open a file and see any of the following, it is a refactoring target. Higher rows take priority.

| Signal | Change it like this |
|---|---|
| One method mixes several steps | Split each step into a named private method. The public method shows the flow through step calls alone (`validate > process > result`, see 7.7) |
| Validation is scattered through the main logic | Gather it into a validation method at the start. Return immediately on failure (guard clause). Per-item validation returns a failure reason string to log |
| A check returns a boolean, so callers work out again why it was rejected | Make the check method return **a result that carries the rejection reason** (status code, reason enum, reason string). One success, failures distinguished by reason |
| Usage condition or permission checks are copied into several entry points | Gather them into one condition-check method that every entry point (issue, validate, etc.) goes through |
| A condition is so long you have to read it to get its meaning | Extract it into a method with a question-style name: `isValidFileName()`, `isPublicKeyPairMatched()`, `hasReplacedCertificate()` |
| Code-value conversion or mapping exists in several places | Gather it into one conversion method: `toDifficultyLabel(code)` |
| Work that must happen even on failure (audit log, temp file deletion) is only on the success path | Move it to `finally` and note `(success and failure)` in the comment |
| It can fail with only part of the change applied | Write the order explicitly: back up before the change > change > verify > restore on failure |
| External input goes straight into logs, file paths or commands | Route it through sanitize, path-traversal blocking and escaping methods |
| There are meaningful number or string literals | Make them named constants with a purpose and unit comment |
| The same code exists in 3 places | Extract it to a common point (the third principle in chapter 1) |
| Over 300 lines | Split classes by responsibility (3.3) |

Keep behavior the same and change only structure. Use existing tests as the safety net; if there are none, first write a test that pins the current behavior before refactoring.

## 9. Procedure for making changes (Claude Code working rules)

1. **Survey everything first.** Find every copy and every use of what you are fixing.
   - Before creating a new function, widget or class, search for similar names. If one exists, reuse it or fix it.
   - Read the model file of the same layer first (named in `docs/architecture/stacks/<stack>.md`) and follow its shape.
   - Search by the same name, the same value and the same file hash.
   - Do not look only at Flutter screens; include iOS and Android native code, the web, server static resources, store images and documents.
2. **Fix it at the source.** If a common point exists, fix it there. If not, and there are 3 or more uses, create the common point first.
3. **Check names.** Confirm that names you created or touched follow chapter 2 (especially the boolean `is` prefix and no abbreviations).
4. **Run it and look.** Run every affected screen in light and dark, on iOS and Android, and capture it. Passing tests alone does not mean done.
5. **Report remaining copies.** If there are copies you could not fix this time, list their locations in the completion report.

### Pre-completion checklist
- [ ] Comments above the changed logic describe the current behavior (no stale comments)
- [ ] No existing code is similar to what I created (if there is, reuse it)
- [ ] I did not add lines to a frozen list (`docs/architecture/rules/*.allow`)
- [ ] I found every copy and platform of the same target
- [ ] Screen code has no hard-coded colors, spacing or asset paths
- [ ] No code repeated 3 or more times remains
- [ ] Boolean names start with `is/has/can/should`
- [ ] No abbreviations or meaningless names
- [ ] I did not create new files over 300 lines
- [ ] New comments follow the repo's comment style and hold no issue numbers, history, conversation leftovers or filler (7.2, 7.4)
- [ ] The processing flow is visible from the public methods alone (step-by-step private methods)
- [ ] I actually checked it in light and dark and on each platform
