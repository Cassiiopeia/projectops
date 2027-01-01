# Changelog

**Current version:** 4.222.0  
**Last updated:** 2027-01-01T06:21:09Z  

---

## [4.222.0] - 2027-01-01

**PR:** #2507  

**New features**
- An iOS release that gets no Xcode 27 runner now tries again up to 6 times before falling back to the iOS 26 SDK runner, and only the last attempt uses the fallback.
- The run summary shows which Xcode and iOS SDK built the app, with a warning when the build will draw the ITMS-90725 mail.
- From 2027-03-15 an upload built with Xcode 26 is stopped with the reason before it is built.

**Bug fixes**
- Rerunning a failed job (a release gate, for example) moved the next build to the old SDK runner, because the fallback was chosen on every even attempt. It no longer does.

---

## [4.221.3] - 2026-12-31

**PR:** #2500  

**New features**
- The install guides give Antigravity and GitHub Copilot CLI their own plugin commands, and the site no longer sends any tool to `npx skills add`, which is currently blocked by a skills.sh audit.

**Bug fixes**
- After a plugin install with Antigravity, GitHub Copilot CLI or Qwen Code, the first run answered `scripts_not_found`. Their plugin folders are now searched.
- `finish-issue` reported "Done when" lines as missing when the result checklist was split over several comments. Each line is now decided by the newest result comment that repeats it.

**Improvements**
- `pro-orchestra` deletes build output only inside a task's worktree or temp folder.
- `pro-desktop-control` and `pro-skill-bug` state more plainly when they ask you first. Their behavior is unchanged.

---

## [4.221.2] - 2026-12-30

**PR:** #2491  

**Bug fixes**
- Nginx zero-downtime deploys (Spring) could delete the container that was serving when the active port could not be read from the nginx config, which happened on every run with mawk, the default awk on Debian and Ubuntu. The deploy now stops before removing anything.
- The deploy removes the previous container only after the config points at the new port. A `server_name` line the deploy cannot rewrite now fails the deploy instead of reporting success.

---

## [4.221.1] - 2026-12-30

**PR:** #2488  

**Bug fixes**
- Traefik zero-downtime deploys (Spring, Python, React) could delete the container that was serving when Docker did not answer a state or list query. The deploy now stops before removing anything, and the running container keeps serving.
- A previous container that becomes healthy again during a deploy is taken out of routing before it is stopped.

---

## [4.221.0] - 2026-12-29

**PR:** #2482  

**New features**
- When Python is missing or older than 3.9, a session now says so once, with the install command for your computer. The agent asks before installing anything. `npx projectops` and `doctor` say it too. Turn it off with the file `~/.projectops/config/python-check.off`.

**Bug fixes**
- On Windows computers whose PowerShell execution policy is `Restricted`, the plugin hooks had not been running at all, including the guard against raw device delete commands. They run now.
- A Windows computer with only the `py` launcher can run the skills, and documented commands are quoted so paths with spaces work.
- `store-state` now reads the store settings from the release branch (and says which commit), shows "review state unknown" when it cannot read a review, and warns when a workflow input default overrides `store-deploy.json`.
- The iOS version in review no longer shows as `?`.

---

## [4.220.2] - 2026-12-29

**PR:** #2478  

**Bug fixes**
- `launch device release` no longer uninstalls apps from a physical iPhone, and neither does the next `device acquire`. The installed builds stay, with their data, and are listed; `--remove-app <bundle id>` removes only the ones you name. A build replaced since it was installed is never removed.
- A test build left on the phone now blocks another session from installing the same bundle id until you remove it by name or use a different suffix.
- `web close` names the sites whose sign-in may be asked again, because the browser drops session cookies when it closes. It explains this and does not keep the sign-in.
- A refused `web script` in a read-only session now names the commands that read without confirmation (`web text`, `web inspect`).

---

## [4.220.1] - 2026-12-29

**PR:** #2471  

**Bug fixes**
- Single-server deploys (Spring, Python, Rust, React) now wait up to 120 seconds for a new container instead of about 22, and fail at once when it has stopped or keeps restarting. Contributed by @Chuseok22.
- React deploys now fail, and the previous version comes back, when nothing answers on the port. Before, a running container was enough.
- If you edited one of these workflows, the update asks to replace it and keeps yours as `.bak`: put your values back afterwards. If you decline, your file keeps the old 22-second wait.
- A Maven-only repository is now told at install and at version bumps that Maven is not supported.
- A stuck device service on the Mac is reported as `device_service_hung` with the recovery step, not as an unknown iPhone lock state.

---

## [4.220.0] - 2026-12-29

**PR:** #2468  

**New features**
- `pro-changelog-deploy` now looks at both app stores: per store the public version, what is in review, whether a release submits to review and what is held, with advice per store. It tells you what changed since the last look (public, approved, rejected) and can keep watching a review. Nothing is changed without your answer.

---

## [4.219.1] - 2026-12-29

**PR:** #2466  

**Bug fixes**
- An iOS build that fails because no Mac build server was free is now noticed, explained on the pull request or issue, and retried automatically (2 attempts by default, up to 8 with `IOS_RUNNER_MAX_ATTEMPTS`).
- A fallback runner and Xcode version can be set with `IOS_FALLBACK_RUNNER` and `IOS_FALLBACK_XCODE` for every other attempt; a version below Apple's upload minimum is not used, and a retry stops when a newer build has started.

---

## [4.219.0] - 2026-12-28

**PR:** #2463  

**New features**
- React, Next.js and Python projects can deploy with Traefik zero-downtime workflows ([#2459](https://github.com/Cassiiopeia/projectops/issues/2459), contributed by @Chuseok22)
- The setup wizard and `npx projectops --deploy-style simple|nginx|traefik` choose the server deploy style, and only that deploy has its push trigger on

**Bug fixes**
- The Spring Traefik deploy no longer removes the old container too early: it waits for running requests (`STOP_TIMEOUT`) and checks health at `/actuator/health`
- The same deploy workflow no longer runs twice at once on one server

**Improvements**
- The Spring Traefik deploy supports monorepos (`PROJECT_PATH`) and keeping the config file on the server instead of inside the image (`MOUNT_CONFIG`)

---

## [4.218.1] - 2026-12-28

**PR:** #2458  

**Bug fixes**
- iOS test builds no longer upload a version Apple has already closed: versions in review count as closed, the version is decided again right before archiving, and a build rejected while processing fails the run with the error codes ([#2456](https://github.com/Cassiiopeia/projectops/issues/2456))
- App gestures (tap, swipe, back, type) refuse to run when the target app is not in the foreground ([#2453](https://github.com/Cassiiopeia/projectops/issues/2453))

---

## [4.218.0] - 2026-12-27

**PR:** #2451  

**바뀐 동작**
- `npx projectops@<버전>` 은 이제 같은 버전의 템플릿을 설치합니다. 예전처럼 main 의 템플릿이 필요하면 `--template latest` 를 붙이세요
- 저장소의 템플릿 판보다 낮은 템플릿을 받게 되면 아무것도 바꾸지 않고 멈춥니다. 그래도 낮추려면 `--allow-downgrade`
- 4.217.x 까지의 판은 예전 동작 그대로라, 그 판을 고정하면 여전히 최신 템플릿이 깔립니다

**새 기능**
- npm 에 더 새 판이 있으면 시작과 끝에 실행할 명령을 알려 줍니다

**이럴 때는 이렇게**
- 릴리스 직후 `npx projectops@latest` 가 "templates ... later than this installer" 로 멈추면: 직전 설치기가 받아진 것이라 파일은 바뀌지 않았습니다. 잠시 뒤 다시 실행하세요 (설치기가 npm 최신인 상태라면 "이미 최신입니다: 조금 뒤 다시 실행" 문구가 나옵니다)
- `--template latest` 로 설치한 저장소를 플래그 없이 돌렸더니 멈추면: main 이 설치기보다 앞선 상태입니다. `--template latest` 를 계속 붙이세요

---

## [4.217.1] - 2026-12-27

**PR:** #2447  

**버그 수정**
- 비밀값이 비어 있으면 서버 배포가 레포의 설정 파일을 빈 파일로 덮던 문제를 고칩니다

---

## [4.217.0] - 2026-12-27

**PR:** #2445  

**새 기능**
- Rust: crates.io 게시와 GitHub Release 실행 파일 첨부를 고를 수 있습니다
- Rust: 서버를 SSH Docker 로 배포할 수 있습니다
- 실제 crates.io 게시, GitHub Actions 실행, 서버 배포는 아직 해 보지 않았습니다

**개선**
- 설치 끝 화면이 비밀값을 필수, 둘 중 하나, 선택으로 나눠 보여줍니다
- 첫 crates.io 게시가 언제 일어나는지 알려 줍니다

---

## [4.216.2] - 2026-12-27

**PR:** #2441  

**버그 수정**
- update-pr 이 노트가 없는 릴리스 PR 에서 오류로 멈추던 문제를 고칩니다
- 워크플로가 없는 게시 대상은 설치 질문에서 빼고, 값이 빠지면 한 줄로 알립니다
- 게시할 곳이 없는 프로젝트에는 게시 질문을 하지 않습니다

**문서**
- 프로젝트 타입을 나누는 기준을 정리했습니다
- Maven 프로젝트는 감지만 되고 아직 지원하지 않는다고 적었습니다

---

## [4.216.1] - 2026-12-27

**PR:** #2433  

**Bug fixes**
- Failing tests and deploys now show as failed, not passed
- A release no longer redeploys services it didn't change
- A version can no longer be lowered by mistake
- In a repo with several projects, each starts at the right version

---

## [4.216.0] - 2026-12-27

**PR:** #2429  

**새 기능**
- Rust 프로젝트(Cargo.toml)를 감지해 버전 동기화와 CI 워크플로를 설치합니다

**버그 수정**
- update-pr 에 노트 없는 글을 넣어도 릴리스 PR 본문을 덮어쓰지 않고 거절합니다
- 제목 없이 항목만 쓴 노트도 릴리스 노트로 받습니다
- pro-github 의 update-pr 에도 같은 보호를 적용합니다
- 노트 구역 밖 글을 고친 전체 본문은 조용히 버리지 않고 안내합니다
- 직접 꺼 둔 배포 워크플로는 부르지 않고 이유를 남깁니다
- GitHub 이 오래 안 써서 끈 워크플로와, 배포가 하나도 안 나간 경우는 PR 에 알립니다

---

## [4.215.0] - 2026-12-27

**PR:** #2421  

**✨ 새 기능**
- 비공개 저장소는 iOS 심사 대기열 확인을 3시간 간격 예약으로 돌려 Actions 사용 시간을 줄입니다

**🐛 버그 수정**
- 릴리스 PR 본문에 서로 다른 노트 구역이 두 개면 조용히 하나만 쓰지 않습니다. 사람이 쓴 두 글은 PR 댓글로 남기고 새 노트를 만듭니다
- 노트를 고치는 명령에 두 구역을 넣으면 본문을 덮어쓰지 않고 거절합니다

---

## [4.214.0] - 2026-12-27

**PR:** #2418  

**✨ 새 기능**
- pro-orchestra 를 처음 쓰면 여러 질문 대신 추천 설정 카드 한 장을 보여 주고, 한 번 "네" 하면 저장합니다
- JSON 으로 쓴 models.yml 의 모델도 찾습니다

**🐛 버그 수정**
- 다른 실행의 리드 자리를 내놓은 세션도 자기가 이끄는 실행의 작업자를 시작할 수 있습니다

---

## [4.213.0] - 2026-12-27

**PR:** #2414  

**New features**
- Paseo can start local model workers
- First use offers a setup you accept once

**Bug fixes**
- A project can no longer exceed the model limit
- Trial folders no longer receive real tokens

**Improvements**
- A full local model says who is using it
- Agents no longer open the settings file with tokens

**Documentation**
- omp setup now includes brainstorming skills
- iOS review queue timing is described correctly

---

## [4.212.1] - 2026-12-26

**PR:** #2410  

**🐛 버그 수정**
- iOS 심사 대기열은 앞 버전 통과가 확인될 때만 제출합니다. 거절·철회 뒤에는 대기 빌드를 남기고 확인 이슈를 엽니다
- 배포 모드를 제출이 아닌 값으로 바꾸면 대기열도 멈춥니다
- 공개 실행 로그에서 심사 거절 사실과 제출 ID 를 뺐습니다

---

## [4.212.0] - 2026-12-26

**PR:** #2401  

**✨ 새 기능**
- 스토어 심사 정책을 iOS·Android 따로 정할 수 있습니다 (store.ios.review_policy, store.android.review_policy)
- 설정이 없는 앱도 Android 첫 프로덕션 심사가 진행 중이면 업로드를 건너뜁니다

---

## [4.211.4] - 2026-12-26

**PR:** #2398  

**🐛 버그 수정**
- 갱신해도 한국어로 쓰던 라벨 설명이 영어로 바뀌지 않습니다
- 갱신이 라벨 동기화 브랜치를 릴리스 브랜치로 옮기지 않습니다
- 감시 hook 이 뒤 명령의 실패를 앞의 성공한 명령에 붙이지 않습니다

---

## [4.211.3] - 2026-12-26

**PR:** #2393  

**🐛 버그 수정**
- GitHub 가 잠깐 응답하지 않아도 릴리스가 멈추지 않습니다 (릴리스 노트 게시를 다시 시도하고, 안 되면 경고 후 계속)
- CHANGELOG 항목이 없는 버전은 GitHub 자동 노트나 제목만 있는 본문을 스토어 글로 쓰지 않습니다

---

## [4.211.2] - 2026-12-26

**PR:** #2391  

**Bug Fixes**
- Updating an installed repository keeps the release branch it recorded, even when the GitHub default branch is the development branch
- An update that would start a workflow on another branch now writes nothing and lists the changes (`--allow-branch-change` applies them)

---

## [4.211.1] - 2026-12-26

**PR:** #2389  

**Bug Fixes**
- Updating an older install no longer adds new workflows by itself (`--add-workflows` adds them), keeps files it cannot judge and keeps patch-only version bumps where they were in use
- A translations block with a missing closing marker no longer puts translated lines into the CHANGELOG

---

## [4.211.0] - 2026-12-26

**PR:** #2384  

**New Features**
- Release notes now live in their own projectops block of the release PR; the workflow no longer empties the PR body, so CodeRabbit, GitHub generated notes and hand-written text can sit next to it
- Release notes are also read from CodeRabbit, release-please, changesets, GitHub generated notes and a "Release notes" section a person wrote

**Improvements**
- Links and names you write stay in the CHANGELOG and the GitHub release; they are removed only for app users (stores, TestFlight, Firebase) and from other tools' generated notes
- A `.coderabbit.yaml` file alone no longer selects CodeRabbit as the notes provider

---

## [4.210.1] - 2026-12-26

**PR:** #2381  

**Bug Fixes**
- Testers and store users no longer see the internal heading of the release notes block, and notes written as a flat list stay a plain list.

---

## [4.210.0] - 2026-12-26

**PR:** #2378  

**Improvements**
- The issue claim bot no longer warns or closes quiet pull requests unless the repository turns it on with `issue_assignment_close_idle_prs: true` in version.yml.

---

## [4.209.6] - 2026-12-26

**PR:** #2375  

**Bug Fixes**
- The release changelog keeps every line of the release notes: group headings and long items are no longer dropped, and a warning appears on the release run if a line would be lost.

---

## [4.209.5] - 2026-12-26

**PR:** #2372  

**Bug Fixes**
- The release changelog keeps angle-bracket text inside code spans, such as `config set <name>`, instead of deleting it.

---

## [4.209.4] - 2026-12-26

**PR:** #2369  

**Improvements**
- pro-code-consult: a short example of a settings and actions registry, so that adding one setting or command takes one row.

---

## [4.209.3] - 2026-12-26

**PR:** #2366  

**Bug fixes**
- pro-orchestra: a worker that set itself a wake-up timer is no longer reported as stalled while it waits (up to 60 minutes).

---

## [4.209.2] - 2026-12-25

**PR:** #2363  

**Bug fixes**
- pro-orchestra: a workspaces file that cannot be read is now named in the answer, instead of being reported as an ambiguous workspace.

---

## [4.209.1] - 2026-12-25

**PR:** #2360  

**Bug fixes**
- On Windows, masking now covers the user name in every spelling of the home path.
- On Windows, an AI tool that does not answer is no longer left running after the installer.
- A version-only run no longer hides workflow changes from a later workflows or full run.
- Browser find and inspect list elements that cannot be pressed last and mark them hidden.

---

## [4.209.0] - 2026-12-25

**PR:** #2355  

**Bug fixes**
- A direct push that gets a version bump now ends in one store build.
- On Windows, `--help` piped into a closing command no longer ends with an error.

**Improvements**
- Workflow templates use the current majors of the official GitHub actions. Self-hosted runners need 2.327.1 or later.

---

## [4.208.10] - 2026-12-25

**PR:** #2348  

**Bug fixes**
- A workflows-only install now records the installed version, so changes already listed are not listed again. A later full install still lists the changes outside workflows.

---

## [4.208.9] - 2026-12-25

**PR:** #2346  

**Bug fixes**
- The installer no longer waits forever for an AI tool that does not answer; the tool is named and left out.
- The confirm menu says that ESC stays on it.

**Improvements**
- Skills read and write settings without opening the settings file, and tokens are never written into commands.
- The first automatic bug report asks before anything is sent, and report evidence uploads only after approval.
- The tunnel tool is installed only when it matches its published checksum.

---

## [4.208.8] - 2026-12-25

**PR:** #2339  

**Bug fixes**
- ESC on the start card of the installer now cancels the installation, as its hint says.

---

## [4.208.7] - 2026-12-25

**PR:** #2337  

**Bug fixes**
- A new version now reaches npm even when a newer push cancels its checks: only a checked commit is published, the run turns red when nothing was published, and an older run never moves the latest version back
- The pull request that first installs the template no longer fails at the comment step

---

## [4.208.6] - 2026-12-25

**PR:** #2331  

**Bug fixes**
- Eight installer defects on Windows are fixed. Workflows that differed only in line endings were not updated before; they are updated now.
- With a separate deploy branch, the version commit brought back to the default branch no longer blocks the next release PR from running.

---

## [4.208.5] - 2026-12-25

**PR:** #2328  

**Bug fixes**
- The Nexus publish workflow posts its CI failure comment again.
- Shipped workflows pass branch names, user names and build log text to scripts through environment variables.
- The extras plugin carries the current code-consult record helper.

---

## [4.208.4] - 2026-12-25

**PR:** #2314  

**Improvements**
- Preview teardown uses the same comment rule as deploy. Update the installed workflow templates in your repositories.

**Bug Fixes**
- The watcher announces a closed session again only after progress, and says an idle worker has not reported (#2303).
- `next` refuses a mistyped task id instead of handing work to a session named after it (#2301).
- Reference snippets also find plugins installed under `CLAUDE_CONFIG_DIR` (#2292).

**Documentation**
- Describe the default release layout and the current branch flags.

---

## [4.208.3] - 2026-12-25

**PR:** #2300  

**Bug Fixes**
- A retried `next` no longer accepts a report nobody read; it answers `next_already_handed` (#2293).
- The merge gate asks for the code-consult record on `requirements.txt`, `CMakeLists.txt` and code under `docs/` (#2294), and no longer reads "not run" sentences as a record (#2295).
- Windows: a dead wait job is marked lost (#2276), state file reads are retried (#2278), `--help` into a closed pipe exits cleanly (#2287).
- `upload-image` uploads files whose names collide as name-2, name-3 (#2277).

---

## [4.208.2] - 2026-12-25

**PR:** #2285  

**Bug fixes**
- The code-consult merge check now explains why it refuses a pull request, and lets document-only changes through, instead of failing with an internal error
- A full model seat is now reported as refused, so scripts that wait for it behave correctly
- On Windows, a command whose output reader closed early no longer prints a traceback

---

## [4.208.1] - 2026-12-25

**PR:** #2281  

**Bug fixes**
- A repository option written on one line with a comment after it is read again, so the merge check does not stay silently off
- `review-diff` lists the files of a pull request that is already merged

---

## [4.208.0] - 2026-12-25

**PR:** #2275  

**New features**
- Orchestra leads get a one-page playbook: what to order, how to judge a report, what to decide alone and what to tell the user
- `next` accepts a worker's finished task and hands over the next order in one call
- `review-diff` shows what a pull request touches before you read it, including lines a "move only" change does not explain
- `status` shows which repository and files each worker holds, and where they overlap
- A repository can require a code-consult record before `merge-pr` merges a code pull request (off unless turned on)

**Bug fixes**
- A store release run that waited in the queue now builds its own commit, and an outdated run is skipped

---

## [4.207.0] - 2026-12-25

**PR:** #2266  

**New features**
- Orchestra lead notes can name a task or issue and be marked done; `status` shows the oldest open user requests, and `close` lists them before ending a run

---

## [4.206.0] - 2026-12-25

**PR:** #2263  

**New features**
- When a Codex session takes over an orchestra run, `lead take` warns about workers it cannot reach and about plugin hooks that are not on; vendors whose account cannot be checked are not picked as a lead successor

**Bug fixes**
- A stop order from pro-orchestra is no longer blocked by the send-loop guard (once per target session)
- CLIs no longer print a traceback when the program reading their output exits early

---

## [4.205.3] - 2026-12-25

**PR:** #2259  

**Improvements**
- Code cleanup across the setup wizard, usage guard, orchestra and launch tools: corrected stale comments, shared repeated code and clearer names. No behavior change intended.

---

## [4.205.2] - 2026-12-25

**PR:** #2253  

**Documentation**
- Orchestra: scheduled Codex runs need the plugin hooks trusted once before they start.

---

## [4.205.1] - 2026-12-25

**PR:** #2251  

**Bug fixes**
- Orchestra: a timed out lock wait no longer wakes the lead unless the waiter stopped; status shows the kept place.

---

## [4.205.0] - 2026-12-25

**PR:** #2248  

**New features**
- Orchestra: a task sent to another computer for a capped model is counted on the computer that serves it; nothing starts there without a free seat.

---

## [4.204.1] - 2026-12-25

**PR:** #2246  

**Bug Fixes**
- A GitHub rate limit is waited out once, shared with other sessions on the computer and answered as `github_rate_limited` with when to retry (#2238).
- `code-consult diff` and `ledger` work without their optional arguments, and a failure in a chained command is named correctly (#2239).
- A task sent to another computer is no longer refused as `wrong_account` (#2242).

**Documentation**
- The README lists outside proof of use (#1390).

---

## [4.204.0] - 2026-12-25

**PR:** #2240  

**Improvements**
- The `watch` answer lists who rests until when (`rest_until`), so a lead can see that `watch --rest --until` took effect (#2229).

---

## [4.203.0] - 2026-12-25

**PR:** #2236  

**New Features**
- `watch --rest AGENT --until HH:MM` keeps both watchers quiet about a resting worker until that time (#2229).
- The lead is told once when a command under a lock uses no processor time while others wait (#2230).

**Bug Fixes**
- A worker whose own wait job is running is no longer reported as closed (#2228).
- `lead check` no longer passes the lead to an account with less room; below its handoff point the lead keeps leading and dispatch stays open (#2231).

---

## [4.202.4] - 2026-12-25

**PR:** #2227  

**Bug Fixes**
- `launch ssh` no longer reports `auth_failed` or `connect_failed` when a remote command merely prints "Permission denied" or a timeout; only an exit code of ssh or sshpass counts (#2225).
- `launch local sudo` reports `command_exit_nonzero` when sudo ran the command and it failed; `sudo_failed` is now only sudo's own refusal.

---

## [4.202.3] - 2026-12-25

**PR:** #2224  

**Bug fixes**
- Orchestra: dispatch warns when the assigned model is not passed to the worker, and status shows a worker running on a different Claude model than assigned.

---

## [4.202.2] - 2026-12-25

**PR:** #2221  

**Bug fixes**
- Orca workers now start on the assigned Claude model instead of the account default

---

## [4.202.1] - 2026-12-25

**PR:** #2218  

**Bug fixes**
- Web login types a password only into a field that is shown, waits for it on two-step forms, and refuses after a move to another site
- Workers waiting on their own background work are no longer reported as stalled
- An unreadable agent list is treated as unknown instead of stalled

---

## [4.202.0] - 2026-12-25

**PR:** #2214  

**New features**
- The deploy log and the installer summary say once when Play review holding is unanswered

**Bug fixes**
- Update keeps the scripts, wizards and config you edited, and lists the fixes each kept file misses
- Orchestra setup shows the model session limit and who holds the seats

---

## [4.201.13] - 2026-12-25

**PR:** #2207  

**Bug fixes**
- Orca workers now start on the account named at dispatch, or are refused with what to do
- A Korean What's New override stays in Korean, and held versions are left out of the store notes

---

## [4.201.12] - 2026-12-25

**PR:** #2202  

**Bug fixes**
- A stopped lead is no longer handed to an account that is about to reach its limit

---

## [4.201.11] - 2026-12-24

**PR:** #2198  

**Bug fixes**
- On Windows, a newer release now replaces older run watchers and the status shows their version

---

## [4.201.10] - 2026-12-24

**PR:** #2196  

**Bug fixes**
- Starting Orca workers with a full model name now passes that model on

---

## [4.201.9] - 2026-12-24

**PR:** #2194  

**Bug fixes**
- On Windows, cancelling or stopping a wait now also ends the processes the command started

**Documentation**
- Codex hooks may need to be approved again after an update

---

## [4.201.8] - 2026-12-24

**PR:** #2188  

**Bug fixes**
- App screenshots work on a physical iOS 18 iPhone
- The watcher now notices a lead that is being refused because of a usage limit

**Documentation**
- How to press the screen of a physical iPhone on iOS 18

---

## [4.201.7] - 2026-12-24

**PR:** #2183  

**Bug fixes**
- A model seat held by a worker saved under its short agent id is no longer dropped, so the limit on a self-hosted model keeps counting it.

---

## [4.201.6] - 2026-12-24

**PR:** #2181  

**New features**
- Background watchers of a multi-agent run now move to a newer installed release by themselves, and status shows their versions

**Bug fixes**
- A worker no longer waits behind itself in a lock queue when its id is written short and full
- A mistyped lock name that resembles one in use now answers with a warning

---

## [4.201.5] - 2026-12-24

**PR:** #2176  

**Bug fixes**
- A worker in the middle of a turn is no longer reported as stalled just because it missed a heartbeat

---

## [4.201.4] - 2026-12-24

**PR:** #2174  

**Bug fixes**
- A task handed to a session by its short id no longer shows that worker as stalled while it works

---

## [4.201.3] - 2026-12-24

**PR:** #2171  

**Bug fixes**
- A lead stopped at its usage limit is now noticed even when its scheduled heartbeats are still listed

---

## [4.201.2] - 2026-12-24

**PR:** #2169  

**Bug fixes**
- The lead of a multi-agent run is no longer woken by an empty "workers" message
- A worker that is still writing or waiting on its own background command is no longer reported as stalled
- A task that belongs to another repository is now worked there, with that repository's forbidden commands
- Results written in the issue body are now counted when looking for missing evidence

---

## [4.201.1] - 2026-12-24

**PR:** #2167  

**Bug fixes**
- A CI job that no runner ever picked up is now reported as never started, with the reason, instead of an expired log

---

## [4.201.0] - 2026-12-24

**PR:** #2160  

**New features**
- A multi-agent run now says when an account will hit its usage cap before the reset, and how many tasks wait for each device or build lock
- Verifying a task warns about unreviewed changes to user data and offers to remove the worktree of a closed issue
- A usage cap can be kept right up to the reset, or set only until the next reset

**Bug fixes**
- A lock handed to a worker of another run can be used at once
- An older installed copy no longer takes over the background watcher and repeats fixed alerts

---

## [4.200.1] - 2026-12-24

**PR:** #2151  

**Bug fixes**
- Closing a release PR now stops the release
- A wrong ID is no longer filed as a missing feature

---

## [4.200.0] - 2026-12-24

**PR:** #2147  

**New features**
- Limit how many workers use one self-hosted model at once, for the whole computer (`max_sessions`) and per lead (`max_sessions_per_lead`). Settings without these keys, subscription profiles and the build lock behave as before.

---

## [4.199.12] - 2026-12-24

**PR:** #2144  

**Bug fixes**
- Issue and PR lists now say when they are cut off

---

## [4.199.11] - 2026-12-24

**PR:** #2141  

**Bug fixes**
- A replaced lead is no longer woken after a limit reset

---

## [4.199.10] - 2026-12-24

**PR:** #2140  

**Bug fixes**
- Android launch now reports crashes and covering dialogs
- Screen checks no longer read old data after a freeze

---

## [4.199.9] - 2026-12-24

**PR:** #2135  

**Bug fixes**
- Ticked "Done when" comments now count as results
- Missing lines say first what each one lacks
- No more wake-ups for workers waiting for a limit reset

---

## [4.199.8] - 2026-12-24

**PR:** #2131  

**Bug fixes**
- The lead relay is asked only while the stopped session still holds the seat, not after the seat has already moved

---

## [4.199.7] - 2026-12-24

**PR:** #2129  

**Bug fixes**
- `web close` no longer closes a browser started by another or an unknown session without `--force`
- `evidence-gaps` counts short output blocks under a result heading and tables with a 확인 column as result evidence

---

## [4.199.6] - 2026-12-24

**PR:** #2127  

**Bug fixes**
- When the lead stops at a usage limit, an earlier lead on a free account is asked to take the seat
- Automatic next-task assignment leaves just-added tasks and resting workers alone

---

## [4.199.5] - 2026-12-24

**PR:** #2121  

**Bug fixes**
- Windows now shows watcher notifications

---

## [4.199.4] - 2026-12-24

**PR:** #2117  

**Bug fixes**
- Cancelling a waiting job now stops it fully
- Windows: a slow browser gets more time to respond

---

## [4.199.3] - 2026-12-24

**PR:** #2116  

**Bug fixes**
- New sessions now hear about every stalled run
- Worker commands now work in PowerShell
- The setup wizard now says to approve core hooks
- The hook approval notice shows after a core-only install

**Other**
- Automated checks now catch undefined names

---

## [4.199.2] - 2026-12-24

**PR:** #2106  

**Bug fixes**
- The orchestra watcher no longer crashes on its first message; a message counts as said only after it is in the inbox
- Windows: `launch clean` offers the browser cache, `gc` removes read-only files, and the Codex fallback install works with a space in the profile path
- `web close` also stops the relay helper and its Playwright driver

**Documentation**
- Core hooks need `/hooks` approval in Codex too

---

## [4.199.1] - 2026-12-24

**PR:** #2089  

**Bug fixes**
- The TestFlight wizard updates signing keys in place on CRLF project files instead of adding duplicates, and new lines keep the file's own line ending

---

## [4.199.0] - 2026-12-24

**PR:** #2087  

**New features**
- A task added with `--repo` carries that repository's own rules in its brief, and one project can be handed over in a portfolio run
- The orchestra run records the anomalies its watcher reports; a repeat asks for an issue, and `anomaly note` keeps the re-check

---

## [4.198.0] - 2026-12-24

**PR:** #2085  

**New features**
- orchestra `add --machine` takes `--repo`; a folder that is no repository is named, also in `unknown_commit`
- The orchestra runtime check compares its capability list with the installed Paseo

**Bug fixes**
- The React Native Expo Android workflow follows the store review hold and stops at internal testing
- Windows paths and processes: the found gbrain program is run, a half-removed worktree is finished, and suggested commands quote paths in one way

**Documentation**
- Scheduled Orca runs on Codex: trust the hooks first; the repo key is named in the task keys comment

---

## [4.197.1] - 2026-12-24

**PR:** #2080  

**Bug fixes**
- Automatic next-task assignment is switched per run, leaves held tasks and tasks whose lock is in use, and can stop below its own usage percent
- `send` no longer refuses a list of PR numbers as a phone number, and a refusal shows the masked fragment
- When every result line is deferred, verification lists the deferred lines and their reasons instead of saying there is no evidence
- `orchestra send` accepts `--agent-id`, and `add --help` lists the built-in task kinds

---

## [4.197.0] - 2026-12-24

**PR:** #2070  

**New features**
- The React Native Expo Android workflow reads store-deploy.json: the closed testing switch comes from the file, and production settings it cannot apply are named in a warning
- `store-review: hold-ios` holds the App Store while Play releases, and status and the release PR mark name installed workflows that never read the policy

**Bug fixes**
- Android launch reports a crash and names a dark screen, and app wake, send and pull work
- `web close` keeps a browser another session is using, and a missing tab error says why

**Documentation**
- Desktop control guides cover the macOS Automation error -1743, routing to other skills and checking the Trash

---

## [4.196.1] - 2026-12-24

**PR:** #2066  

**Bug fixes**
- A lead that stops at the owner's usage cap is detected, woken only when usage-guard allows it, and idle workers can take the next task; the watcher also runs on Windows
- `evidence-gaps` counts logs after an Evidence line or under sub-headings, and Before/After tables, as result evidence
- Read-only sessions can follow links, the headless clipboard is read, and iframe selectors and two-step logins work

---

## [4.196.0] - 2026-12-24

**PR:** #2061  

**New features**
- `.github/pre-release-check.sh`: a project's own check runs on the release head before the version and tag are finalized
- The iOS jobs of a first attempt are rerun once when none of them got a runner
- `changelog-deploy release-check` lists what a merged release left out and fails when a required issue or commit is missing (shipped in 4.195.0)

**Bug fixes**
- iOS release archive works with Swift packages: the team goes to every target and the profile to app targets only, the encryption key is written to the root dictionary, and an IPA missing a plugin usage description is stopped (shipped in 4.195.0)
- Nested dictionaries that still hold a stray encryption key are named in the report

---

## [4.195.0] - 2026-12-24

**PR:** #2053  

**Bug fixes**
- A release without notes falls back to the release PR notes, then commit titles since the last tag, with a warning; a test build of the default branch lists the commits not yet released
- The Docker + SSH deploy choice is offered only for project types that ship a server deploy workflow
- Store guard success lines of a public repository run show the status only, without names or hosts

---

## [4.194.0] - 2026-12-24

**PR:** #2047  

**New features**
- `android.wait_for_review` in store-deploy.json: the Play workflows upload nothing while no production release is published, one is in review or the state cannot be read; off by default
- A read-only Play review state workflow, and `changelog-deploy store-review waiting` to see which repos have the setting on

**Bug fixes**
- `actions wait` honors `--timeout` and exits 3 while the run is still going; `issue-proof` reads a paragraph "Done when" and reports open task items
- `launch ssh` takes `--root`, and a merged option and value are named in the error
- The watch hook no longer reads commands inside a heredoc body as executed

**Documentation**
- README lists release PR times measured in two more repositories

---

## [4.193.0] - 2026-12-24

**PR:** #2038  

**New features**
- `orchestra lock leave` takes a waiting agent out of a lock line, by itself or by the lead of its run; the holder keeps the lock

**Bug fixes**
- `dispatch --session` under a model cap now asks the app for the model of a session the run has not recorded, instead of refusing every one

---

## [4.192.5] - 2026-12-24

**PR:** #2035  

**Bug fixes**
- A TestFlight-only run using the old mode name testflight_only is no longer stopped for having no release notes

---

## [4.192.4] - 2026-12-24

**PR:** #2032  

**Bug fixes**
- A store run that sends an app to review no longer ships a default sentence as "What's New": the notes come from the changelog of the version or from the release pull request, and the run stops before the build when neither has any
- Applies to the Flutter Android and iOS and the Expo iOS store workflows; internal and TestFlight-only runs work as before

---

## [4.192.3] - 2026-12-24

**PR:** #2029  

**Bug fixes**
- The store review rules and shared setting rules shipped with the skills now match the current originals

---

## [4.192.2] - 2026-12-24

**PR:** #2027  

**Bug fixes**
- The store guard address check no longer stops with an error in 4.192.1.

---

## [4.192.1] - 2026-12-24

**PR:** #2025  

**Improvements**
- Clearer naming inside the store guard.

---

## [4.192.0] - 2026-12-24

**PR:** #2023  

**New features**
- The store guard can require that a page or health address named by a code constant answers 200 (`required_pages`).

---

## [4.191.0] - 2026-12-24

**PR:** #2016  

**New features**
- The store guard can call server addresses written in code (`address_sources`) and check that the built app holds them.

**Improvements**
- A run that checked no address now warns, unless the repository says it has no server.
- Repositories without a development branch check issue commits against their default branch.

---

## [4.190.0] - 2026-12-24

**PR:** #2012  

**New features**
- The iOS TestFlight workflows take `runner` and `xcode_version` for one run, so a release goes out on `macos-26` when `xcode-27` gives no runner.
- A job that got no runner now says what to run.

---

## [4.189.0] - 2026-12-24

**PR:** #2006  

**Improvements**
- `ios_screenshots.py --display-type` compares only the named screenshot sets, for apps that keep other sizes outside the repository.

---

## [4.188.1] - 2026-12-24

**PR:** #2004  

**Bug fixes**
- A rejected App Store submission is canceled only for a newer build of the same app, and the log names the canceled version.

---

## [4.188.0] - 2026-12-24

**PR:** #2002  

**New features**
- `ios_screenshots.py` tells an app's Fastfile whether App Store screenshots changed, so unchanged pictures need no upload.

**Bug fixes**
- An open rejected App Store submission is canceled before the next one; when it cannot be, the build stays on TestFlight with what to do instead of failing the upload.

---

## [4.187.0] - 2026-12-24

**PR:** #1997  

**New features**
- A release smoke test can require a success signal from a fresh install (`launch_check`); the Android upload stops when it never appears.
- `finish-issue` keeps an app issue open while its newest release note says the released build was not checked on a device.
- `github moved-check` lists where an old address may remain after a server or domain move: checkout lines, local env keys, variables, secrets older than the move and outside consoles.

**Improvements**
- In a multi-agent run, workers run long waits as jobs and end their turn, so an urgent message from the lead reaches them.

---

## [4.186.0] - 2026-12-24

**PR:** #1992  

**New features**
- Store builds stop when an app address does not open
- Keep non-secret app settings in the repository
- The built app is checked before store submission
- Issue commits missing from a release are reported

---

## [4.185.1] - 2026-12-24

**PR:** #1981  

**Bug fixes**
- Status time report counts overlapping waits once
- Old questions no longer inflate the wait for the lead

---

## [4.185.0] - 2026-12-24

**PR:** #1979  

**New features**
- Set task priority for locks and dispatch; a lead can take a lock over
- Status and lead take start with what stands still
- Status shows where each open task spends its time
- Heavy builds and tests share a settable number of slots
- Lock holders can yield between runs; long and idle holds are reported
- Owner questions that block a device are listed first

**Bug fixes**
- Reports of verified or closed tasks no longer stay in the inbox
- Dispatch refuses a session that is archived or ended
- Setup guide is written under .github/ and keeps your existing copy

---

## [4.184.0] - 2026-12-24

**PR:** #1968  

**New features**
- UI mockups now get an address that opens from outside this computer; the access key is required and it closes once you decide or stop
- The tunnel tool is downloaded only after you say yes, and a no is remembered
- Mockup pages gain one top bar for options, languages and on/off conditions, with the recommended option named

**Bug fixes**
- Orchestra no longer lets work stand still unnoticed when a worker or lock holder session has closed
- Store "What's New" text no longer names the other platform, and Spanish listings get Spanish text
- A refused tunnel request no longer leaves a tunnel process running

**Documentation**
- The README shows the install command for each tool and the right skill count in every language

---

## [4.183.0] - 2026-12-23

**PR:** #1943  

**New features**
- Store "What's new" text now comes from the release notes
- Each store language uses its own translation
- English and Japanese listings no longer receive Korean text

---

## [4.182.5] - 2026-12-23

**PR:** #1938  

**Bug fixes**
- An account is no longer refused right after its usage limit resets
- Opening a web page works from an elevated Windows shell
- Code audit reports fewer false warnings

**Documentation**
- Windows remote work and takeover results are recorded
- Paseo paths on Windows and Linux are marked as checked

---

## [4.182.4] - 2026-12-23

**PR:** #1919  

**Bug fixes**
- The deploy skill now says when merging the release PR already deploys.

---

## [4.182.3] - 2026-12-23

**PR:** #1913  

**Bug fixes**
- A failing command under `orchestra lock run` and an already open release PR no longer raise a false skill-bug alarm.
- `ssh --sudo`: redirected and piped input now reaches the `SUDO` command.
- `upload-image`: finished URLs are returned when one upload breaks, and the failed files are listed.
- Android `app run`: a tap right after a `wait` on the same element uses what the wait saw, so short-lived elements can be pressed.
- macOS `desktop shot` captures the window itself instead of whatever covers it.
- `web open` allows more time on a busy host before reporting the browser as hung.

---

## [4.182.2] - 2026-12-23

**PR:** #1901  

**Documentation**
- Website shows an install command per AI tool

---

## [4.182.1] - 2026-12-23

**PR:** #1891  

**Improvements**
- The release launch check now streams the device log to the runner. When the app drew its first screen and logged no crash but the emulator then froze, the run says so instead of reporting an unchecked build; a crash logged before the freeze blocks the upload.

---

## [4.182.0] - 2026-12-22

**PR:** #1885  

**New features**
- The Android Play Store workflows (Flutter and React Native Expo) now start the release build on an emulator before uploading. A build that crashes on launch is not uploaded, and the stack is in the run summary. If the emulator itself cannot run, the deploy goes on with a warning. On by default; turn it off with `metadata.template.options.android_smoke_test: false` in `version.yml`.

---

## [4.181.5] - 2026-12-22

**PR:** #1883  

**Bug fixes**
- Orchestra: a session of a run can no longer `pkill` / `killall` build tools, simulators or browsers by name; it is told to kill its own pids.
- `deploy-status` no longer shows an earlier PR's workflow run as this release's; it says when there is no run yet.

---

## [4.181.4] - 2026-12-22

**PR:** #1879  

**Bug fixes**
- Orchestra `lock wait`: a device held by a pro-launch lease now has a queue, shown by `lock list`; a session whose wait ends without the lock is told to queue again.

---

## [4.181.3] - 2026-12-22

**PR:** #1876  

**Bug fixes**
- Orchestra `lock run`: a second run of the same lock now waits, also from the same agent, so the lock is no longer released while a command still runs under it. A refused renewal names who holds the lock.

---

## [4.181.2] - 2026-12-22

**PR:** #1873  

**Bug fixes**
- Orchestra: a worker's question or report is no longer refused after a few messages, so it always reaches the lead. A long exchange is delivered with one line telling the lead. Only the same text sent again is refused.

---

## [4.181.1] - 2026-12-22

**PR:** #1870  

**Bug fixes**
- Orchestra locks: a device, simulator or browser lock that is in use is no longer told it has run no build; using the device through pro-launch renews the lease.
- Messages about a held lock go to the session holding it only, not to the lead.

---

## [4.181.0] - 2026-12-22

**PR:** #1867  

- The setup guide follows the current `main` > `deploy` flow, in English or Korean
- The deploy question starts on the current value and no longer claims a default
- Choosing Docker + SSH for a type without a deploy workflow now says so
- Config files with tokens are never printed in full

---

## [4.180.3] - 2026-12-22

**PR:** #1864  

### Documentation
- The first-install demo shows the one-card start, and the README says when projectops is not the right tool

---

## [4.180.2] - 2026-12-22

**PR:** #1861  

### Bug fixes
- Asking to show or change settings, including the commit language, now reaches the projectops settings

---

## [4.180.1] - 2026-12-22

**PR:** #1859  

**Bug Fixes**
- iOS store review replace now cancels a review only after the new build is ready, waits for the cancel to settle, and retries a refused submit.
- A final submit failure says that nothing may be in review.

---

## [4.180.0] - 2026-12-22

**PR:** #1856  

- `NO_COLOR` turns terminal colors off
- Cancelling or pressing Ctrl+C before starting leaves no file behind
- Removal steps now cover run logs and the skills installed into other AI tools

---

## [4.179.3] - 2026-12-22

**PR:** #1853  

**New features**
- Orchestra `lock run NAME -- COMMAND`: waits for the lock, runs the command, keeps the lease while it runs, releases it even on failure and returns the command's exit code.

**Bug fixes**
- A refused `lock take` / `lock wait` exits 3.

**Other**
- Skill docs and the worker brief judge a lock by the JSON `ok`.

---

## [4.179.2] - 2026-12-22

**PR:** #1849  

**New features**
- Orchestra locks: when others wait and the holder has run no build for 10 minutes, the holder and its lead are told once. The lock is not taken away.

**Bug fixes**
- Orchestra answers start with `{"ok": true,` again, so scripts that match that text work; the rest stays compact.
- `lock take` and `lock wait` now exit 1 when the lock is not granted, so `lock take x && build` no longer builds without the lock.

**Other**
- Skill docs and the worker brief say to go by the exit code of `lock take`, not to search the answer text.

---

## [4.179.1] - 2026-12-22

**PR:** #1846  

### Bug fixes
* The installer's finish screen takes the legacy label names from the label table, so the release checks pass and the package of the previous release is published.

---

## [4.179.0] - 2026-12-22

**PR:** #1844  

- The README says how to remove projectops from a repository and from your computer.

---

## [4.178.0] - 2026-12-22

**PR:** #1835  

**New features**
- pro-orchestra: `init --portfolio <repo>,<repo>` starts one run over several repositories, and its `status` shows one line per project.

**Bug fixes**
- pro-orchestra: workers stopped at a usage limit are woken after the reset even when the daily successor cap was reached or the watcher never recorded them.
- pro-orchestra: no stopped worker is woken while less than 10 GB of disk is free, and at most one per two minutes.

**Other**
- Tests for many parallel writers (3 operating systems, manual run), run isolation, state from an earlier version and the usage speed warning.

---

## [4.177.0] - 2026-12-22

**PR:** #1832  

**New features**
- Orchestra: answers are shorter (compact English JSON), and `status` shows only open tasks unless `--all` is given.

---

## [4.176.0] - 2026-12-22

**PR:** #1830  

**New features**
- Orchestra: `handover` passes the lead, or a stopped worker's task, to another account in one command, with a dry run.

---

## [4.175.5] - 2026-12-22

**PR:** #1828  

**Bug fixes**
- Orchestra: taking over the lead no longer fails when workers are still running.

---

## [4.175.4] - 2026-12-22

**PR:** #1825  

**Bug fixes**
- Orchestra: a finished wait wakes the agent that started it, not only the lead.
- Orchestra: releasing a device lock also returns that agent's device lease, and leased devices are shown.

---

## [4.175.3] - 2026-12-22

**PR:** #1822  

**Bug fixes**
- Disk cleanup: totals count only the space that really comes back, and `--roots` stays inside the folder given.
- Disk cleanup: worktrees of running orchestra tasks are kept, and a folder without repositories is reported.

---

## [4.175.2] - 2026-12-22

**PR:** #1819  

**Bug fixes**
- Orchestra: a computer lock is no longer stuck with a worker that stopped; the next taker gets it, and a stopped worker cannot take one.
- Orchestra: handing a task to an already running session now checks that session's real model against the model cap.

**New features**
- Orchestra: `lock wait` queues for a lock and returns when it is your turn.

---

## [4.175.1] - 2026-12-22

**PR:** #1816  

**Bug fixes**
- pro-orchestra: a worker successor keeps the worker model, thinking and labels; a limit that resets within 3 hours is waited for; nothing is started on a full disk (#1814)

---

## [4.175.0] - 2026-12-22

**PR:** #1813  

**Improvements**
- pro-orchestra: one watcher per run wakes the lead only when there is something to act on, with no time notices (#1781)
- pro-orchestra: `wait --cancel` ends waits silently and jobs whose process is gone are no longer shown as running (#1781)

---

## [4.174.0] - 2026-12-22

**PR:** #1811  

**New features**
- pro-orchestra: `close-task` ends an old task no report will come for (#1809)

---

## [4.173.0] - 2026-12-22

**PR:** #1808  

**New features**
- pro-orchestra: one message when the free disk drops below the limit, with the build output of verified tasks that can go and a `clean-builds` command; `verify` names it too (#1806)

**Improvements**
- Committed tests cut to the guards that matter (#1804)

---

## [4.172.2] - 2026-12-22

**PR:** #1803  

**Bug fixes**
- pro-orchestra: a dispatched worker or successor that comes up on another account is refused and not counted against the daily cap; providers that pin the account are preferred (#1797)

**Improvements**
- pro-orchestra: one usage-limit message per account with all stopped tasks (#1798)

---

## [4.172.1] - 2026-12-22

**PR:** #1801  

**New features**
- `skill-creator check` gates skill size: it fails on a SKILL.md over the hard limit, a grown allow list, a long description or a broken reference link, and warns on the target and growth
- `skill-creator install-ci --repo <path>` adds that check as a GitHub workflow to another repo with skills

**Improvements**
- `web click` returns as soon as the changed screen is quiet instead of always waiting 800 ms

---

## [4.172.0] - 2026-12-22

**PR:** #1796  

**New features**
- pro-orchestra: the handoff point now follows the plan size (95% large, 90% small), can be set per profile, and hands over early when the window fills too fast (#1784)
- pro-orchestra: workers stopped by a usage limit are marked in the ledger, and reap names the dispatch once the account is free (#1403)
- pro-orchestra: one spend level (generous, normal, saving) with load and disk gates (#1785)

**Bug fixes**
- The watcher-off test now expects the Windows message, so CI passes and the npm package publishes again (#1766)

---

## [4.171.1] - 2026-12-22

**PR:** #1788  

**Bug fixes**
- The installer no longer asks for a GitHub username while detecting the project
- The non-interactive message names the skills and doctor modes

---

## [4.171.0] - 2026-12-22

**PR:** #1780  

**New features**
- When the lead of an orchestrated run nears its usage limit, a successor can now be started on another account by itself, while the old lead still has room
- Several tasks can be handed to workers with one request, and tasks that no worker ever picked up are listed

**Improvements**
- A new lead is woken when running workers finish, without setting up each wait again
- You are now warned when an automatic handover could not happen

**Documentation**
- Added which platforms can hand a run over, and what still stands in the way of moving it to another computer

---

## [4.170.0] - 2026-12-22

**PR:** #1775  

**New features**
- An orchestra task can name several issues; `verify` checks the proof of each

**Bug fixes**
- Umbrella body is left alone when a child cannot be read, and `defer-line` reruns reuse the filed follow-up
- Stale web refs, near-full rollouts, Play Store release mode, quoted wizard values and unquoted deploy values are handled

---

## [4.169.0] - 2026-12-22

**PR:** #1770  

**New features**
- `orchestra setup --answer workers.max_model=...` sets or lifts the worker model cap

**Bug fixes**
- A CLI call made during a plugin update no longer runs from a half-written `*.tmp~` folder
- `create-branch-name` refuses an empty title instead of returning a placeholder branch
- The orchestra lead can send a new order after a worker's report

---

## [4.168.1] - 2026-12-22

**PR:** #1765  

**Bug fixes**
- The macOS Force Quit Applications window no longer blocks every desktop click as a secure prompt. On that window only the close button can be pressed. Login, administrator and keychain windows are handled as before.

---

## [4.168.0] - 2026-12-22

**PR:** #1760  

**Improvements**
- `orchestra heartbeat` answers with the task id, status, agent, lease and last step only.
- `orchestra status` lists the open tasks; `status --all` also lists verified and cancelled ones.

---

## [4.167.6] - 2026-12-22

**PR:** #1757  

**Bug fixes**
- Install and update no longer delete or overwrite your own files, older backups, or gitignore lines, and unchecked deploy workflows stay unchecked
- The issue claim bot no longer closes pull requests that wait on maintainers, closes only after its own warning, and leaves team members alone
- `store set` writes only the setting you asked for, so personal auto-submit defaults are not added to a repository without notice
- Updating an issue's status or umbrella table keeps the text you wrote
- An issue no longer closes when its "Done when" lines are split under sub-headings or cannot be read
- Capturing requests again no longer files duplicate issues, and a missing child number is reported as a failure

---

## [4.167.5] - 2026-12-22

**PR:** #1750  

**Bug fixes**
- Fixed broken section links on the docs site for headings that contain dots.
- Fixed the comment example on the Issue Automation page, which broke out of its code block.
- Replaced the dead Flutter UIScene migration link in the docs, the Xcode selection message and the breaking-change notice.

---

## [4.167.4] - 2026-12-22

**PR:** #1749  

**Bug fixes**
- pro-orchestra: when a tier ceiling leaves no configured model, dispatch now names the ceiling instead of reporting that no account is usable. (#1746)

---

## [4.167.3] - 2026-12-22

**PR:** #1744  

**Bug fixes**
- pro-orchestra: an account name that usage-guard does not know is now printed together with the known names, and the next step points to fixing the account list instead of `assign test`. (#1735)

---

## [4.167.2] - 2026-12-22

**PR:** #1734  

**Bug fixes**
- pro-usage-guard: when the guard hook is registered twice (plugin plus a leftover manual entry), one message to another agent is now counted once, so the limit stays at 6 per 10 minutes.

---

## [4.167.1] - 2026-12-22

**PR:** #1731  

**Bug fixes**
- A hung device screenshot now answers `tool_timeout` with the tool name and memory pressure, instead of a generic capture failure.

**Documentation**
- The contributing guide is now available in Japanese and Simplified Chinese.
- The translation guide is now available in both English and Korean on the docs site.

---

## [4.167.0] - 2026-12-22

**PR:** #1730  

**Improvements**
- `web open` in pro-launch opens faster: about 0.15 to 0.29 seconds less on macOS (Windows not measured).

**Documentation**
- A short web quick guide covers ordinary web work, so the full browser guide is read only when needed.

---

## [4.166.0] - 2026-12-22

**PR:** #1729  

**New features**
- The setup wizard now asks which deploy workflows to install, offers SSH authentication as a list, checks port and JDK numbers, names the project type in repeated questions, and lists optional AI secrets apart from required ones.

**Documentation**
- The CLI pages list the `options` mode (Korean) and `--issue-comment-language`.

**Other**
- Removed an unused message key.

---

## [4.165.0] - 2026-12-22

**PR:** #1723  

- --

---

## [4.164.1] - 2026-12-22

**PR:** #1720  

**Bug fixes**
- Installing several server types in one repository now gives each its own service name, so they no longer replace each other's containers
- Confirming the sample domain during setup no longer writes it into your files

---

## [4.164.0] - 2026-12-22

**PR:** #1716  

**New features**
- `/assign` bot: a claimed pull request that waits on its author (changes requested, failing checks or still a draft) with no author activity for 14 days gets a `stale` label and a comment, and is closed 7 days later with the issue released. A pull request waiting on review never goes stale. An author comment or push removes `stale`.
- `/assign` bot: a pull request from someone who did not claim the linked issue gets the issue when it is free; otherwise it gets a `needs issue assignment` label and a comment, and the issue once it is released. The bot never closes a pull request only for a missing claim.
- `/assign` bot: a claimed pull request closed without merge releases the issue at the next daily pass.
- New optional settings `issue_assignment_pr_idle_days` (14) and `issue_assignment_pr_close_days` (7).

**Bug fixes**
- `/assign` bot: a claim whose pull request is already merged into the development branch is no longer released on day 7 or counted against the limit.

---

## [4.163.1] - 2026-12-22

**PR:** #1714  

- Docs site: the generated options table escapes `<`, so the docs build passes again.

---

## [4.163.0] - 2026-12-22

**PR:** #1713  

**New features**
- `/assign` bot: per-person claim limits (1 open claim without a linked PR for a newcomer, 2 after a first merged PR; owner, members and collaborators exempt), with a reply that lists the person's current claims.
- `/assign` bot: issues with a blocking label (`needs triage`, `status: on hold`, `status: feedback`) cannot be claimed, and `pinned` issues are never reminded or released.
- `/assign` bot: the welcome comment gives the exact release date (UTC), a reminder comes on day 5, and after two releases on the same issue the same person can no longer claim it again by themselves.
- New optional settings `issue_assignment_claim_days`, `issue_assignment_reminder_days`, `issue_assignment_newcomer_limit`, `issue_assignment_contributor_limit`, `issue_assignment_pin_label` and `issue_assignment_blocking_labels`.

---

## [4.162.0] - 2026-12-22

**PR:** #1711  

**New features**
- pro-code-consult reads your personal comment rules (`orchestra style` rules whose id starts with `comment-`) ahead of the repo's comment style, and `diff` flags a new comment that only restates the line below it. A correction can be saved once as a rule.
- pro-orchestra: the lead enforces worker model limits and carries run rules, decisions and recovery steps across dispatch.

**Bug fixes**
- pro-orchestra: `send` no longer fails for Claude Code leads when no finish notification comes back.
- pro-orchestra: machine checks ask the runtime whether it finds a machine's start, instead of naming Paseo, so the architecture rule passes again.

---

## [4.161.0] - 2026-12-22

**PR:** #1705  

**New features**
- pro-github `update-repo` can now change a repository's About text: `--description`, `--homepage` and `--topics`. It shows a before/after dry run first and changes nothing without `--confirm`. An empty value clears a field.

---

## [4.160.0] - 2026-12-21

**PR:** #1699  

**New features**
- Deploy questions are asked per project type
- Web deploy port is now asked in setup

---

## [4.159.0] - 2026-12-21

**PR:** #1697  

**New features**
- New installs now release from the default branch into a deploy branch, with no `develop` unless the default branch itself deploys
- New `--release-branch` and `--development-branch` options, with the old option names still working and showing a deprecation notice
- The doctor command now reports which release layout a repo uses

**Bug fixes**
- The `GITHUB_PAT` environment variable is now actually read by the GitHub skill, as the docs already said
- On macOS, the installer now follows the system language instead of always showing English when the terminal sets no locale

**Improvements**
- Version bumps on the default branch now trigger follow-up steps and flow back to the development branch
- README updates now land on the default branch, and issues are closed when the deploy branch releases

---

## [4.158.1] - 2026-12-20

**PR:** #1689  

**Improvements**
- Removed the little-used project overview skill; issue status and missing evidence stay covered by the GitHub skill

---

## [4.158.0] - 2026-12-20

**PR:** #1686  

**New features**
- Skill meter: one command shows each skill's size, shouted lines, forced self-checks and unreachable references, with adjustable thresholds

**Improvements**
- Thirteen of the largest skills are lighter to load; rare details moved to their reference files
- Skill docs speak plainly: shouted words and warning icons removed, real safety gates kept with their reason
- Skill creator now guides toward lean skills: judgment left to the model, no forced self-check loops
- Code and open-source consulting start from the intent and prefer removing work over adding it
- Usage guard adds less delay to every tool call

**Documentation**
- New lean-harness guide for writing and reviewing skills

---

## [4.149.3] - 2026-12-17

**PR:** #1629  

**Documentation**
- Codex: how plugins update, and the one hook approval for the advanced features

---

## [4.149.2] - 2026-12-17

**PR:** #1627  

**Bug Fixes**
- pro-orchestra --brief output keeps the names in lists

---

## [4.149.1] - 2026-12-17

**PR:** #1624  

**Bug Fixes**
- Korean --help is fully Korean, thanks @iannini25

**Improvements**
- pro-linkedin moved out of projectops-extras to its own package: https://github.com/Cassiiopeia/pro-linkedin

---

## [4.149.0] - 2026-12-17

**PR:** #1619  

**New Features**
- pro-orchestra metrics shows how many turns the lead took while each flow step ran

---

## [4.148.1] - 2026-12-17

**PR:** #1617  

**Bug Fixes**
- pro-usage-guard no longer stops a signed-in Claude profile that was not used for a few hours
- pro-usage-guard says an Antigravity account needs verifying instead of a parse error

---

## [4.148.0] - 2026-12-17

**PR:** #1612  

**New Features**
- pro-orchestra flows add release, test build, E2E and proof steps that nobody has to wait for
- pro-orchestra can hand a task to a session that already knows it

**Bug Fixes**
- Agents on another computer are no longer refused because of this computer's usage limit

**Improvements**
- Starting a worker no longer writes its order twice
- pro-orchestra and pro-brain load far less text
- pro-skill-creator also judges a skill by its token cost

---

## [4.147.0] - 2026-12-17

**PR:** #1598  

**New Features**
- pro-launch drives a physical iPhone: install, launch, logs, screenshots and files for your own QA builds (macOS)
- A borrowed iPhone serves one session at a time, and apps already on it are never overwritten

**Improvements**
- pro-changelog-deploy loads less text; rare cases moved to references

---

## [4.146.0] - 2026-12-17

**PR:** #1597  

**Features**
- Clean up the launch folder: browser caches and old captures are listed, sign-ins are never touched
- Clean up old orchestration runs from a list you approve
- Disk cleanup now uses the same launch folder rules

---

## [4.145.2] - 2026-12-17

**PR:** #1596  

**Bug fixes**
- The orchestra lead warning shows the real agent id and command
- The worker route reason no longer names a sub-agent when a separate session starts
- A failed app recording no longer suggests a desktop permission fix
- Setup no longer fails on a checkout that holds a tool socket file

---

## [4.145.1] - 2026-12-17

**PR:** #1594  

**Bug fixes**
- A run can be limited to chosen accounts, and no step moves to another one
- The ledger records the account a worker really runs on
- A worker message to the lead no longer wakes the worker again and again
- Split parts, design-first notes and time limit notices behave as expected

---

## [4.145.0] - 2026-12-17

**PR:** #1592  

**New features**
- A lead can send work back with numbered points that the worker answers one by one
- Design-first tasks wait for approval before code changes
- Time limits per task, with a choice to extend or split it
- Accepting work checks that reported files exist and pictures differ

---

## [4.144.2] - 2026-12-17

**PR:** #1590  

**Bug fixes**
- Taking over no longer wakes a lead that is not running
- A stop check shows the ended helpers of a stopped worker as stopped

---

## [4.144.1] - 2026-12-17

**PR:** #1587  

**Bug fixes**
- A worker can record the folder it works in

---

## [4.144.0] - 2026-12-17

**PR:** #1585  

**New features**
- A task linked to an issue is accepted only when the issue holds its proof

**Bug fixes**
- An issue is no longer called proven while its done-when lines are unchecked

---

## [4.143.0] - 2026-12-17

**PR:** #1583  

**Bug fixes**
- One usage watcher per computer profile; it ends on its own
- No message is sent to a lead whose usage window is full
- Run summaries count tasks nobody has started yet

---

## [4.142.0] - 2026-12-16

**PR:** #1579  

**New features**
- Orchestra: one setting says which account and model do each kind of work
- Orchestra: work style rules and gates go into every worker brief
- Orchestra: run a lead per project side by side, with locks for shared things
- Orchestra: any session can take over as lead, across Paseo, Orca and accounts
- Orchestra: stop and resume a whole worker tree
- Orchestra: the lead never waits in the foreground
- Orchestra: runs are watched for usage limits and a successor can start
- Issues say what proves them and close when that proof is there
- Web commands can use Ego Lite

**Bug fixes**
- Updates keep issue templates and labels you changed
- Running or dead browser profiles are judged correctly before a folder move
- Bug reports keep masking address queries and page text

**Improvements**
- Skills load less text

---

## [4.141.3] - 2026-12-16

**PR:** #1535  

**Bug fixes**
- The DOM click refuses disabled buttons instead of reporting success
- A timed-out web page names active route rules or a service worker

---

## [4.141.2] - 2026-12-16

**PR:** #1526  

**Bug fixes**
- Disk cleanup no longer treats its own command as a process using a worktree
- Removing one publish target keeps the other stored targets
- Codex installs made before the rename repair themselves
- App recording says when another process already holds the simulator
- Web click failures say why and offer the DOM click
- Web open failures tell a stuck browser from an unreachable site
- Bug reports and orchestration find omp and pi sessions

---

## [4.141.1] - 2026-12-15

**PR:** #1508  

**New features**
- `pro-pm` answers "what is open and what next" in the repo you are in, lists open issues that have not started, and says how to choose the next step

**Bug fixes**
- `pro-launch`: closing the browser no longer deletes the state file when its process id is unreadable
- `pro-launch`: failed route overrides, the stealth script, ffmpeg poster/gif and console reads now report why

**Improvements**
- The interactive installer is split into smaller steps with the same behavior
- Every silent error handler in `pro-launch` states why it is safe

---

## [4.141.0] - 2026-12-15

**PR:** #1500  

**New features**
- New `pro-pm` skill: see running work, what waits for a person, what is done and what lacks evidence across several repos
- Principle document for issue-driven work: every task has an issue and the evidence lives there
- Option to bump a version on a direct push without creating a tag that has no release

**Bug fixes**
- Code consulting counts files copied by sync scripts once instead of several times

**Improvements**
- The installer's interactive and finish screens are split into smaller steps with the same behavior

---

## [4.140.1] - 2026-12-15

**PR:** #1485  

**Bug fixes**
- Argument errors now respect `--lang` and `PROJECTOPS_LANG`
- The `--deploy-trigger-branch` error names the right flag, and three more argument errors use the message catalog
- `--help` no longer splits the `--language` entry and now lists `--no-nexus` and `--no-npm-publish`

**Documentation**
- The docs indexes link Getting started, CLI, Harness patterns and React Native Expo CI/CD

**Other**
- This repository's issue helper comment now follows the language of the issue

---

## [4.140.0] - 2026-12-15

**PR:** #1475  

**New features**
- Add projectops as a plugin in the Claude app and Cowork.
- Offer /assign issue claiming to any repository (opt-in).
- Choose the language of the issue helper comment.

**Documentation**
- New roadmap with good first issues for first contributors.
- How to add the projectops marketplace in the Claude app.

---

## [4.139.1] - 2026-12-14

**PR:** #1460  

**Bug fixes**
- Run Codex hooks on Windows without sh.
- Read Korean prompts correctly in hooks.
- Verify Codex plugin installs and updates.

**Documentation**
- Show both Codex plugin install commands.

---

## [4.139.0] - 2026-12-13

**PR:** #1449  

**New features**
- pro-orchestra can start workers on other computers (Paseo): connect, list, check and remove a machine, run one check on every platform and compare the results
- Remote workers follow the workers.permissions setting and carry the same safety rules as local ones

**Bug fixes**
- Agents blocked by an OS dialog, permission prompt or app setting now try pro-desktop-control first, say what failed, and only then ask
- desktop find and tree no longer reuse ref numbers, so an old ref answers ref_stale instead of hitting another element
- macOS: the app menu bar (File, View, Window...) is now read by desktop find and tree

**Improvements**
- CI architecture check now names the file and line of each failing rule and how to fix it
- Docs site: Vite raised to 6.4.6 (Dependabot alert)

**Documentation**
- CONTRIBUTING setup uses a virtual environment (pip is blocked on macOS Homebrew Python); PR checklist no longer asks for new tests; new feature request form

---

## [4.138.0] - 2026-12-13

**PR:** #1437  

**New features**
- **Changed default:** orchestra workers now start without permission prompts
- Opt out with workers.permissions=runtime-default

**Bug fixes**
- Opening a browser on Windows is about 1.5 s faster
- Closing a browser on macOS no longer leaves profile locks

---

## [4.137.1] - 2026-12-13

**PR:** #1431  

**Bug fixes**
- LinkedIn skill: posts, replies, photo and entry lists match the current site

---

## [4.137.0] - 2026-12-13

**PR:** #1430  

**New features**
- Clicking or pressing a key now reports the text that appeared and disappeared

---

## [4.136.0] - 2026-12-13

**PR:** #1428  

**New features**
- LinkedIn skill: write posts, reply to comments and manage awards by conversation (optional plugin)

---

## [4.135.3] - 2026-12-13

**PR:** #1427  

**Bug fixes**
- Clicking a button that changes its label no longer stalls for 30 seconds
- Uploading a file is reported as success when the page replaces the file box
- The browser opens and closes several seconds faster on Windows
- A login made right before closing the browser is now kept on Windows
- The browser now reports its real version on Windows
- A slightly long lesson is saved instead of being dropped
- Both launch commands now run the same code when pointed at a checkout

---

## [4.135.2] - 2026-12-11

**PR:** #1418  

**New features**
- You can set how long the usage guard waits for a usage check

**Bug fixes**
- A slow or failed usage check no longer blocks your prompts by default
- Screenshots now work on Android devices with more than one display
- The usage guard for omp keeps working after a plugin update
- Fewer false bug reports from the automatic tool watcher

---

## [4.135.1] - 2026-12-08

**PR:** #1408  

**Bug fixes**
- The previous release was not published to npm because an internal code check failed; the check is fixed so this release publishes the same browser skill speed-ups

---

## [4.135.0] - 2026-12-08

**PR:** #1407  

**New features**
- Web page actions in the browser skill run much faster through an optional background helper
- Clicks wait for a loading layer to clear instead of failing
- `web click --text` picks an element by its visible text

**Improvements**
- A single web read call dropped from about 8 s to about 2.3 s, and to about 0.5 s with the helper
- After typing into a field, the reply says the form is not submitted yet and names the next step
- The short-reply option keeps the list of found elements
- The helper can be turned off with `PROJECTOPS_WEB_RELAY=0`; every call then works as before

---

## [4.134.0] - 2026-12-08

**PR:** #1401  

**New features**
- When a lead session stops at its usage limit inside Orca, the check now offers a ready command that wakes it after the limit resets and removes itself
- The usage check can exit with a code that says whether work may start, for use in schedulers

---

## [4.133.3] - 2026-12-08

**PR:** #1398  

**Bug fixes**
- The remaining-room figure in the usage check ignores limits that are skipped near a reset, so it shows the real room

---

## [4.133.2] - 2026-12-08

**PR:** #1397  

**Bug fixes**
- The usage check now says which limit window has the least room left, so a weekly value is no longer mistaken for the 5-hour one

---

## [4.133.1] - 2026-12-08

**PR:** #1396  

**Bug fixes**
- Finishing an issue now removes its "needs triage" label automatically
- The Orca web link warns when its pairing code only grants limited access, and the guide lists common link problems with fixes
- Deploy guidance now warns that a skip-CI commit on the deploy branch will not start deploy workflows, and says how to run them by hand

---

## [4.133.0] - 2026-12-07

**PR:** #1386  

**New features**
- Usage limits can now be relaxed on the day a weekly limit resets, without loosening the 5-hour limit
- Weekly limit rules default to 90% when no value is given

**Bug fixes**
- A profile over its usage limit now stops at its next step instead of continuing to spend

**Documentation**
- Usage limit setup guide covers the new reset options

---

## [4.132.6] - 2026-12-06

**PR:** #1382  

**Bug fixes**
- When usage limits are enforced, a Claude session that is over its rule now stops at its next tool call, including running turns and repeating goal loops
- Claude sessions started from Orca or Paseo folders now follow the rules of the account they are signed in to

**Documentation**
- Explains how to lift the usage guard from Codex or a terminal when every Claude profile is stopped

---

## [4.132.5] - 2026-12-06

**PR:** #1380  

**Bug fixes**
- The launch tool now accepts `--field` to print a single value, like the other commands

**Documentation**
- Added the project note for the mockup viewer device sizes

---

## [4.132.4] - 2026-12-06

**PR:** #1379  

**Bug fixes**
- The mockup viewer shows phone and tablet pages at real device sizes, so pages no longer stretch to the browser height
- The viewer warns when a page is wider than the selected device and offers a one-click switch to Desktop
- A mockup can name the device it is made for, and the viewer opens it there instead of the last device you used
- Starting the mockup server now explains its empty redirect and gives a command to check that it is running

---

## [4.132.3] - 2026-12-06

**PR:** #1377  

**Documentation**
- Knowledge notes for the CLI self-update and the Windows page path fix

---

## [4.132.2] - 2026-12-06

**PR:** #1376  

**Bug fixes**
- The shared command entry point now updates itself when it meets a newer skill, so extras skills such as remote link and skill bug no longer fail with an unknown-skill error after an update
- Remote link no longer crashes on Windows Git Bash when a page path starts with a slash; it restores the page path or explains how to pass it

**Other**
- Removed unused imports from the standalone command tools

---

## [4.132.1] - 2026-12-06

**PR:** #1373  

**Bug fixes**
- Disk cleanup, remote link and image commands now answer a mistyped option with the usage of that exact command
- Orchestra workers registered by role can now be found and messaged by that role

**Improvements**
- Disk cleanup and remote link commands accept `--field` / `--fields` to print only the values you need

---

## [4.132.0] - 2026-12-06

**PR:** #1372  

**New features**
- Standalone skill tools accept --field and --fields to print one value

**Improvements**
- A wrong option now shows that command's own usage, not the full list

**Documentation**
- Added notes on test APK Firebase settings and the skill-bug watch fix

---

## [4.131.1] - 2026-12-06

**PR:** #1368  

**Bug fixes**
- Flutter test APK builds no longer send an unset Firebase app id; they use the Firebase deploy workflow's value or say clearly that it is missing
- A failed Firebase upload in a test APK build is now shown as an error instead of a silent success
- Store readiness check reports Firebase workflows whose app id is still a template value
- The skill bug watcher no longer reports unrelated simulator commands after a recovered failure

**Documentation**
- Knowledge note for the create-pr --title change

---

## [4.131.0] - 2026-12-06

**PR:** #1367  

**New features**
- pro-orchestra can run workers in Orca, as new tabs or idle open tabs
- Codex and omp workers are tracked under their lead like Claude Code workers
- The installer asks once whether to add the advanced (extras) skills

**Bug fixes**
- github create-pr accepts --title like its other flags
- A wrong argument now shows the usage of that command, not the whole command list

**Documentation**
- Guide for adding a new orchestra runtime

---

## [4.130.1] - 2026-12-06

**PR:** #1365  

**Bug fixes**
- Codex can read the projectops-extras hooks config again, so its hooks load

**Documentation**
- Added the knowledge note for pro-orchestra

---

## [4.130.0] - 2026-12-06

**PR:** #1361  

**New features**
- New optional skill pro-orchestra: one lead agent splits heavy work among workers across accounts and tools
- Workers are picked by task kind, remaining usage, free memory and file overlap
- The lead role passes to a fresh session when usage or context runs high
- Lost workers are found and their tasks resumed without losing work
- Run metrics compare token use and wall time between runs

**Bug fixes**
- Runs are found from any folder, including linked worktrees

**Documentation**
- Skill guide, message protocol and settings reference for pro-orchestra

---

## [4.129.0] - 2026-12-04

**PR:** #1357  

**New features**
- Add model-to-profile policy rules (only, deny, prefer) with weekday and time windows to pro-usage-guard
- Add automatic profile routing (pick) with Paseo and Orca agent name resolution
- Add stricter enforcement hooks for Claude Code, Paseo, omp, and pi with a single-turn handoff escape for usage-capped sessions

---

## [4.128.1] - 2026-12-03

**PR:** #1354  

**Bug fixes**
- Release automation works again on public repositories

**Documentation**
- Release trigger pages updated

---

## [4.128.0] - 2026-12-03

**PR:** #1353  

**New features**
- Usage limits and go/stop check for every AI tool profile
- One tidy folder layout for projectops files
- Issues need result evidence before being marked done
- Store deploy readiness check for secrets and setup
- Warning for workflow branches missing on the remote

**Bug fixes**
- Messages to running agents are no longer blocked by usage limits
- Repeated sends between two agents are now stopped
- iOS simulator actions no longer hit another session's device
- Safer window targeting in desktop control
- Fewer false alarms in automatic skill bug reports
- Two-step web sign-in and TestFlight signing fixes

**Improvements**
- Cleaner code comments and small internal cleanups

**Documentation**
- Harness patterns page is now available in English

---

## [4.127.0] - 2026-11-30

**PR:** #1332  

**New features**
- Secret file upload can sign in with an SSH key

**Bug fixes**
- Quoting the app build command in a comment no longer starts a build
- Issue comment builds find the issue branch even when its name has type tags
- Desktop recognizes the Korean keychain prompt
- gbrain doctor on Windows no longer reports wired harnesses as failed
- Release detection no longer treats a leftover deploy branch as a deploy tier

---

## [4.126.2] - 2026-11-30

**PR:** #1326  

**Documentation**
- README says who projectops is for and shows the wizard right under Get started
- New SUPPORT page points questions to Discussions and bugs to the issue forms

---

## [4.126.1] - 2026-11-30

**PR:** #1319  

**Bug fixes**
- Android test and Play Store builds start again on the newest Ubuntu runner
- Tester notes list only the changes of the branch being built
- Long commit titles are shortened in tester notes

---

## [4.126.0] - 2026-11-30

**PR:** #1320  

**New features**
- GBrain can now be connected to omp, and the connection steps aside once GBrain supports omp itself

---

## [4.125.0] - 2026-11-30

**PR:** #1315  

**New features**
- Code consulting flags issue numbers, chat leftovers and filler phrasing in comments
- Code scan reports the repo's comment style so new comments match it
- New using-projectops entry skill that points to the right skill for each request
- Skill tables and skill counts are generated from one catalog

**Bug fixes**
- Project type check no longer fails on Windows checkouts with CRLF line endings
- Purpose comments such as "Used to pick ..." are no longer reported as history

**Documentation**
- Comment standard rewritten as a short, general rule set that follows each repo's own style
- Contributor guide explains the comment rule and how to add a skill

---

## [4.124.0] - 2026-11-30

**PR:** #1307  

**New features**
- The skills installer can now install, update and remove the skills in omp (oh-my-pi)

**Documentation**
- Skills guide explains the omp install and how to turn on plugin auto-update
- Added knowledge notes for the Firebase notes script and the Xcode 27 runner change

---

## [4.123.0] - 2026-11-29

**PR:** #1305  

**New features**
- Test builds send testers one notes layout: build, issue and branch changes
- Choose tester note sections and commit count in version.yml
- Expo test APK can upload to Firebase App Distribution
- iOS builds use the Xcode 27 runner by default (iOS 27 SDK)

---

## [4.122.1] - 2026-11-29

**PR:** #1302  

**Documentation**
- Clearer comment in the installer prompt engine

**Other**
- Four more starter issues for first-time contributors

---

## [4.122.0] - 2026-11-29

**PR:** #1297  

**New features**
- With your yes, the agent can answer a macOS keychain password prompt for you when you are away
- New starter issues for first-time contributors

**Bug fixes**
- Open-source consulting commands accept the usual --field, --fields and --brief options

---

## [4.121.0] - 2026-11-29

**PR:** #1291  

**New features**
- Connect every Claude Code profile on one computer to your brains in one command
- Brain check shows each profile's brain entries, hooks and transcript coverage

**Bug fixes**
- A profile on a hosted brain no longer reports a failed setup with no explanation

---

## [4.120.2] - 2026-11-26

**PR:** #1290  

**Bug fixes**
- Flutter builds no longer stop at the Firebase config step after an install or update
- Play Store deploy finds its settings script in monorepos
- iOS apps with a widget or other extension now archive and sign
- Release commits no longer pick up Python cache files

**Improvements**
- iOS workflows can install an optional app extension provisioning profile

**Documentation**
- TestFlight guide explains signing for apps with extensions
- Workflows mode help says which version.yml parts it updates
- Knowledge note for agent tool discovery

---

## [4.120.1] - 2026-11-26

**PR:** #1287  

**Bug fixes**
- Team brain check no longer says members cannot write when they can
- A refused team brain write now shows the server's reason
- HTTP checks are no longer blocked by bot filters

**Documentation**
- Desktop guide names the macOS password prompts only a person can answer
- Knowledge notes for the installer, sign-in and browser tab fixes

---

## [4.120.0] - 2026-11-26

**PR:** #1284  

**New features**
- Ask whether a screen recording is running on a device
- Pass issue, PR and comment bodies with a --body-file option
- Build a commit message frame from a branch name

**Bug fixes**
- Ctrl+C now really stops the installer and says what was already changed
- A new, empty GitHub repo no longer gets "(unknown)" as its default branch
- Doctor no longer lists the optional AI keys as required secrets
- A browser tab opened by name is the one later commands read
- Sign-in hand-over no longer shows the stored password
- Clearer hints for wrong app wait and app install options
- Plugin cache scan stays within its time budget

**Improvements**
- Doctor flags branch values that cannot be real branch names

**Documentation**
- Options reference tables brought up to date

---

## [4.119.0] - 2026-11-25

**PR:** #1283  

**New features**
- Team brains can be set up for direct writes in one answer
- Connect to an existing team brain server with its address and key
- Store tokens from a file or the clipboard, no terminal needed
- One teammate guide with key, connect line and check step
- Brain doctor confirms a token can really write

**Improvements**
- Setup fills in a missing version.yml section and keeps going
- Brain settings can be imported from another computer

**Documentation**
- Knowledge note on the team brain write destinations

---

## [4.118.0] - 2026-11-24

**PR:** #1281  

**New features**
- pro-brain lets you choose where notes are saved: the repo, the gbrain on this computer, remote gbrains, or several at once
- Notes go straight to every chosen place, and saving again updates the same note instead of adding a copy
- A check command tells you, for each place, why saving would fail and how to fix it (missing tool, locked database, missing or read-only key)

**Bug fixes**
- Notes saved from Windows editors are no longer rejected
- A note you edited by hand in the repo is not silently overwritten
- Checking a local brain on Windows no longer risks stopping the running gbrain process

---

## [4.117.2] - 2026-11-24

**PR:** #1280  

**Bug fixes**
- pro-gbrain can actually install background brain maintenance on macOS and Linux (it was always refused before)
- pro-gbrain shows the background jobs you already have before adding another
- pro-gbrain works on Korean Windows consoles and explains the manual steps where GBrain does not support Windows yet

---

## [4.117.1] - 2026-11-24

**PR:** #1279  

**Bug fixes**
- pro-gbrain warns before installing a background maintenance job on a brain that a server may already maintain

---

## [4.117.0] - 2026-11-24

**PR:** #1278  

**New features**
- pro-gbrain can register a document folder as a brain source and fill in missing embeddings after you turn them on

**Bug fixes**
- Trying pro-gbrain in a separate test folder no longer changes your real Claude Code or Codex settings
- Saving the same issue's knowledge again now updates one note instead of creating a second file
- Clearer next steps when an embedding model, key or scheduled runner cannot be used

**Documentation**
- Added the knowledge note for the pro-gbrain update

---

## [4.116.0] - 2026-11-24

**PR:** #1277  

**New features**
- pro-gbrain now handles GBrain setup end to end from one place: install, brain setup, Claude Code and Codex connection, indexing, search, embeddings and local HTML sharing
- A setup check shows what is done, whether Claude Code and Codex use the same brain, and the next step to take
- Choose several moments to save project knowledge (report, issue done, merge, confirmed deploy) without duplicate notes

---

## [4.115.1] - 2026-11-24

**PR:** #1274  

**Bug fixes**
- `/pro-gbrain share` accepts any teammate name, including spaces, capitals and non-Latin letters

**Documentation**
- Knowledge note on how `/pro-gbrain` is designed and what to watch for

---

## [4.115.0] - 2026-11-24

**PR:** #1273  

**New features**
- New `/pro-gbrain`: attach a repo to GBrain in one command, with one question (alone or with your team)
- Team brain setup end to end: server brain, repo switch, hourly sync script, registry and a final read-only check
- `/pro-gbrain status`, `repair`, `share` (teammate read-only key in a private message) and `remove` (deletes nothing)

**Bug fixes**
- `/pro-brain` connect no longer reports a failure after the source was added with newer GBrain

**Documentation**
- Brain server contract for teams that run their own server, and a plain-language how-it-works page

---

## [4.114.0] - 2026-11-23

**PR:** #1270  

**New features**
- Every skill keeps its secrets in one credential store and refers to them by name
- Check which saved credentials are missing or unreferenced, names only
- Save a token by typing it in a terminal or from an environment variable, never through the chat
- Optionally move the shared GitHub token into the credential store after you agree
- pro-brain connects you to your team brain with one yes, using the token you saved once
- Replace a team brain token everywhere with one rotate command
- Optionally share the team brain connection in the repo without any token in the file
- A team brain address is checked when saved, so a mistyped brain name is caught early
- Guided GBrain install: one question, then the exact commands and how to check them

**Documentation**
- One page explains where shared settings, personal secrets and agent connections live

**Other**
- This repository now keeps its own knowledge notes

---

## [4.113.0] - 2026-11-23

**PR:** #1264  

**New features**
- pro-brain setup now asks how you use the repo's knowledge: repo only, your own GBrain, a team brain or an install guide
- pro-brain can add the repo's notes to your own local GBrain with your yes, and stops if that name is already taken
- Teams can record their shared brain server in the repo so every member sees the same connection steps

**Documentation**
- The pro-brain guide explains each choice in a simple table and how a team sets up its brain server

---

## [4.112.0] - 2026-11-23

**PR:** #1262  

**New features**
- pro-brain sets itself up with two questions
- Knowledge notes per issue, change set or merge
- Agent rule block in CLAUDE.md, gitignore aware
- List merged work that still has no note
- Notes record endpoints, migrations, setting names

**Documentation**
- Plain-language guide to how pro-brain works

---

## [4.111.0] - 2026-11-22

**PR:** #1260  

**New features**
- New optional skill pro-brain keeps an issue's decisions, reasons and cautions as a knowledge note in the repo for a team brain
- A repo can turn knowledge capture on in version.yml, and updates keep that setting
- The implementation report now points to the knowledge note step when the repo turns it on

**Documentation**
- The project registry guide covers which brain syncs a project's knowledge folder

---

## [4.110.2] - 2026-11-21

**PR:** #1258  

**Bug fixes**
- Disk cleanup keeps plugin versions that a project still has installed, even when they are older than the newest two
- Disk cleanup no longer crashes on an unexpected installed_plugins.json shape

**Improvements**
- Monorepo detection takes the fallback type from the project type registry

**Documentation**
- The CLI docs point to the generated type table and describe bare React Native correctly

---

## [4.110.1] - 2026-11-21

**PR:** #1256  

**Bug fixes**
- A bare React Native project is no longer detected as Expo when a script mentions "export"

**Improvements**
- Project types are defined in one registry, so adding a type takes one entry and a workflow folder
- Version sync reads each type's version file format from the registry
- The --type help list and menus follow the detection order

**Documentation**
- Type tables in the READMEs, CLAUDE.md, version-control and detection docs are generated from the registry
- The "add a project type" guide describes the registry steps

---

## [4.110.0] - 2026-11-21

**PR:** #1253  

**New features**
- The wizard now asks for the deploy branch right after the development branch
- Branch flags are saved to version.yml in workflows mode too
- The run summary lists typed branch values it could not apply, with the reason
- Workflows you edited that differ only in branch names now get the new branch
- Disk cleanup finds old Claude Code plugin versions you can remove

---

## [4.109.0] - 2026-11-21

**PR:** #1251  

**New features**
- New extras skill pro-project-blueprint: start a new project the owner's way without re-asking (repo layout, branches, public-repo secrets, server deploy)
- Project registry in the blueprint config: per-project repos, deploy, domains and database, with shared infra defined once

---

## [4.108.0] - 2026-11-21

**PR:** #1247  

**New features**
- React Native Expo projects get app workflows on install: CI, test APK and TestFlight builds from an issue comment, Play Store and TestFlight deploys, all without EAS
- Expo build number follows version.yml version_code automatically
- pro-github can change repo visibility and delete a repo, with a dry run and an explicit confirmation

**Bug fixes**
- Monorepos with projects in subfolders (for example server/ and mobile/) are detected correctly without --type
- The install summary links to docs pages that exist instead of missing README files
- A Play Store upload to an app that is still a draft retries as a draft release

**Improvements**
- Build helper scripts share one step output writer

**Documentation**
- New React Native Expo CI/CD guide (English and Korean)
- The "add a project type" guide lists every place a new type must be registered

---

## [4.107.0] - 2026-11-18

**PR:** #1234  

**New features**
- iOS builds can run on the Xcode 27 runner (repo variable `IOS_RUNNER=xcode-27`) to meet the App Store iOS 27 SDK rule (ITMS-90725), and a build stops early if the app lacks the UIScene lifecycle
- Web sign-in can use the Ego Lite browser when it is available, with the old engine as the fallback

**Bug fixes**
- TestFlight uploads made with Xcode 27.2 are no longer reported as failed when they reached App Store Connect (newer fastlane and Ruby, plus a check against App Store Connect)
- Sign-in engine checks no longer break on non-UTF-8 console output

**Improvements**
- The iOS release script is split into its flow and its rules, so each part stays small

---

## [4.106.0] - 2026-11-17

**PR:** #1225  

**New features**
- Every failure answer now says what to do next, so an agent never hits a dead end

**Bug fixes**
- Links and buttons inside an iframe can be downloaded, checked, selected, hovered and pressed
- App swipe accepts `--direction up` and a plain `app swipe up`, and argument errors show the hint first
- A hung device tool now reports a timeout with host memory load instead of a vague "check the input" error

---

## [4.105.1] - 2026-11-15

**PR:** #1220  

**Improvements**
- pro-remote-link keeps its saved links and tunnel records in a folder named after the skill (`~/.projectops/remote-link`). If you saved an Orca link before, move the old `~/.projectops/tunnel` folder there

---

## [4.105.0] - 2026-11-15

**PR:** #1219  

**New features**
- pro-remote-link: ask for an Orca or Paseo link and get one link to open the app from outside
- Paseo links come from its relay, no tunnel needed, with a warning when no password is set
- New `apps` check shows which supported apps are running and reachable now

**Other**
- pro-orca-tunnel is renamed to pro-remote-link; saved Orca links keep working

---

## [4.104.8] - 2026-11-14

**PR:** #1217  

**Bug fixes**
- The deploy settings comment in version.yml follows the repository language
- The Projects sync wizard now generates the same English-logging worker the setup scripts install (wizard 2.5.1)

**Improvements**
- The Spring PR preview workflow shows English job names
- A new code rule catches history narration in English comments

---

## [4.104.7] - 2026-11-14

**PR:** #1216  

**Improvements**
- The whole repository is English for contributors: code comments, docstrings, messages and maintainer rules (localized Korean text is unchanged)
- Play Store and TestFlight Fastfile templates log in English (wizards 1.8.1 and 1.7.1)

---

## [4.104.6] - 2026-11-14

**PR:** #1211  

**Bug fixes**
- Phone and Tablet in the mockup viewer and in capture now show full-page mockups at phone and tablet width (contributed by @EM-H20)

---

## [4.104.5] - 2026-11-14

**PR:** #1209  

**Bug fixes**
- web login --until-url no longer finishes early on a sign-in page whose address mentions the target (contributed with @luanpv2003)

**Documentation**
- The worktree script and its helper package print English (contributed with @luanpv2003)
- The README translation check runs on demand instead of in CI

---

## [4.104.4] - 2026-11-14

**PR:** #1205  

**Documentation**
- The contributing guide explains when automated pull requests are closed without review

---

## [4.104.3] - 2026-11-14

**PR:** #1202  

**Bug fixes**
- Section links on the documentation site jump to their heading again, on Korean pages too
- A browser command run outside a project no longer borrows another session's project and browser
- Waiting and asserting on a URL ignore the query string; two reference images with the same name no longer overwrite each other
- Installer messages that were always Korean now follow the chosen language

**Documentation**
- Skills guide counts fixed, a full single-task table, sections for every extras skill and the newer pro-launch features
- One table of comment commands, every issue template explained, a Contributing page and new troubleshooting entries
- The template initializer, release and CI workflows and several scripts show English output
- Contents lists for the long release guides and a knowledge base entry for browser_attach_failed

---

## [4.104.2] - 2026-11-14

**PR:** #1196  

**Documentation**
- Contributor guide notes where the shared output options live so they stay consistent

---

## [4.104.1] - 2026-11-14

**PR:** #1195  

**Improvements**
- Clearer names and shorter descriptions in a few tools after the seventh code audit; no behaviour change

---

## [4.104.0] - 2026-11-14

**PR:** #1193  

**New features**
- Run PowerShell and Python scripts on Windows servers over SSH without quoting or encoding problems
- Device acquire warns when an Android emulator is almost out of storage
- Dispatching a workflow refuses when the workflow would build a different branch than you asked for

**Bug fixes**
- App install says when the emulator is out of storage instead of a generic failure
- Short (--brief) results keep the text, lines and output of read commands
- Waiting for a URL no longer matches text inside the query string
- Render cleanup accepts lists and removes Podfiles created during the render
- Korean labels render correctly in Flutter render captures
- PR details include the base and head branch
- Release branch checks fetch first, so commit counts are current
- Committing a list of paths from zsh works, and an empty --root is rejected
- --brief works in the mockup and image tools, --fields always returns JSON, and repeated --ref keeps every reference

---

## [4.103.3] - 2026-11-14

**PR:** #1190  

**Documentation**
- A redesigned README: one look across every image, a real release cycle drawn from this project, feature cards and a skill map
- The UI mockup demo now shows a polished customer app and kitchen display

---

## [4.103.2] - 2026-11-13

**PR:** #1174  

**Documentation**
- The server preview guide now gives the comment commands that actually work (@projectops server build)
- The commit message example matches the format the release version check reads
- Links between Korean documentation pages work again
- A full reference of CLI flags and version.yml options, generated from the source
- Getting started walks from install to your first release, with a short FAQ

---

## [4.103.1] - 2026-11-13

**PR:** #1172  

**Bug fixes**
- Two agent sessions in the same project no longer close or take over each other's browser
- Reopening a shared browser profile reattaches to its running browser instead of failing on the profile lock

**Documentation**
- Contributing guide explains /assign and how maintainers merge pull requests opened against the wrong branch

---

## [4.103.0] - 2026-11-13

**PR:** #1161  

**Other**
- Contributors claim an issue with /assign and release it with /unassign; other wording gets a hint instead of an assignment

---

## [4.102.0] - 2026-11-13

**PR:** #1156  

**Other**
- Community issues are assigned automatically when a contributor comments /assign, and released after 7 days without a pull request

---

## [4.101.2] - 2026-11-13

**PR:** #1150  

**Bug fixes**
- Browser navigation accepts the address directly (web goto https://…), not only with --url
- Screenshot results show which page was captured, so a wrong tab is easy to spot
- Common action names such as "screenshot" now point you to the right command

**Documentation**
- Reference links inside several skill guides now resolve correctly (thanks to our first community contributors)
- The contributing guide explains how to claim an issue before starting

---

## [4.101.1] - 2026-11-13

**PR:** #1144  

**Documentation**
- The README first screen goes straight from what projectops does to how to start; the latest version moved further down
- Contributor rules have an English summary, and adding a skill has a step-by-step checklist

**Other**
- CI warns when a README translation falls behind the English README

---

## [4.101.0] - 2026-11-13

**PR:** #1139  

**Other**
- A structured form for reporting agent skill bugs in the projectops repository

---

## [4.100.2] - 2026-11-13

**PR:** #1137  

**Documentation**
- The README shows how long a release takes on this repository, with a way to check it yourself

---

## [4.100.1] - 2026-11-13

**PR:** #1135  

**Documentation**
- Skill instructions are reorganized so agents find the right guide in one step, with a contents list on long guides
- The launch skill is a short routing table, with device and evidence guides split out

---

## [4.100.0] - 2026-11-13

**PR:** #1134  

**New features**
- Flutter store deploys can switch one release to manual go-live (`STORE_RELEASE_MODE`), with automatic release kept as the default
- New `--ci-minutes-saver` option cuts Actions minutes for private repos (CI on PRs only, doc-only changes skipped, iOS build on demand)
- Release tooling recognizes a development > default > deploy three-branch setup
- Web sign-in guide for Google, Apple, Naver, Kakao and GitHub, with Apple two-factor on the same Mac

**Bug fixes**
- Screen recordings stopped before 3 minutes are now playable, and the reported length is the real video length
- Recording stop works from any working folder and no longer leaves the recorder running
- Skill commands no longer crash when the current folder cannot be read; they explain what to do instead
- A click inside a login iframe is no longer reported as "nothing visible changed"
- Release notes collect the right commits when the default branch is not `main`
- Deploy workflows written with multi-line branch lists are reached again
- Interactive update keeps the chosen deploy trigger branch

**Improvements**
- Desktop permission check names the app (Terminal, Paseo, Cursor…) that needs Accessibility and Screen Recording

---

## [4.99.1] - 2026-11-12

**PR:** #1129  

**Bug fixes**
- The skill bug watcher no longer reports raw device commands as a workaround after you borrow a new device
- The Orca tunnel skill checks whether a tunnel is running without risking stopping it on Windows

---

## [4.99.0] - 2026-11-10

**PR:** #1127  

**New features**
- New extras skill `pro-orca-tunnel`: ask for the Orca URL and get one link that opens Orca desktop from another device
- Reuses a live tunnel and cleans up stale ones, works on macOS, Windows and Linux, no Cloudflare account needed

---

## [4.98.0] - 2026-11-10

**PR:** #1124  

**New features**
- Optional separate deploy branch: deploy workflows can run from a branch other than the default branch (`--deploy-trigger-branch`); without it nothing changes

---

## [4.97.4] - 2026-11-10

**PR:** #1123  

**Documentation**
- Agent instructions are split into short per-area guides

---

## [4.97.3] - 2026-11-10

**PR:** #1121  

**Improvements**
- The npm package is published without a stored token (npm Trusted Publishing)
- Version sync is organised per project type, with no change in behaviour

---

## [4.97.2] - 2026-11-10

**PR:** #1118  

**Improvements**
- Skills read the same in Codex and other agents, not only Claude Code
- The mockup viewer server is split into smaller parts

---

## [4.97.1] - 2026-11-10

**PR:** #1116  

**Documentation**
- README and docs index show the current number of skills (18)

---

## [4.97.0] - 2026-11-10

**PR:** #1113  

**New features**
- Presentation practice page: text size controls for the script and the feedback cards
- Drag the borders between the slide, the script and the cards to resize them
- Open the slide, the script or the feedback cards in their own window, in sync
- The practice page layout is remembered per deck
- PPT export keeps gradients, shadows, mixed text styles and styled tables

**Bug fixes**
- Practice page no longer lags with large imported decks or on slow connections
- Slide changes no longer download every picture again
- Header buttons no longer wrap on narrow windows

**Improvements**
- Large pictures are shown as lighter copies; originals and PPT export are unchanged
- The mockup viewer responds faster

---

## [4.96.0] - 2026-11-09

**PR:** #1110  

**New features**
- `/pro-code-consult` looks wide before a refactor: files that always change together, and every copy of a name, value or file across code, native, web, config and docs
- Refactors end with a built-in review for missed copies and edge cases (empty values, errors, limits, repeats, platforms)

---

## [4.95.0] - 2026-11-09

**PR:** #1108  

**New features**
- `/pro-code-consult` is now a core skill: audit AI-written code, refactor one item at a time, check each diff, freeze violations — no extras plugin needed

---

## [4.94.3] - 2026-11-09

**PR:** #1106  

**Improvements**
- The image skill runs Codex and Antigravity without stopping for permission prompts
- When a free image quota runs out, the skill says when it resets and moves on to the next tool right away

---

## [4.94.2] - 2026-11-09

**PR:** #1105  

**Bug fixes**
- The image skill works on Windows consoles that are not UTF-8, including folders with non-English names
- Cut-out images from tools without transparency no longer get grey or pink edges; the background color is picked to stay away from the character's colors

---

## [4.94.1] - 2026-11-09

**PR:** #1104  

**New features**
- New `/pro-image` skill is now published to npm: make backgrounds, characters, icons and illustrations in your project's own art style

**Bug fixes**
- The image skill guide passes the English-only check, so the release build completes

---

## [4.94.0] - 2026-11-09

**PR:** #1103  

**New features**
- New `/pro-image` skill: make backgrounds, characters, icons and illustrations in your project's own art style
- Draws with Codex on your ChatGPT plan, Antigravity, or Claude as a fallback, in the order you choose once
- Finished images come at the exact size you need, with real transparent backgrounds when asked
- Compare a few art styles side by side on one board and pick the one that fits your app

**Documentation**
- Skill guides, READMEs and settings reference now cover the new image skill

---

## [4.93.0] - 2026-11-09

**PR:** #1101  

**New features**
- Record a run-through from the practice page; each slide's time is measured automatically

---

## [4.92.0] - 2026-11-09

**PR:** #1098  

**New features**
- New pro-presentation skill: build a talk as an HTML deck, or import a PPT/PDF
- Rehearse slide by slide with coaching that fits the script to the speaker and remembers their directions
- Local practice page that refreshes on every edit and saves script edits back to the deck
- Export versioned PDF and editable-text PPT, checked against the HTML

**Documentation**
- Skill guides, presentation settings, and skill lists updated in every README language

---

## [4.91.2] - 2026-11-08

**PR:** #1096  

**Improvements**
- Tidied internal notes in the browser tools; behaviour is unchanged

---

## [4.91.1] - 2026-11-08

**PR:** #1095  

**Bug fixes**
- Pages no longer reload at every browser command on a dark-mode PC
- Text typed into a search box is now checked, and retyped if the box cleared it
- Shell commands on Windows no longer run inside WSL by mistake

**Improvements**
- New browser tabs open in the background, so the tab you are watching stays put
- A session gets its own tab instead of taking one another session is using
- Results now say when a page reloaded on its own between commands

---

## [4.91.0] - 2026-11-08

**PR:** #1093  

**New features**
- New optional skill pro-disk-cleanup: finds and safely frees disk space on macOS, Windows and Linux
- Read-only scan first, then three tiers: safe items after one confirmation, costly items only when you name them
- Finished issue worktrees are checked on GitHub, backed up and removed with branches kept
- Covers build output, package and IDE caches, browser caches and Docker leftovers, plus big unknown folders

**Documentation**
- Recorded the cause of a first-run E2E error in the UI mockup checklist

---

## [4.90.3] - 2026-11-08

**PR:** #1092  

**Bug Fixes**
- When a browser tab ignores clicks, web click now says so clearly and suggests a fix, instead of reporting that nothing changed
- The --dom-click option now also works when a tab ignores browser input

---

## [4.90.2] - 2026-11-08

**PR:** #1090  

**Documentation**
- README shows a live mockup demo and puts setup first

**Other**
- CI now runs the Python checks on Windows too

---

## [4.90.1] - 2026-11-08

**PR:** #1089  

**Documentation**
- README shows a live mockup demo and puts setup first

**Other**
- CI now runs the Python checks on Windows too

---

## [4.90.0] - 2026-11-07

**PR:** #1088  

**New features**
- `device show --device` shows one device with its owner
- Updates list the settings moved from retired workflows

**Bug fixes**
- iOS store submit no longer changes a version that is waiting for review
- `deploy-status` says when a release PR will not merge by itself
- `web click` no longer reports failure after a click that navigated, and says when nothing visibly changed
- The certificate error hint now points to `--ignore-cert-errors`

---

## [4.89.3] - 2026-11-07

**PR:** #1087  

**Bug fixes**
- `github get-output-path` accepts a title without `--title`
- `shrink`, `mask` and `redact` accept `--root`
- `render run` says when a capture was saved under a new name
- `doctor` no longer hangs on a blocked network
- The mockup list stays visible in a narrow window

---

## [4.89.2] - 2026-11-07

**PR:** #1085  

**Bug fixes**
- `/pro-ui-design` no longer fails with `bad_args` on machines that already had projectops installed

---

## [4.89.1] - 2026-11-07

**PR:** #1084  

**Bug fixes**
- Mockup capture now finds options whose names are not in English

**Documentation**
- Pasted images may be temporary, so they are uploaded early

---

## [4.89.0] - 2026-11-07

**PR:** #1083  

**New features**
- Issues and completion comments now include images, captures, E2E results and logs without being asked
- New `pro-launch` commands `mask` and `redact` hide sensitive content before posting

---

## [4.88.0] - 2026-11-07

**PR:** #1081  

**New features**
- `/pro-ui-design` shows UI mockups on a local URL to compare, press and pick
- Compare animations with replay and slow motion
- Press through linked prototypes where one screen updates another
- Mockups use your repo's real tokens and fonts
- Post mockups to an issue as PNG or GIF
- Your choice carries into later skills, and each project remembers its design notes

**Bug fixes**
- Design request board images now work with an installed Chrome

**Improvements**
- `/pro-ui-design` replaces `/pro-design-brief`; saved settings carry over

---

## [4.87.0] - 2026-11-04

**PR:** #1062  

**New features**
- The documentation site now has a page comparing projectops with release-please, semantic-release and changesets
- Documentation pages now show proper titles, descriptions and previews in search results and shared links

**Documentation**
- Explained who can run the preview and QA comment commands on public repositories
- Added Windows fixes to the troubleshooting guide
- Corrected a wrong date in the Korean, Japanese and Chinese READMEs

---

## [4.86.0] - 2026-11-04

**PR:** #1057  

**New features**
- Workflow run listings now show who started a run and whether it came from a fork, and can filter by trigger and date

**Bug fixes**
- The legacy SSH connector now remembers a server's host key and refuses a changed one instead of accepting any key

**Other**
- New npm versions are published only after checks pass on every OS

---

## [4.85.0] - 2026-11-04

**PR:** #1055  

**New features**
- Release checks now run on Node 20 and 24 and install into a folder with a non-English name on every OS

**Bug fixes**
- The installer no longer crashes on Windows when the project folder name has non-English characters
- Skills no longer fail on Windows in a repository under a non-English folder
- Opening several browsers at once on Windows no longer fails
- The TestFlight wizard now gives a Windows command that runs in the default PowerShell
- On public repositories, release automerge only accepts PRs from the same repository
- On public repositories, preview deploys and QA issue commands now need a trusted commenter
- Doctor no longer reports a false permission warning on Windows line endings

**Improvements**
- A path too long for Windows now shows the real cause instead of a network hint
- The installer now shows why a skills copy or removal failed
- The Play Store wizard now reports failed backup restores and failed environment settings

**Documentation**
- Corrected the README on version pinning, Node deployment, requirements, the release flow and install size
- Updated the contributor guide and removed references to deleted tests

---

## [4.84.0] - 2026-11-04

**PR:** #1045  

**New features**
- Figma: pixel comparison can list flat color areas that exist on one side only, which catches leftover or missing pieces hidden under text noise
- Figma: pixel comparison can pair text rows by height and report shifted, extra or missing lines
- Figma: property comparison checks each box's position first and skips the OS status bar, home indicator and keyboard automatically
- Figma: check downloaded SVGs for parts the app renderer drops (filters, CSS styles, text, gradient transforms)

**Documentation**
- Figma: rules learned from a real app: copy absolute positions, draw shapes as assets, match every gradient stop, split tokens by use, keep a comparison ledger, check layers hidden in the export, and render under fixed conditions

---

## [4.83.0] - 2026-11-04

**PR:** #1043  

**New features**
- Figma: read any link with just the saved Figma token, no Figma MCP needed. The link can be a file, page, section, screen or a part of a screen, and you get the matching next step
- Figma: list the screens under a link, then fetch the chosen screen with its design image
- Figma: fetch a past design from the file's version history
- Figma: the design-change check now works per screen, so edits to other screens no longer ask you to redo work
- Figma: compare screens that show data by leaving out only mock-data text, photos and named photo placeholders
- Figma: property comparison can skip the OS-drawn status bar and home indicator

**Bug fixes**
- Figma: property comparison no longer reports false problems on text and icons, covered layers, shapes without a fill, pill-shaped corners or very faint shadows

**Documentation**
- Figma: notes that Flutter widget-test renders draw no shadow blur, so check glows and blurs on a simulator or device

---

## [4.82.0] - 2026-11-03

**PR:** #1030  

**New features**
- Store image upload checklist that tracks each console step and never submits for review
- Per-language landing pages with language links and a sitemap, built from store texts and screenshots
- Opening a browser now closes abandoned browsers left by earlier sessions

**Bug fixes**
- Repository creation requests that the API refuses now point to the create-repo command
- Automatic skill bug reports no longer flag an unrelated command long after a failure

**Documentation**
- Skill bug reports are always written in English

---

## [4.81.0] - 2026-11-02

**PR:** #1025  

**New features**
- Harness folders: keep a guide and helper scripts per site or workflow, shown automatically when you open a matching site
- Harness guides also appear for app and desktop commands, matched by app ID or window name
- Figma store images: compose localized store screenshots at exact store sizes
- Figma: save design data and tell when the design changed since the last capture

**Bug fixes**
- Short output no longer hides the work journal, so earlier notes for a site are not missed
- A failed command no longer uses up the daily journal display
- Finding a button now prefers the one inside an open dialog

---

## [4.80.0] - 2026-10-30

**PR:** #1020  

**New features**
- pro-figma can now print the official App Store and Google Play image specs and check a folder of store screenshots, feature graphics and icons against them per language

---

## [4.79.0] - 2026-10-30

**PR:** #1019  

**New features**
- Desktop control now pauses when you start typing, not only when you move the mouse
- pro-launch can scaffold a Flutter render harness with icon fonts already loaded
- Updating warns when several store languages exist but store_locales is not set

**Bug fixes**
- Help output shown next to a successful command is no longer reported as a usage error

**Improvements**
- Removed an unused workflow-copy helper

---

## [4.78.1] - 2026-10-29

**PR:** #1015  

**Bug fixes**
- Hooks on Windows now also fall back to the Python launcher when Store stubs come first in PATH

---

## [4.78.0] - 2026-10-29

**PR:** #1014  

**New features**
- pro-github can now create a new repository for you or your organization

**Bug fixes**
- Skills installed for Cursor and Copilot no longer fail on a missing shared module
- Manual Play Store runs no longer restart an in-progress production review
- Web uploads over 50MB now go through instead of failing
- The "browser not open" hint no longer points to a folder with no browser
- Hooks pick a Python that actually runs, which fixes Windows sessions
- Password SSH works without sshpass installed
- Emulator start failures now show the real cause and log tail
- Downloading binary files (such as zip) through the API no longer crashes

---

## [4.77.4] - 2026-10-29

**PR:** #1013  

**Bug fixes**
- The iOS test build no longer stops in the prepare step when the default-branch version cannot be read, and the "branch is behind the default branch" warning now works on both Android and iOS test builds

---

## [4.77.3] - 2026-10-29

**PR:** #1012  

**Bug fixes**
- Test builds no longer fail in the prepare step on branches that have not merged the default branch yet; the version check now uses the default branch's scripts and falls back to the `version.yml` version if it still cannot run

---

## [4.77.2] - 2026-10-28

**PR:** #1011  

**Bug fixes**
- App test builds now pick the same app version on Android and iOS for the same commit; the Android test build checks closed App Store versions the same way iOS does
- The "version adjusted" reason now stays on the progress, success and failure comments (and the issue comment) instead of disappearing from the final comment

**Improvements**
- Test build comments warn when the branch's version is behind the default branch, with a suggestion to merge it
- Android-only repos can use the App Store lookup too, with no extra key-restore step in the workflow

**Documentation**
- Test build trigger guide (English and Korean) describes the shared version decision and the stale branch warning

---

## [4.77.1] - 2026-10-28

**PR:** #1004  

**Bug fixes**
- Desktop control on macOS 27 now finds the front app again, so clicks and key presses are no longer refused with "app is not in front"

---

## [4.77.0] - 2026-10-26

**PR:** #1001  

**New features**
- Automatic bug reports now watch every projectops skill, not just launch and GitHub
- A tool answering that it lacks a feature is reported as a feature request
- Reports include the full failed result, the steps around it and the environment, so they can be reproduced from the issue alone

---

## [4.76.0] - 2026-10-26

**PR:** #998  

**New features**
- projectops tool trouble is now reported automatically: when a projectops command fails and the agent works around it, repeats the same argument error, fails the same way three times, or a projectops script crashes, a background report files a GitHub issue with personal data removed and a short notice appears (at most 3 per session, can be turned off)

---

## [4.75.2] - 2026-10-24

**PR:** #996  

**Documentation**
- OAuth login wizard: the step count now reads 9–10 instead of 7–10, in the wizard page and in the English and Korean guides. Choosing one provider gives 9 steps and both give 10.
- OAuth wizard guide: says which Kakao console steps were run end to end and which come from the console's own notices, and explains the iOS simulator "use kakao.com to sign in" sheet.
- The wizard was walked step by step in English and Korean for Kakao only, Google only and both; the English screens contain no Korean text and the Korean screens are translated.

---

## [4.75.1] - 2026-10-24

**PR:** #995  

**Documentation**
- OAuth login wizard (Kakao step) now matches the current Kakao Developers console, checked end to end with a real Kakao app and a real Kakao login on iOS:

---

## [4.75.0] - 2026-10-23

**PR:** #993  

**New features**
- New extras skill `pro-skill-bug`: when a projectops skill misbehaves in any repository, the agent reports it from that session. It gathers the commands, tool results, flow, logs and screenshots from the transcript, strips secrets and personal data, files an issue on Cassiiopeia/projectops (or comments on an open one about the same symptom) without asking, and goes back to the task.

**Bug fixes**
- pro-launch web: popups are no longer blocked when a site opens them after a server response (the browser now starts with popup blocking off; a browser started before this warns on `web open`).
- pro-launch web: windows opened by your tab show up as `new_tabs` in the result, including ones that open a few seconds after a click (on the next command). Switch to one with `web tab use --target <id> --name popup`.
- pro-launch web: a session without a tab name stays on the tab it used last instead of jumping to a popup.

**Other**
- The repository keeps only five guard checks (skill list, option schema, skill descriptions, Korean line budget, workflow permissions) instead of about 250 test files, and CI runs only those plus a CLI smoke run.

---

## [4.74.1] - 2026-10-22

**PR:** #990  

**Other**
- The language wiring test accepts Windows line endings, so the release CI passes on Windows again

---

## [4.74.0] - 2026-10-22

**PR:** #989  

**New features**
- Desktop control now works on macOS as well as Windows
- macOS notifications and system dialogs can be read and answered
- Apple Account sign-in codes can be approved and entered with your OK
- Breaking-change notices now show in English by default, Korean on request

**Bug fixes**
- Self-hosted deploys can be switched on or off with one repo variable
- Creating the development branch no longer hangs on a login prompt
- Copilot and Cursor home installs no longer copy maintainer-only files

**Documentation**
- Remaining guides and discussion templates are now in English
- Deprecated deploy notice now points to the SSH + Docker guide

**Other**
- macOS system files are no longer tracked

---

## [4.73.0] - 2026-10-22

**PR:** #986  

**New features**
- New `pro-desktop-control` skill: the agent can drive installer wizards, OS dialogs and desktop apps on your screen (Windows for now)
- `pro-launch` gains `desktop` commands: list windows, read buttons and fields by number, press, type, send keys, capture and wait
- Buttons are pressed through the OS accessibility layer, so your mouse cursor usually stays where it is
- Only one session at a time can use your keyboard and mouse, and work pauses if you move the mouse
- Install, agree, delete and save buttons, risky key combos and blind clicks wait for your approval
- Password fields accept only saved credentials or environment variables, never plain text

**Other**
- Optional end-to-end test for the desktop commands that runs on a Windows PC when you opt in

---

## [4.72.0] - 2026-10-22

**PR:** #984  

**New features**
- GitHub Copilot support: skills install to `~/.copilot/skills` for VS Code, the Copilot CLI and JetBrains, and the skill CLIs run from the installed copy
- `--create-development-branch` creates and pushes the development branch in non-interactive `--force` runs
- OAuth login wizard for Flutter (Kakao and Google): native config, secrets and CI/CD guidance
- HTML wizards open in English with a Korean toggle
- iOS workflows use the newest Xcode on the runner by default, with a hint when the SDK is too old
- Flutter CI warns when the Flutter or Java version differs from the repository
- Firebase config files are restored from secrets in the Android and iOS workflows

**Bug fixes**
- Signing passwords are no longer printed to the Play Store and Firebase workflow logs
- The self-hosted deploy no longer runs on push until it is configured; doctor flags auto-triggered workflows that still have example values
- Android workflows no longer overwrite `google-services.json` with an empty file
- Clear error messages when `ExportOptions.plist` or the iOS Fastfile is missing
- Firebase wizard copy buttons work again

**Improvements**
- Skills, skill tool output, workflow logs and script output are English by default
- Workflow PR and issue comments follow the repository language (`language` in `version.yml`)
- The README version section and deploy PR release notes follow the repository language
- A CI check keeps Korean from creeping back into English surfaces

**Documentation**
- OAuth wizard guide in English and Korean
- Guides use the new English workflow step names

---

## [4.71.3] - 2026-10-22

**PR:** #983  

**버그 수정**
- 이모지와 태그가 여러 개 붙은 이슈 제목에서 커밋 메시지에 태그가 남던 문제 해결

---

## [4.71.2] - 2026-10-21

**PR:** #981  

**문서**
- 한국어 README와 문서의 데모 영상을 최신 화면으로 교체

---

## [4.71.1] - 2026-10-21

**PR:** #980  

**Bug fixes**
- Closing an issue no longer warns that the report is missing after you post one

---

## [4.71.0] - 2026-10-21

**PR:** #979  

**New features**
- Release notes are now written in the repo's language, the same one the release workflow uses
- The deploy skill shows your store languages and any fixed "What's New" text before you approve
- Commit messages follow the repo's language when you haven't set your own

**Improvements**
- Cleaner code comments and clearer names in the GitHub, deploy and worktree tools

---

## [4.70.1] - 2026-10-21

**PR:** #978  

**버그 수정**
- 영어 화면에서 배포 환경값 설명이 한국어로 나오던 문제 해결

**문서**
- 문서 사이트 기본 언어를 영어로 바꾸고 한국어는 /ko/ 로 분리
- 예전 문서 주소로 들어와도 새 주소로 자동 이동
- 한국어로만 있던 안내 11편을 영어로 제공
- README 데모 영상을 읽는 언어에 맞춰 영어·한국어로 제공
- 각 언어 README가 같은 언어의 문서로 연결

---

## [4.70.0] - 2026-10-21

**PR:** #975  

**새 기능**
- 이슈를 만들면 로컬 문서 이름이 실제 이슈 번호로 바뀌고 브랜치명·커밋 틀이 함께 나온다
- 증적 이미지가 릴리스 첨부 한도(1000개)에 차면 다음 증적 릴리스로 자동으로 넘어간다
- GitHub Actions 실행을 취소하고, 여러 실행을 한 번에 기다릴 수 있다
- 앱 화면에서 뒤로가기와 화면이 멈출 때까지 기다리기를 지원한다
- 디자인 요청서를 이슈로 올릴 때 이미지 경로를 업로드 주소로 자동으로 바꾼다
- 웹 스크립트가 브라우저 메모리 상한을 넘으면 컴퓨터가 멈추기 전에 중단한다

**버그 수정**
- 이슈 완료 처리에서 상태 외 라벨이 함께 지워지던 문제
- 배포 상태 확인이 이미 실패한 릴리스 실행을 찾지 못하던 문제
- 대기열이 밀린 것을 워크플로 없음으로 보고 PR 을 닫으라고 권하던 문제
- 앱 심사 레포에서 사용자 승인 없이 배포 PR 이 만들어지던 문제
- 메모리 위험에서 기기를 사용자 확인 없이 켤 수 있던 문제
- 같은 레포의 다른 세션 실행 폴더에 캡처가 저장되던 문제
- 실패한 기기 조작이 "완료"로 요약되던 문제
- 이미 삭제를 스테이징한 파일이나 추적하지 않는 경로가 섞이면 커밋이 실패하던 문제
- 산출물 경로에 이슈 번호가 두 번 붙던 문제
- 웹 로그인 대기 중에 브라우저가 멈춤으로 끊기던 문제

**개선**
- 배포 PR 이 머지되면 보고서와 이슈 완료 처리로 이어지도록 안내
- 커밋할 것이 없거나 이미 열린 배포 PR 이 있으면 원인을 바로 알려 준다
- 긴 API 응답을 잘라도 올바른 JSON 으로 돌려주고, 레포 설정을 바꾸는 쓰기는 막는다
- 인자 순서·옵션 이름을 헷갈려도 올바른 사용법을 바로 안내한다
- 원격 서버 접속 전에 프로젝트 설정 파일에서 대상 서버를 먼저 찾는다
- 워크트리 정리 시 스스로 복사한 로컬 파일 때문에 막히지 않는다
- 코드 점검에서 마법사 임시 폴더와 남의 레포 사본을 뺀다

**문서**
- 완료 처리·커밋 전 동기화 순서·zsh 명령 사용법·이슈 이미지 첨부 안내를 공통 규칙에 정리

---

## [4.69.3] - 2026-10-21

**PR:** #968  

**기타**
- 기기 관리 코드의 설명 주석 정리

---

## [4.69.2] - 2026-10-21

**PR:** #967  

**버그 수정**
- iOS 시뮬레이터 메모리를 실제보다 훨씬 작게 재던 문제 해결

**개선**
- 메모리가 빠듯한 컴퓨터에서도 기기 한 대 수용량은 잴 수 있게 함

---

## [4.69.1] - 2026-10-21

**PR:** #966  

**버그 수정**
- macOS 에서 메모리가 위험하다고 잘못 판단해 기기를 전혀 켜지 못하던 문제 해결

**개선**
- 이미 켜진 기기의 실제 사용량으로 수용량을 재서 새 기기를 켜지 않고도 측정

---

## [4.69.0] - 2026-10-21

**PR:** #965  

**새 기능**
- 컴퓨터가 시뮬레이터·에뮬레이터를 몇 대까지 감당하는지 재서 설정에 자동 반영
- 메모리 여유를 보고 기기를 켜서 여러 작업이 함께 멈추는 일을 줄임
- 여러 작업이 동시에 기기를 켜지 않게 한 번에 하나씩 켬
- Windows 에서도 메모리 상태를 읽어 판단

**기타**
- 테스트를 핵심만 남겨 정리

---

## [4.68.0] - 2026-10-20

**PR:** #962  

**새 기능**
- 로그인된 Android 기기를 같은 상태로 한 대 더 만들기

**버그 수정**
- 꺼진 기기를 반납하지 못하던 문제 해결

---

## [4.67.0] - 2026-10-20

**PR:** #961  

**새 기능**
- 로그인된 브라우저 프로필을 여러 프로젝트에서 다시 사용
- 필요한 로그인이 기록된 브라우저 프로필을 골라 열기
- 세션이 끝나면 그 세션이 연 브라우저를 자동으로 닫기

**버그 수정**
- 브라우저를 닫을 때 방금 한 로그인이 사라지던 문제 해결

---

## [4.66.0] - 2026-10-20

**PR:** #960  

**새 기능**
- 기한이 지난 임시 기기를 정리하고 버려진 기기를 끄는 정리 명령
- 로그인된 iOS 기기를 복제해 같은 상태로 한 대 더 쓰기
- 같은 로그인이 필요한 기기 두 대를 요청하면 자동으로 복제

**버그 수정**
- 메모리 부족으로 멈춘 에뮬레이터를 오래 기다리지 않고 바로 알림
- 디스크가 넉넉한데도 부족하다고 판단하던 문제 해결

---

## [4.65.0] - 2026-10-20

**PR:** #958  

**새 기능**
- 로그인·테스트 데이터를 기기에 기록해 지우지 않게 보호
- 필요한 로그인이 된 기기를 골라 빌릴 수 있음
- 빈 기기가 없을 때만 새 기기를 만들고 기한 뒤 정리 대상으로 표시
- 새 폰 테스트와 두 대 동시 테스트 지원
- 기기를 직접 만들고 지우는 명령을 막아 기기가 쌓이지 않게 함

---

## [4.64.0] - 2026-10-20

**PR:** #957  

**새 기능**
- pro-launch 기기를 조건으로 빌리고 반납하는 `device acquire` · `device release` · `device shutdown` 추가 — 켜져 있는 빈 기기를 먼저 쓰고, 이 빌림이 켠 기기는 반납할 때 끈다
- 기기 소유가 세션과 agent 프로세스에 묶여, 세션이 죽으면 바로 풀리고 살아 있어도 30분 안 쓰면 풀린다
- 다른 세션이 쓰는 기기를 누르거나 설치하는 등 바꾸는 조작은 거부하고, 화면 캡처·구조 읽기는 경고만 붙인다
- Claude Code 세션이 끝나면 그 세션이 빌린 기기를 자동으로 반납한다
- 사람이 직접 띄운 기기(기록 없음)는 가져가지 않고, 메모리가 위험 수준이면 새 기기를 켜기 전에 사용자에게 묻는다

**문서**
- pro-launch · pro-agent-test · pro-design-brief · pro-figma 흐름을 "빌리기로 시작, 반납으로 끝"으로 정리

---

## [4.63.1] - 2026-10-18

**PR:** #952  

**버그 수정**
- `sync-base`가 충돌이 아닌 병합 실패(커밋 작성자 미설정 등)를 `merge_failed`로 구분해 알림
- CI 러너처럼 git 작성자 설정이 없는 환경에서도 `sync-base` 테스트가 통과하도록 수정

---

## [4.63.0] - 2026-10-18

**PR:** #951  

**새 기능**
- 모든 스킬 CLI가 쓰는 고정 진입점 `projectops_cli.py`와 옛 버전 실행 경고(`newer_installed`) 추가
- GitHub Actions 워크플로우 실행·재실행·대기·목록(`actions dispatch/rerun/wait/runs`)과 이 레포 경로만 받는 `api` 통과 명령 추가
- 이슈 완료 처리를 한 번에 하는 `finish-issue`, 커밋을 한 번에 하는 `commit_cli commit` 추가
- 배포 보조: `deploy-status --wait`, 막힌 대기를 알리는 `stuck` 판정, 배포 전 base 병합 `sync-base`, 릴리스할 커밋이 없을 때 거절하는 `nothing_to_release`
- worktree 생성 시 분기할 기준을 정하는 `--base`와 로컬 파일 복사·안전 제거(`worktree_cli.py create/copy/remove`)
- 기기 글자 크기를 바꾸고 되돌리는 `device text-size`
- 모든 CLI에 `--brief`, `--field` 출력 옵션과 `bad_args`의 사용법·비슷한 명령 안내

**버그 수정**
- 한글 브랜치명이 글자 중간에서 잘려 PR 생성이 422로 실패하던 문제 수정 (`git branch --show-current` 사용, `create-pr`이 head 브랜치를 먼저 점검)
- `get-output-path`가 프로젝트 밖에서 `git_not_found`로 실패하고 `--issue`, `--root`를 못 받던 문제 수정
- macOS/Linux에서 worktree 생성이 "브랜치명이 제공되지 않았습니다"로 실패하던 문제 수정
- ssh 실패에서 원격 명령 종료 코드와 접속 실패를 구분하고, 비밀번호를 명령줄로 넘기라던 안내 제거
- `add-comment`가 5xx 뒤 중복되거나 유실되던 문제를 줄이고, 멱등 호출의 일시 오류를 자동 재시도
- figma `diff`가 크기가 다른 렌더를 조용히 늘여 가짜 차이를 내던 문제를 `size_mismatch`로 알림

**개선**
- `joblog --grep` 정규식 지원, `--out` 저장, 만료된 로그는 `log_expired`
- 응답 맨 앞에 `ok`, `code`, `summary`, `next`를 고정
- pro-agent-test에 iOS 환경 조건 표와 결함 게시 전 재확인 게이트 추가

**문서**
- 하네스 공통 패턴 24개 정리(`docs/HARNESS-PATTERNS.md`), 출력 키 표 추가
- pro-design-brief 충실도 사다리·아이콘 폰트 함정, pro-oss-consult 수집 키 안내 보강

---

## [4.62.0] - 2026-10-18

**PR:** #937  

**개선**
- 입력기를 바꾸는 도중 작업이 중단되어도 원래 키보드로 되돌릴 수 있게 되었습니다.

---

## [4.61.1] - 2026-10-18

**PR:** #936  

**버그 수정**
- 리눅스에서 남은 브라우저를 찾지 못하던 문제를 해결했습니다.

---

## [4.61.0] - 2026-10-18

**PR:** #935  

**새 기능**
- 에뮬레이터·시뮬레이터를 창 없이(또는 작은 창으로) 띄우고 재부팅할 수 있습니다.
- 앱 설치, 화면 대기, 화면 녹화, 연속 캡처를 한 도구에서 할 수 있습니다.
- 다른 작업이 쓰는 기기를 표시해 서로 충돌하지 않게 합니다.
- 기기 언어와 다크 모드를 바꾸고 되돌릴 수 있습니다.
- 웹 요청 확인, 안쪽 스크롤 화면 조각 캡처, 키 입력, 비밀값 저장을 지원합니다.
- 사용 중인 용량을 보고 정리하는 점검 기능이 추가되었습니다.

**버그 수정**
- 앱을 띄웠는데 다른 화면이 앞에 있거나 곧바로 종료되어도 성공으로 보이던 문제를 해결했습니다.
- 한국어 키보드에서 영문 입력이 자모로 바뀌어도 성공으로 보이던 문제를 해결했습니다.
- 남은 브라우저가 쌓여 일반 브라우저가 열리지 않던 문제를 해결했습니다.
- 응답 없는 브라우저에서 명령이 오래 멈추던 문제를 해결했습니다.
- 윈도우 서버 출력이 깨지던 문제를 해결했습니다.
- 오래된 버전이 계속 실행되던 문제를 해결했습니다.

**개선**
- 화면 요소를 이름으로 찾는 정확도가 높아졌습니다.
- 잘못 입력한 옵션과 단위에 대한 안내가 더 분명해졌습니다.
- 자주 겪는 문제의 해결 안내 19건이 추가되었습니다.

---

## [4.60.1] - 2026-10-18

**PR:** #919  

**개선**
- pro-launch 의 실패 응답과 `doctor` 결과에 실행 중인 projectops 버전(`plugin_version`)을 함께 보여 줍니다. 문서와 스크립트 버전이 어긋났는지 바로 알 수 있습니다.
- `session-check` 가 pro-launch 를 거치지 않고 직접 돌린 Maestro 실행 수를 알려 주고, 알아낸 방법을 `learn` 으로 남기라고 안내합니다. Maestro 기록은 폴더 이름과 시각만 보고 내용은 읽지 않습니다.

---

## [4.60.0] - 2026-10-17

**PR:** #918  

**새 기능**
- `version.yml` 의 개발(릴리스 소스) 브랜치 키를 `development_branch` 로 정했습니다. 옛 이름 `deploy_branch` 도 같은 값으로 함께 기록하고, 둘 중 있는 것을 읽으므로 기존 레포는 그대로 동작합니다.
- extras 스킬 `pro-architecture-consult` 의 이름이 `pro-code-consult` 로 바뀌었습니다. 옛 이름으로 저장한 개인 설정도 계속 읽습니다.

**버그 수정**
- 업데이트를 다시 돌릴 때마다 `version.yml` 에 `store_locales_ios`·`store_locales_play` 키가 한 줄씩 늘던 문제를 고쳤습니다.
- `--mode version` 이 저장된 `ai_summary`·`intent` 값을 바꾸던 문제를 고쳤습니다.
- Windows 에서 브라우저 생존 확인이 그 프로세스를 종료시키던 문제를 고쳤습니다.
- 이슈 도우미 워크플로의 GitHub 호출에 시간 제한이 없어 멈출 수 있던 문제를 고쳤습니다.
- Flutter 마법사에서 직접 추가한 텍스트 파일(.env·.json 등) Secret 이 Base64 로 저장되던 판정 오류를 고쳤습니다. 이제 원문으로 저장되고 화면 안내도 그에 맞게 나옵니다. 기존에 Base64 로 디코딩하던 워크플로가 있다면 같은 Secret 을 다시 올릴 때 디코딩 방식을 확인하세요.
- `doctor` 가 주석에서 이름만 언급한 워크플로에 권한 누락 경고를 내던 오탐을 고쳤습니다.
- pi 설정 파일이 깨져 있으면 덮어쓰지 않고 알려 줍니다.

**개선**
- `.github/scripts` 의 GitHub 호출을 공통 모듈 `github_api.py` 하나로 모았습니다(업데이트 시 함께 설치됩니다).
- 큰 스킬 CLI 와 Flutter 마법사를 기능별 파일로 나눴습니다. 명령과 출력은 그대로입니다.
- 감사 스킬이 템플릿 원본 레포의 `.github` 를 감사 범위에 넣고, 잘못 판정하던 7가지를 고쳤습니다.

---

## [4.59.1] - 2026-10-17

**PR:** #917  

**버그 수정**
- 계정 정보를 통째로 바꿀 때 저장한 로그인 선택이 사라지던 문제 수정
- 잘못된 명령 조합을 조용히 무시하지 않고 알려 줌

**개선**
- 코드 점검 기능 이름을 더 알기 쉽게 바꾸고 감지 오류를 고침
- 아키텍처 재점검 결과와 점검 규칙을 정리

---

## [4.59.0] - 2026-10-17

**PR:** #908  

**개선**
- 로그인 기능에서도 저장한 기기 신뢰·로그인 유지 선택을 적용
- 폰 승인 2단계 인증을 화면이 넘어갈 때까지 기다린 뒤 이어서 진행

---

## [4.58.0] - 2026-10-17

**PR:** #907  

**새 기능**
- `web script`: 열려 있는 브라우저에서 Playwright 코드 조각을 바로 실행하고, 결과를 JSON으로 돌려줍니다. 정해진 동작에 없는 일을 처리할 때 씁니다. 시간 상한을 넘기면 실행을 끊고, 저장된 비밀값은 출력에서 가립니다.
- 웹 동작 `web wait`(조건 대기), `web scroll`, `web upload`, `web tab`(세션별 탭 소유), `web login`(입력 → 사용자 인계 → 재개)을 추가했습니다.
- 클릭·입력·찾기 동작에 `--frame` 옵션이 생겨 iframe 안에서도 쓸 수 있습니다.
- `app flow`: 프로젝트의 Maestro flow를 실행하고, 명령별 결과와 캡처를 돌려줍니다.
- `doctor --resources`로 호스트 메모리 압박과 켜진 기기를 보여 줍니다. `session-check`와 `learn --detail`도 추가했습니다.

**개선**
- 고정 머리글이나 오버레이가 버튼을 덮으면 스크롤해서 다시 누르고, 무엇이 덮었는지 알려 줍니다(`--dom-click` 대안).
- 브라우저가 멈추거나 죽으면 `web open`이 스스로 정리하고 다시 띄웁니다. 다른 동작은 오래 기다리지 않고 `browser_hung`을 바로 알립니다.
- `bad_args`에 비슷한 이름 제안(`did_you_mean`)과 그 동작의 옵션 목록을 싣습니다.
- 레포 밖에서 실행해도 최근에 쓴 레포를 찾아 씁니다.
- 메모리가 위험 수준이면 기기를 새로 띄우라고 안내하지 않고, 먼저 사용자에게 묻도록 했습니다.

**버그 수정**
- 셀렉터나 설명에 `password` 같은 낱말만 있어도 비밀값으로 막던 문제를 고쳤습니다. 이제 실제 값만 막습니다.
- `learn`이 긴 내용을 말없이 자르던 문제를 고쳤습니다. 이제 거절하고, 긴 내용은 노트로 남기도록 안내합니다.

---

## [4.57.0] - 2026-10-17

**PR:** #906  

**새 기능**
- 로그인 중 기기 신뢰 화면을 한 번 고르면 다음부터 알아서 처리
- 로그인 상태 유지·패스키 권유 화면도 저장한 선택대로 처리
- 계정별 또는 모든 사이트 기준으로 선택을 저장하고 바꿀 수 있음
- 원격으로 쓸 때 2단계 인증 안내를 대화로 전달

---

## [4.56.1] - 2026-10-17

**PR:** #903  

**버그 수정**
- Android 에서 화면에 초점 창이 없을 때(재부팅 직후·화면 꺼짐·잠금) 화면 구조 읽기가 실패하던 문제를 고쳤습니다. 화면을 깨운 뒤 세 번까지 다시 읽고, 그래도 안 되면 `no_focused_window` 로 원인을 알려 줍니다.

**문서**
- pro-launch 코드 주석·문서·트러블슈팅 항목에 적힌 이슈 번호를 실제 번호로 바로잡았습니다.
- 트러블슈팅 항목을 27건으로 늘렸습니다(초점 창 없음, 에뮬레이터 시스템 재시작 반복의 실측 해결법).

---

## [4.56.0] - 2026-10-17

**PR:** #902  

**새 기능**
- iOS 시뮬레이터용 상주 Maestro 세션 `app session start·stop·status`가 생겼습니다. 세션을 켜 두면 `app tree`가 약 12초에서 0.6초로, `app tap`이 약 17초에서 1초로 빨라집니다. 세션을 쓸 수 없으면 기존 방식으로 자동으로 돌아갑니다.
- 웹에서 선택자를 추측해 실패하면 화면의 후보 목록(`candidates`)을 함께 돌려줍니다. 바로 `--ref`로 다시 누르면 됩니다.

**개선**
- 웹 대상 요소 기본 대기가 10초에서 4초로 줄었습니다. 숨겨지거나 가려진 요소는 `element_not_actionable`로 알립니다.
- Android 화면 읽기에 시간 제한과 재시도를 넣고, 기기 상태 문제를 `android_system_not_ready` 등으로 구분해 알립니다.
- iOS 글자 입력 값이 Maestro 기록 파일에 평문으로 남지 않게 했습니다.
- 공식 트러블슈팅 항목을 26건으로 늘렸습니다.

---

## [4.55.0] - 2026-10-17

**PR:** #900  

**새 기능**
- pro-launch에 공식 트러블슈팅 지식창고가 생겼습니다. 실패 응답에 알려진 해결법(`known_fix`)이 함께 실리고, `kb search·show·list·propose`로 찾아볼 수 있습니다. 세션 기록 분석에서 나온 항목 23건이 들어 있습니다.
- 웹 조작이 늘었습니다: `web inspect`(입력칸·버튼·체크박스·select 상태 읽기), `web text --grep`, `web select·check·press·hover·dialog·download`.
- 앱 조작이 늘었습니다: `app terminate·relaunch·location·permission·push·openurl`, iOS `app type`, 여러 단계를 Maestro 한 번으로 도는 `app run --steps`.
- 모든 명령에 `--brief`·`--fields`가 생겨 응답을 줄여 받아도 `next`와 해결 힌트가 남습니다.
- 플러그인 버전이 바뀌어도 쓸 수 있는 고정 진입점 `~/.projectops/bin/launch_cli.py`가 생겼습니다.

**개선**
- 비활성 요소를 누르거나 입력하면 10초를 기다리지 않고 바로 `element_disabled`로 알립니다.
- `web <동작> --help`가 그 동작에 쓰는 옵션만 보여 주고, 맞지 않는 옵션은 거절합니다.
- 렌더 실패 시 첫 컴파일 오류 줄을 `first_error`로 따로 알려 주고, 렌더 레시피의 import 누락을 보강했습니다.

---

## [4.54.0] - 2026-10-16

**PR:** #875  

**새 기능**
- 아키텍처 점검이 Go, Rust, Swift 등 읽지 못하는 언어를 알려 줍니다
- 예외를 다른 예외로 바꿔 던질 때 원래 예외가 사라지는지 단서를 줍니다

**버그 수정**
- 문자열 안 다른 언어 코드가 이름 문제로 잘못 잡히던 문제 해결
- API 예시 속 주소가 하드코딩으로 잘못 잡히던 문제 해결
- 도메인 사건 설명 주석이 작업 경위로 잘못 분류되던 문제 해결
- 여러 줄로 주석 처리된 코드를 놓치던 문제 해결

---

## [4.53.0] - 2026-10-16

**PR:** #874  

**새 기능**
- 했던 작업을 기록해 두고 다음에 이어서 할 수 있어요
- 같은 화면을 다시 열면 지난 작업 기록이 자동으로 보여요
- 작업을 마치면 기록해 둘지 먼저 물어봐요

---

## [4.52.1] - 2026-10-16

**PR:** #872  

**버그 수정**
- 사내망의 자체서명 HTTPS 서버에서 브라우저 실행이 막히던 문제 해결
- 윈도우 한글 환경에서 브라우저 실행 중 오류가 나던 문제 해결
- 인증서 오류 시 해결 방법을 안내하도록 개선

---

## [4.52.0] - 2026-10-16

**PR:** #870  

**개선**
- 아키텍처 점검에서 소유한 코드가 생성물로 잘못 빠지던 문제 해결
- 문서 예시 주소와 이름 규칙의 잘못된 지적 대폭 감소
- 모듈 간 저장소 사용을 위반 후보와 정상 구조로 구분
- 무시 대상 파일을 git 규칙 그대로 제외
- 오류 처리·린트 끄기 판정의 오탐 감소
- 점검 결과를 믿기 전 확인할 판단 기준 문서화

---

## [4.51.0] - 2026-10-15

**PR:** #869  

**New Features**
- `pro-architecture-consult`가 레포가 소유한 코드만 셉니다. CI·에이전트 도구 설치물, 생성물, 외부 라이브러리는 빼고, 뺀 수와 이유를 함께 보여 줍니다. 테스트 코드는 따로 셉니다.
- 점검 결과가 위험한 것부터 나옵니다. 읽는 순서, 파일별 집계, 판단 단서(바꾸면 계약이 깨지는 이름, 실패를 결과에 담는 정상 패턴 등)를 함께 줍니다.
- 새 검사: 다시 던지지 않는 catch, 공통 컴포넌트를 두고 직접 쓰는 곳, 같은 값 상수 중복, 긴 함수, 주석 처리된 코드, 파일 전체 린트 끄기, 하드코딩 URL, 운영 코드에 섞인 테스트 코드, 다른 모듈 저장소 직접 사용.
- 특정 폴더·범주만 보는 옵션을 추가했습니다 (`--only`, `--category`, `--all`).

**Bug Fixes**
- Java 주입 필드에서 변수명 대신 타입명을 잡던 문제, 의존 분석 줄 번호가 한 줄 어긋나던 문제를 고쳤습니다.
- svg와 png처럼 형식만 다른 같은 이름 파일을 낡은 사본으로 잘못 잡지 않습니다.
- 규칙 문서의 경로 검사가 상위 폴더와 경로 끝 일치까지 찾고, MIME 타입·gitignore 대상은 없는 경로로 잡지 않습니다.
- 보고서 경로를 받는 명령이 대상 레포에 빈 폴더를 만들지 않습니다.

**Documentation**
- 결과 해석 문서에 항목별 판단 기준과 CLI가 보지 못해 직접 확인해야 할 항목을 정리했습니다.

---

## [4.50.0] - 2026-10-15

**PR:** #868  

**새 기능**
- AI가 짠 코드를 내 규칙대로 점검·정리하는 선택 스킬 추가
- 변경분마다 낡은 주석·중복 코드를 바로 알려 줌
- 기존 위반은 묶어 두고 새 위반만 막는 규칙 테스트 제공

**버그 수정**
- Windows·macOS에서 CI 테스트가 실패하던 문제 해결
- 점검 결과의 잘못된 모듈 순환 경고 수정

**개선**
- 코드 주석을 지금 동작 기준으로 정리

---

## [4.49.0] - 2026-10-13

**PR:** #865  

**새 기능**
- 모든 스킬에서 내 언어·말투·규칙을 설정할 수 있습니다
- 레포별로 다른 개인 설정을 줄 수 있습니다
- 커밋 메시지 형식을 프리셋이나 내 템플릿으로 고를 수 있습니다
- 처음 쓰는 분은 Conventional Commits 형식이 기본입니다
- 개인 인프라 스킬을 별도 확장 플러그인으로 분리했습니다

**버그 수정**
- 팀 커밋 형식이 이슈 안내와 커밋 제안에서 달라지던 문제 해결
- 하위 폴더에서 커밋할 때 팀 형식을 못 읽던 문제 해결
- SSH 스킬 도움말이 추가 설치 없이도 열립니다

**개선**
- 스킬 설명이 짧은 영어로 바뀌어 더 정확히 호출됩니다
- 다른 스킬이 특정 커밋 방식을 강요하지 않습니다
- 잘못된 명령에 이유가 담긴 오류를 돌려줍니다

**문서**
- README를 자동화와 스킬이 이어지는 구성으로 새로 썼습니다
- 확장 플러그인 설치와 개인 설정 방법을 안내합니다

---

## [4.48.1] - 2026-10-12

**PR:** #861  

**버그 수정**
- 설치된 Chrome으로 웹 화면을 열 때 간헐적으로 실패하던 문제 해결
- 주소 이동 직후 페이지 제목을 읽다가 오류가 나던 문제 해결

**개선**
- 앱·웹·서버 조작 기능의 내부 구조를 정리해 기여와 확장이 쉬워졌습니다

---

## [4.48.0] - 2026-10-12

**PR:** #858  

**개선**
- 인터넷이 제한된 사내망에서도 설치된 Chrome·Edge로 웹 화면을 확인할 수 있습니다.
- 브라우저를 자동으로 판단해 준비 과정이 더 간단해졌습니다.

**버그 수정**
- Windows에서 브라우저를 닫거나 다시 열 때 오류가 발생하던 문제 해결

---

## [4.47.0] - 2026-10-10

**PR:** #856  

**New features**
- 쌓인 기록이 없던 pro-note와 스크립트 없는 pro-build를 삭제하고 그 기록을 읽던 note_hits와 notes.py를 걷어내며, pro-figma-verify를 pro-figma로 이름을 바꾸고 CLI와 산출물 id와 참조를 맞춰 스킬을 15개로 정리

**Other**
- finalize release v4.46.0 and update release docs (PR )

---

## [4.46.0] - 2026-10-10

**PR:** #855  

**New features**
- 쌓인 기록이 없던 pro-note와 스크립트 없는 pro-build를 삭제하고 그 기록을 읽던 note_hits와 notes.py를 걷어내며, pro-figma-verify를 pro-figma로 이름을 바꾸고 CLI와 산출물 id와 참조를 맞춰 스킬을 15개로 정리

---

## [4.45.1] - 2026-10-10

**PR:** #852  

**버그 수정**
- 대화형 설치에서 PR 변경 요약을 골라도 설치되지 않던 문제 해결
- 모바일 앱 레포를 버전만 갱신할 때 서버 배포 설정이 남던 문제 해결
- 묻지 않은 개발 브랜치와 프로젝트 성격이 임의로 기록되던 문제 해결
- 여러 줄로 적은 프로젝트 타입과 릴리스 노트 설정을 워크플로가 잘못 읽던 문제 해결

**개선**
- 대화형과 비대화형 설치가 같은 규칙으로 옵션을 정합니다

---

## [4.45.0] - 2026-10-10

**PR:** #850  

**New features**
- superpowers와 기능이 겹치는 pro-analyze, pro-plan, pro-implement와 그 전용 규칙 문서를 삭제하고 스킬 수 표기와 참조와 테스트를 17개 기준으로 정리
- 언어 코드 표를 fastlane이 인정하는 App Store 50개와 Play 79개 목록에서 만들고 그 스토어에 없는 코드는 넘기지 않고 건너뛰며 보고하고, Play와 TestFlight 마법사에 언어별 노트와 스토어별 목록 안내를 추가
- App Store와 Play의 언어 구성이 다를 때 store_locales_ios, store_locales_play로 스토어별 목록을 따로 적을 수 있게 하고 없으면 공통 목록을 쓰며 deliver가 App Store에 없는 언어를 새로 활성화하는 것을 막음

---

## [4.44.2] - 2026-10-10

**PR:** #848  

**새 기능**
- 서버 접속 도구가 저장 없이 호스트, 포트, 계정, 비밀번호나 키를 직접 받아 접속할 수 있습니다

**버그 수정**
- 이슈 템플릿에서 빈 이슈 막기 설정이 오타 때문에 무시되던 문제 해결
- 번역이 없는 스토어 언어에 한국어 릴리스 노트가 올라가던 문제 해결

---

## [4.44.1] - 2026-10-10

**PR:** #847  

**New features**
- pro-note get-output-path가 비슷한 기록을 related로 알리고 github_cli, changelog_cli, launch logs의 실패 응답에 관련 기록을 note_hits로 싣되 고유한 핵심어가 맞을 때만 최대 2건
- agent-test 기억에 유사도 공통 모듈, 쓰기 전 중복 합치기, 성적과 낡음 표시, detect와 scenario 응답에 자동 싣기, note show 요약, note tidy를 추가하고 화면 탭을 픽셀 대신 요소와 비율 targets로 저장하며 옛 픽셀은 읽을 때 변환
- --coderabbit 플래그를 추가하고 --help와 --mode options에 플래그·옵션마다 언제 쓰는지, 레포에서 무엇이 바뀌는지, 생략하면 어떻게 되는지, 주의점, 예시와 agent 규칙·레시피·출력 파일을 상세히 담고 빠지면 테스트가 실패하게 함
- worktree_cli recall과 record로 지난번 복사한 로컬 파일 세트를 기억하고 다음에는 새 후보만 판단하며 경로만 저장하고 비밀 내용은 남기지 않음
- 명령 응답에 기억을 자동으로 싣고 검증된 성공은 CLI가 직접 기록하며, 실패 뒤 성공이면 learn_hint로 기록할 순간을 알리고, learn은 다른 레포의 같은 지식을 이 컴퓨터 범위로 합치며 tidy로 흩어진 기억을 정리, 스킬 폴더에서 불릴 때 scripts 가짜 레포에 쓰던 버그 수정, 공통 기억 원칙 문서 추가

**Bug fixes**
- 레포를 알 수 없는 스킬·플러그인 캐시 폴더 판정을 state.py 한 곳으로 일반화해 상태를 _machine에 두고 root_unknown을 알리며, base_dir가 PROJECTOPS_HOME을 우선해 테스트가 실제 홈을 건드리지 않게 하고, docstring 위치 복구, 접속 방법 성적을 access_status.json에 기록
- version.yml을 다시 쓸 때 생성기가 모르는 옵션 블록과 최상위 키를 주석째 되돌려 쓰고 옛 키는 신형으로만 남기며 깨진 블록은 버려 업데이트마다 issue_helper 설정이 초기화되던 문제 해결
- 릴리스 브랜치와 provider는 version.yml을 정본으로 detect-release-context가 판정하고 전역 config 캐시는 읽지 않으며, config 값과 다르면 conflict로 알리고 레포별 기록은 version.yml이 없는 레포에서만 사용

**Improvements**
- version_manager get-option을 추가해 워크플로에 흩어진 semver_auto 정규식 읽기를 한 곳으로 모으고 중첩 키·주석·CRLF를 처리하며 테스트로 고정
- CodeRabbit 기본값이 질문하지 않는 대화형 모드에서만 켜짐이던 것을 constants.js 한 곳의 꺼짐으로 통일하고 저장값이 있는 레포는 그대로 유지

**Other**
- finalize release v4.44.0 and update release docs (PR )
- finalize release v4.43.0 and update release docs (PR )
- finalize release v4.42.0 and update release docs (PR )
- finalize release v4.41.0 and update release docs (PR )

---

## [4.44.0] - 2026-10-10

**PR:** #846  

**New features**
- pro-note get-output-path가 비슷한 기록을 related로 알리고 github_cli, changelog_cli, launch logs의 실패 응답에 관련 기록을 note_hits로 싣되 고유한 핵심어가 맞을 때만 최대 2건

---

## [4.43.0] - 2026-10-10

**PR:** #845  

**New features**
- agent-test 기억에 유사도 공통 모듈, 쓰기 전 중복 합치기, 성적과 낡음 표시, detect와 scenario 응답에 자동 싣기, note show 요약, note tidy를 추가하고 화면 탭을 픽셀 대신 요소와 비율 targets로 저장하며 옛 픽셀은 읽을 때 변환

**Bug fixes**
- 레포를 알 수 없는 스킬·플러그인 캐시 폴더 판정을 state.py 한 곳으로 일반화해 상태를 _machine에 두고 root_unknown을 알리며, base_dir가 PROJECTOPS_HOME을 우선해 테스트가 실제 홈을 건드리지 않게 하고, docstring 위치 복구, 접속 방법 성적을 access_status.json에 기록

**Improvements**
- version_manager get-option을 추가해 워크플로에 흩어진 semver_auto 정규식 읽기를 한 곳으로 모으고 중첩 키·주석·CRLF를 처리하며 테스트로 고정

---

## [4.42.0] - 2026-10-10

**PR:** #844  

**새 기능**
- AI 에이전트가 모든 옵션과 사용 시점을 확인할 수 있도록 `--help`와 `--mode options`가 상세해졌습니다
- CodeRabbit 코드 리뷰 설정을 켜고 끌 수 있는 옵션이 추가되었습니다
- 작업 폴더로 복사한 로컬 파일 목록을 기억해 다음에는 새 파일만 확인합니다

**버그 수정**
- 업데이트할 때 이슈 도우미 설정과 직접 추가한 설정이 초기화되던 문제 해결
- 릴리스 브랜치 판정이 전역 캐시 때문에 어긋나던 문제 해결

**개선**
- CodeRabbit 기본값이 실행 방식과 관계없이 항상 꺼짐으로 통일되었습니다
- 오래된 주석과 중복 기본값을 정리했습니다

---

## [4.41.0] - 2026-10-10

**PR:** #834  

**New features**
- 명령 응답에 기억을 자동으로 싣고 검증된 성공은 CLI가 직접 기록하며, 실패 뒤 성공이면 learn_hint로 기록할 순간을 알리고, learn은 다른 레포의 같은 지식을 이 컴퓨터 범위로 합치며 tidy로 흩어진 기억을 정리, 스킬 폴더에서 불릴 때 scripts 가짜 레포에 쓰던 버그 수정, 공통 기억 원칙 문서 추가
- store_locales 옵션을 켜면 스토어 언어별 릴리스 노트를 준비하고 번역이 없는 언어는 기본 언어 문구로 채우며 키가 없으면 기존 동작을 유지

**Improvements**
- 낡은 주석 정정, ARCHITECTURE에 플래그·옵션·provider·언어·스킬 추가 가이드 연결, help·docs·AI 키 목록·하위 폴더 사본·제외 목록 동기화 테스트, doctor의 vunknown 문구와 브랜치 첫 이슈 번호 추출 수정

**Other**
- 로컬 파서가 놓치는 워크플로 최상위 키 중복을 GitHub처럼 거부하는 회귀 테스트 추가

---

## [4.40.0] - 2026-10-10

**PR:** #831  

**New features**
- push 배포는 프로덕션 승급과 App Store 심사를 타지 않고 수동 실행에서만 올리며, Android 비공개 테스트 승급을 기본으로 켜고 수동 프로덕션 제출 뒤 48시간은 push의 승급을 건너뜀

**Bug fixes**
- 행동 검증에서 나온 판단 공백 보완, 깨진 참조 수정, 배포 시 남의 미커밋이 있으면 stash 없이 fetch와 ff-only 병합, implement의 analyze 자동 호출 제거와 develop 직행 마무리 정의, commit 취소 시 내가 담은 것만 되돌리기, 네이티브 Google 계정 선택 창 처리

---

## [4.39.0] - 2026-10-10

**PR:** #830  

**New features**
- web text·find로 화면을 읽고 번호로 고르며 click이 무엇을 눌렀고 무엇이 바뀌었는지 돌려주고 --expect로 결과를 확인, 관리 콘솔용 --readonly, 떠 있는 브라우저 재사용, doctor의 방치 브라우저 표시

**Improvements**
- 나머지 스킬 13개 SKILL.md를 라우터로 줄이고 템플릿, 체크리스트, 단계 상세를 references로 이동
- pro-agent-test, pro-figma-verify, pro-design-brief를 라우터로 줄이고 좌표 탭 안내를 pro-launch app tap으로 교체
- pro-github 651줄과 pro-changelog-deploy 850줄을 라우터로 줄이고 반복되던 스크립트 찾기 블록을 한 번으로 합치며 상세는 references로 이동
- 모든 스킬이 시작 때 읽는 common-rules를 538줄에서 200줄로 줄이고 상세는 script-invocation, commit-convention, work-start-protocol, sensitive-info 등 주제별 문서로 이동

**Documentation**
- 새 web 동작 추가 가이드에 결과 보고 계약과 읽기 전용 차단 규칙 추가

---

## [4.38.0] - 2026-10-10

**PR:** #827  

**New features**
- app tap/swipe/tree를 화면 요소 기준으로 추가하고 실패 시 locale과 candidates, --shot은 화면이 바뀐 뒤 멈춘 장면과 screen_changed를 반환, 플랫폼 백엔드를 app_input 레지스트리로 분리, SKILL.md를 라우터로 줄이고 references와 기여 가이드 정리
- npm latest는 main 푸시 즉시 배포하고 승격 주기 없이 develop은 올리지 않는 정책을 워크플로우에 dist-tag latest로 명시하고 테스트와 문서에 기록

**Bug fixes**
- 완료 시 status: done 교체 후 close하는 규칙으로 공통 규칙과 스킬 문서를 맞추고 close-issue --reason, get-output-path issue 추가, pro-report에 완료 처리 단계 추가
- 이슈 파일 경로를 get-output-path issue로 받고 커밋 템플릿 타입은 추론 결과를 쓰며 worktree는 pro-init-worktree에 위임
- pro-commit은 건드린 경로만 명시 스테이징하고 pro-implement 로컬 머지 대상을 개발 브랜치로 바꾸며 main이면 차단
- provider 미설정 시 .coderabbit.yaml 있으면 coderabbit 없으면 commit으로 워크플로우와 CLI 통일, 배포 전 main 최신화 단계 추가, 앱 심사 레포는 항상 수동 승인, 종료된 github-ai 정리
- version.yml 머리말과 주석이 키 없음을 patch로 설명하던 것을 실제 동작(켜짐)으로 정정하고 version_code 주석 공백을 version_manager.py와 맞춰 업데이트 diff 제거

**Improvements**
- deploy, publish, intent, 라벨 표기, provider 값 목록을 core/constants.js 한 곳으로 모으고 version.yml 파서의 언어와 라벨 정규식을 목록에서 만들어 세 번째 언어도 읽게 함

**Documentation**
- 사라진 스킬 참조와 gh run list 안내를 현행 명령으로 정리
- Contributor Covenant 2.1을 신고 연락처와 함께 추가하고 README와 CONTRIBUTING에서 연결하며 사용자 프로젝트로는 복사하지 않음
- README와 CONTRIBUTING에 npm latest가 main과 같다는 채널 정책을 명시

---

## [4.37.0] - 2026-10-10

**PR:** #818  

**New features**
- 개발 브랜치 유무와 상관없이 semver_auto가 켜져 있으면 main 직접 push도 커밋 제목으로 major/minor/patch를 정하고 명시적 false일 때만 patch
- 이 저장소 전용 설치기 버그 YAML 양식을 추가하고 버전, OS, 실행 방법, 실행 로그를 필수로 받으며 사용자 레포로는 복사하지 않음
- GitHub 소유가 아닌 서드파티 action 12종을 커밋 SHA와 버전 주석으로 고정하고 태그만 쓰면 실패하는 테스트 추가
- 키가 없으면 신규와 기존 레포 모두 켜진 것으로 보고, 업데이트가 처음 켠 때는 완료 화면에서 경고하며 명시적 false는 그대로 존중
- npx projectops --mode options --json로 모든 플래그와 version.yml 옵션을 출력하고 코드와 대조하는 테스트, 사용자 레포용 AGENT-GUIDE.md, 영문 AGENTS.md와 llms.txt 추가
- 완료 요약과 doctor에 남은 구세대 워크플로우와 git rm 명령을 표시하고, --remove-legacy 플래그와 대화형 확인으로 .bak 무해화 지원

**Bug fixes**
- web open 시 작업 탭 외 about:blank 탭을 닫아 빈 탭 누적을 막고 단위 테스트 추가
- 지운 워크플로우·excluded_workflows·개발 브랜치 없는 레포의 develop 전용 워크플로우는 설치하지 않고 사본을 incoming에 남기며, 예시 기본값은 채우지 않고 갱신 시 고른 env 값을 유지
- version.yml 헤더와 키 주석을 options.language에 맞춰 쓰고, last_updated_by는 git 사용자, 기존 값, template_integrator 순으로 결정
- 삭제 대상 확인 단계를 추가해 SERVER_HOST가 없거나 배포된 Preview가 없으면 SSH 삭제와 삭제 댓글을 건너뜀
- 재시도 pull에 --autostash를 붙여 chmod로 생긴 미스테이징 변경이 있어도 rebase 재시도가 돌게 함
- 릴리스 머지 판정을 파일 이름 대신 version 값 변경으로 바꾸고, 개발 브랜치가 없는 main 직행 레포는 semver_auto에 따라 push 구간 커밋으로 승격 폭 결정

**Documentation**
- PR Preview, SSH와 Docker 배포, Flutter CI/CD, Agent Skills 가이드를 영문으로 추가하고 README와 사이트 사이드바에 연결
- 우선순위 4종(버전 관리, 체인지로그 자동화, 이슈 자동화, 문제 해결)을 docs/en에 영문으로 추가하고 README와 사이트 사이드바에 연결

**Other**
- 템플릿 최초 커밋 이후 어디서도 참조되지 않는 옛 한글 이슈 템플릿 OLD_ISSUE_TEMPLATE.md 삭제

---

## [4.36.4] - 2026-10-07

**PR:** #804  

**버그 수정**
- 문서 사이트 빌드 도구의 보안 취약점 해결

---

## [4.36.3] - 2026-10-07

**PR:** #802  

**버그 수정**
- 오픈소스 점검이 태그 수를 0으로 잘못 보고하던 문제 해결
- 개발 브랜치 자동 검사가 매번 실패하던 문제 해결

**문서**
- 개인 액세스 토큰이 선택 사항임을 정확히 안내
- 토큰이 필요한 기능과 권한을 표로 정리
- 릴리스 주기와 버전 고정 방법을 실제에 맞게 안내
- 다른 릴리스 도구와 비교하는 절과 설치 규모 실측 추가
- 포크에서 기여하는 방법 안내 추가

**기타**
- 지원이 끝난 옛 통합 스크립트 파일 제거

---

## [4.36.2] - 2026-10-06

**PR:** #794  

**Bug fixes**
- 카테고리명·제목·대체 문구·AI 프롬프트를 메시지 카탈로그로 옮기고 PR 요약 추출은 언어별 제목을 모두 받도록 변경, 한국어 출력은 골든으로 기존과 동일하게 고정

---

## [4.36.1] - 2026-10-06

**PR:** #792  

**버그 수정**
- 릴리스가 나간 뒤 완료된 이슈가 자동으로 닫히지 않던 문제를 해결했습니다.
- 영문 이슈 안내 댓글의 커밋 메시지 예시에 한국어 문구가 섞이던 문제를 해결했습니다.

---

## [4.36.0] - 2026-10-06

**PR:** #789  

**새 기능**
- 이슈 안내 댓글, QA 이슈 생성 봇, 릴리스 안내와 PR 요약 댓글, CHANGELOG 머리말, 자동 커밋 메시지가 저장소의 언어 설정(영문 또는 한국어)을 따릅니다. 새 저장소는 영문이 기본이고, 이미 쓰던 저장소는 한국어 그대로 유지됩니다.
- 번역가는 코드를 고치지 않고 언어 파일 하나만 추가하면 새 언어를 지원할 수 있습니다. 번역이 덜 된 언어는 빠진 문구만 영문으로 보입니다. 번역 방법은 docs/TRANSLATING.md에 있습니다.

**개선**
- 이미 설치된 구버전 자동화가 읽는 문구(브랜치 코드블록, 서명 등)는 어떤 언어에서도 바뀌지 않습니다.

---

## [4.35.0] - 2026-10-06

**PR:** #788  

**새 기능**
- Play Store 배포 시, 프로덕션에 한 번도 출시된 적 없는 앱이면 승급이 실패하기 전에 미리 경고합니다.
- Play Store 마법사가 선택한 배포 모드와 출시 비율을 코드 설정 파일에 바로 기록할 수 있습니다. 이미 있는 설정은 그대로 보존됩니다.

**문서**
- 라벨 표기(영문 표준과 기존 한글)와 릴리스 때 완료된 이슈가 자동으로 닫히는 방식을 설명하는 문서를 갱신했습니다.

---

## [4.34.0] - 2026-10-06

**PR:** #786  

**새 기능**
- pro-launch가 이 맥의 관리자(sudo) 비밀번호를 한 번 저장해 두고 다시 묻지 않고 쓸 수 있게 되었습니다. 설치 프로그램처럼 관리자 권한이 필요한 작업에서 멈추지 않습니다.
- 비밀번호는 터미널에서 직접 입력해 저장하며(화면에 보이지 않음), 채팅이나 로그에는 남지 않습니다.

---

## [4.33.1] - 2026-10-06

**PR:** #783  

**버그 수정**
- 이슈 템플릿의 담당자가 이 저장소 소유자로 고정된 채 내 저장소에 복사되던 문제 해결
- "이슈/PR 템플릿만 설치"를 고른 한국어 저장소가 확인 없이 영문 템플릿으로 바뀌던 문제 해결
- 처음 만든 저장소가 첫 업데이트에서 한국어로 되돌아가던 문제 해결
- 한국어 템플릿 적용에 실패해도 조용히 넘어가던 것을, 실패한 파일을 알려 주도록 개선

---

## [4.33.0] - 2026-10-06

**PR:** #781  

**새 기능**
- 외부 계정이나 인증서를 바꾸는 실행은 승인 후라는 조건을 명시하고, 로그인이 필요해 보일 때 pro-launch가 저장된 자격증명을 먼저 조회하도록 보강
- 이슈와 PR 템플릿 원본을 영문으로 바꾸고 한국어판은 i18n 오버레이로 이동, 오버레이는 사용자 프로젝트로 복사하지 않음
- --language 옵션과 version.yml language 기록, 신규 en 기존 ko 유지, 오버레이를 라벨 변환보다 먼저 적용
- 레포 문구 언어 해석과 한국어 오버레이 적용 모듈 추가
- 이슈 제목 태그를 한글과 영문 모두 인식(커밋 타입 매핑, QA 봇 제목 정제), 영문은 대소문자 무시
- projects-sync 폴더로 옮겨 선택했을 때만 복사하고 --projects-sync 옵션과 version.yml 기록 추가, 이미 설치된 레포는 유지, 끄면 고아로 안내
- 스킬이 안 된다고 선언하기 전 레포에 있는 자동화 수단(fastlane match 등)을 먼저 확인하고, 막히는 지점과 직접 할 수 있는 부분을 분리해 제안하도록 공통 규칙에 추가
- CLI 사용자 노출 문구를 영문 기본 i18n 카탈로그로 이관(doctor, 옵션 질문, 마이그레이션, IDE 어댑터), 실행 로그와 version.yml 헤더는 영문 고정
- 수동 입력, store-deploy.json 설정 파일, 레포 변수, 기본값 순으로 배포 모드를 정하고 Play Store와 TestFlight에 같은 방식 적용, 잘못된 값은 실패
- 프로덕션 출시 비율을 레포 변수로 정하고(기본 전체 출시), 첫 프로덕션 출시 수동 요건 안내와 승급 실패 원인 후보 추가, 워크플로가 넘기는 값을 Fastfile이 읽지 않으면 경고
- 릴리스가 머지되면 완료 라벨이 붙은 이슈를 닫는 워크플로우와 close_on_release 옵션 추가, 기존 설치는 현행 유지
- 영문 상태 라벨을 표준으로 도입하고 label_style 옵션 추가, 신규 설치는 영문, 기존 레포는 한글 유지 후 선택 시 전환 (3단계)
- 스킬 공통 라벨 함수가 한글과 영문 별칭을 레포에 있는 이름으로 치환하고 보호 라벨 목록에 영문 추가 (호환 유지 2단계)
- Projects 동기화가 한글과 영문 상태 라벨을 둘 다 인식하고 보드 열 이름은 별칭으로 매칭 (호환 유지 1단계)
- 이 저장소 전용 커뮤니티 라벨 정의와 동기화 워크플로우 추가, 사용자 레포로 복사되지 않도록 제외
- 실행 로그는 화면 언어와 무관하게 영문으로 기록, 완료 화면 영문 사본을 로그에 추가
- 완료 요약 화면을 i18n으로 이관하고 영문 기본 출력과 테스트 추가
- 배너와 상태 카드와 대화형 흐름 문구를 i18n으로 이관, 언어 표시줄 추가, IDE 상태는 스킬 설치 때만 표시
- i18n 메시지 계층과 --lang, -y 플래그, 도움말 영문 기본, 멀티셀렉트 전체 선택 추가
- list-issues에 라벨 필터, 전체 조회, PR 제외 추가

**버그 수정**
- 템플릿에서 사라진 릴리스 워크플로우를 내용 마커와 함께 confirm 레거시로 등록해 안내하고, 옛 버전 재통합 직후 첫 릴리스의 2단계 전환 절차를 문서화
- 테스트가 영문과 한국어 i18n 카탈로그에서 라벨 동기화 안내를 검사하도록 수정

**문서**
- 2단계 인증 신뢰함/신뢰하지 않음 화면에서 자동 클릭하지 않고 사용자에게 물어보도록 명시, 신뢰함 선택 시 다음부터 재인증 생략되는 효과 안내
- auto-mode classifier 거부는 settings.json permissions.allow로 풀리지 않음을 명시하고 사용자 직접 로그인 경로로 안내하도록 수정
- 이슈 작성 안내가 대상 레포 템플릿의 언어와 태그를 따르도록 변경, 영문 태그 표 추가
- 마법사 화면과 문서에 store-deploy.json 설정 파일 방식과 결정 순서 안내 추가
- 릴리스 묶음 기준과 Deploy PR 필터 안내, 유지 상태 한 줄, CODEOWNERS 추가(사용자 프로젝트로는 복사하지 않음)
- 영문 ARCHITECTURE.md 추가, 확장 가이드 작성, 사용자 프로젝트로 복사되지 않도록 제외 목록 두 곳에 등록
- 영문 README의 상대 링크를 루트 기준으로 수정
- 영문 CONTRIBUTING과 SECURITY 작성, 한국어판은 docs/i18n으로 이동, AI 기여 정책 절 추가
- package.json과 플러그인 매니페스트 설명을 영문으로 변경
- README 기본을 영문으로 바꾸고 한국어판을 docs/i18n/README.ko.md로 이동

**기타**
- v4.32.0 릴리즈 버전 확정 및 릴리즈 문서 업데이트 (PR )
- 에이전트 작업 기록 폴더 추적 해제 및 gitignore 추가

---

## [4.32.0] - 2026-10-06

**PR:** #778  

**새 기능**
- 설치 마법사가 영어를 기본으로 보여주고 한국어도 선택할 수 있습니다
- 실행할 때 `--lang`으로 화면 언어를 고를 수 있습니다
- `-y` 옵션으로 확인 질문을 한 번에 건너뛸 수 있습니다
- 시작 화면에 사용 중인 언어가 표시됩니다
- 선택 목록에서 `a` 키로 전체를 선택할 수 있습니다
- 이 프로젝트 전용 커뮤니티 라벨(종류, 영역, 입문자용)이 추가되었습니다
- 이슈 목록 조회에서 라벨로 걸러 보고 전체를 한 번에 볼 수 있습니다

**개선**
- 마법사 시작 전 출력이 줄어 필요한 정보만 보입니다
- 설치가 끝난 뒤 안내 화면이 영문으로 정리되었습니다
- 설치 기록 파일은 화면 언어와 상관없이 항상 영어로 남습니다

**문서**
- README와 기여 가이드, 보안 정책이 영문 기본으로 바뀌었습니다
- 한국어 문서는 별도 폴더에서 계속 볼 수 있습니다
- 패키지와 플러그인 설명이 영문으로 정리되었습니다

**기타**
- 공개 저장소에서 내부 작업 기록 파일 추적을 해제했습니다

---

## [4.31.5] - 2026-10-02

**PR:** #763  

**문서**
- 구현 보고서 보관

**기타**
- 어디에서도 참조하지 않는 옛 슬라이드쇼 이미지 6개 삭제

---

## [4.31.4] - 2026-10-02

**PR:** #762  

**버그 수정**
- GIF 첫 프레임이 설명 바가 빈 이슈·PR 목록 화면이던 것을 설명 바와 함께 시작하는 이슈·PR 화면으로 바꿔 다시 녹화

---

## [4.31.3] - 2026-10-02

**PR:** #761  

**문서**
- GitHub 캡처 슬라이드쇼를 테스트 조직에서 실제로 실행하며 녹화한 기능별 GIF 3개(이슈 안내 댓글, PR 변경 요약, 릴리스 PR 자동 머지와 태그)로 교체하고 README 4개 언어와 사이트 랜딩에 반영

---

## [4.31.2] - 2026-10-02

**PR:** #759  

**버그 수정**
- 릴리스마다 어긋나는 버전 표기를 히어로와 카드 이미지에서 빼고 GIF에 보이는 버전은 녹화 시점 기준이라고 캡션에 명시

**문서**
- 문서 사이트 구축과 README·CLI 재구성 구현 보고서 보관

---

## [4.31.1] - 2026-10-02

**PR:** #757  

**버그 수정**
- 루트 gitignore가 package-lock.json을 무시해 사이트 락 파일이 커밋에서 빠져 CI의 npm ci가 실패하던 것을 사이트 락 파일만 예외로 추적하고 재발 방지 테스트 추가

---

## [4.31.0] - 2026-10-02

**PR:** #756  

**새 기능**
- VitePress 문서 사이트(site/)를 만들어 docs를 단일 원본으로 배포하고 한국어와 영어 랜딩, 시작하기, 검색을 제공하며 사이트와 배포 워크플로우는 사용자 프로젝트로 복사되지 않게 제외 목록에 등록하고 리브랜딩 가드 테스트는 정식 Pages 도메인만 허용

**문서**
- 히어로 이미지와 실제 CLI 실행 GIF를 넣고 30초 시작 표로 첫 화면을 재구성하며 CLI 레퍼런스 문서를 분리하고 긴 스킬 표는 접고 번역본 세 개도 같은 구성으로 맞춤

---

## [4.30.1] - 2026-10-02

**PR:** #753  

**문서**
- 2차 구현 보고서 보관
- 이슈 헬퍼 안내 프레임을 새 서명(Guide by ProjectOps)이 적용된 실제 화면으로 교체하고 GIF를 다시 생성

---

## [4.30.0] - 2026-10-02

**PR:** #752  

**새 기능**
- 이슈 헬퍼 안내 댓글 머리말 기본값을 Guide by ProjectOps로 바꾸고 guide_signature 설정으로 변경 가능하게 하며 구버전 소비자 호환을 위해 옛 서명을 숨김 주석으로 보존, 앱 빌드 트리거는 두 문구를 모두 인식

**버그 수정**
- deploy PR 탐색에 head 필터를 추가하고 head가 없으면 dependabot, renovate 브랜치를 제외하며 dependabot 대상 브랜치를 develop으로 지정하고 메이저 업데이트는 제외, 공통 워크플로우 루트 사본과 원본의 동일성 검증 테스트 추가
- Release 생성을 별도 job으로 분리해 쓰기 권한을 그 job에만 주고 일시 오류와 중복 생성 응답은 재시도, 존재 확인으로 처리
- 숨김 호환 주석이 서명 바로 아래 줄에 끼어 제목 렌더링이 깨지던 것을 서명 위로 옮겨 유지하고 문서 예시를 실제 출력에 맞춤

**문서**
- docs/i18n에 영어, 간체 중국어, 일본어 번역본을 추가하고 README 상단에 언어 전환 링크를 두며 스킬 개수를 20종으로 바로잡고 SKILLS.md에 빠진 pro-launch, pro-design-brief 항목 추가
- 이 레포의 실제 이슈, 자동 안내 댓글, 구현 보고서, 릴리스 PR, Release 화면을 캡처한 데모 GIF와 단계별 이미지를 넣고 배지, 알아둘 것, 보안 신고 안내와 낡은 체인지로그 설명 교정
- GitHub 비공개 취약점 신고 링크와 지원 버전, 신고 범위를 안내하는 SECURITY.md 추가하고 사용자 프로젝트로 복사되지 않도록 제외 목록 두 곳에 등록
- 오픈소스 컨설팅 후속 구현 보고서 보관

---

## [4.29.1] - 2026-10-02

**PR:** #742  

**문서**
- 오픈소스 컨설팅 후속 이슈 본문 보관
- pro-flutter-e2e를 pro-agent-test로 교체, 종료된 GitHub Models 서술 제거, 완료 이슈를 닫지 않는 운영 정책 안내와 github-actions·npm 주 1회 갱신 dependabot.yml 추가

**기타**
- 어디에서도 읽지 않는 추적 사본 삭제
- NPM-PUBLISH에 version.yml 버전의 GitHub Release를 멱등 생성하는 단계 추가, 태그 대기와 실패 시 명확한 오류 처리

---

## [4.29.0] - 2026-10-01

**PR:** #736  

**새 기능**
- 서버, 레지스트리, 로그인 계정을 이름 붙여 저장하고 다음 실행에서 다시 쓸 수 있습니다
- 저장된 서버로 원격 명령을 실행합니다 (비밀번호는 명령줄과 출력에 남지 않습니다)
- 저장된 로그인 정보를 웹과 Android 앱 화면에 입력할 수 있습니다

**버그 수정**
- 무중단 배포 중 새 컨테이너 기동과 교체 시점에 발생하던 502 응답이 사라집니다
- 무중단 배포가 같은 서버의 다른 프로젝트 이미지를 삭제하지 않습니다

---

## [4.28.4] - 2026-10-01

**PR:** #731  

**버그 수정**
- 새 버전 배포가 실패하면 이전 버전으로 자동 복구됩니다
- README가 없는 프로젝트에서 버전 워크플로가 실패하지 않습니다
- 서버 비밀번호에 특수문자가 있어도 배포가 정상 동작합니다
- 프로젝트마다 Secret 백업 서버 경로가 구분됩니다

**개선**
- 서버 재부팅 후에도 배포한 서비스가 자동으로 다시 시작됩니다
- React 배포가 컨테이너 기동 실패를 감지합니다

---

## [4.28.3] - 2026-10-01

**PR:** #725  

**버그 수정**
- 새 레포에 처음 push할 때 이슈 라벨이 생성됩니다
- 진단 명령이 조직의 읽기 전용 기본 권한을 과장해 경고하지 않습니다
- 브랜치 push 직후 PR 생성이 일시 오류로 실패하지 않습니다

---

## [4.28.2] - 2026-10-01

**PR:** #722  

**버그 수정**
- 구버전 설정 파일의 프로젝트 타입이 복원됩니다
- 읽기 전용 폴더에서 정확한 원인을 안내합니다
- 브랜치명 생성 규칙이 이슈 안내와 일치합니다

**개선**
- React 배포 전제 누락을 첫 단계에서 안내합니다
- 개발 브랜치명에 한글 등 모든 글자를 쓸 수 있습니다
- react-native 빌드 번호가 버전과 함께 갱신됩니다

---

## [4.28.1] - 2026-10-01

**PR:** #714  

**버그 수정**
- 잘못된 설치 옵션을 입력하면 오류와 안내가 표시됩니다
- 설치 중 네트워크·권한 문제 시 원인과 해결 방법을 안내합니다
- 모노레포 경로가 저장소 밖을 가리키면 거부합니다
- 재설치 시 배포 설정 값이 사라지던 문제 해결
- 마커 없는 저장소가 Python으로 잘못 인식되던 문제 해결
- 버전 파일 갱신 실패를 성공으로 표시하던 문제 해결
- 버전 갱신 시 줄바꿈과 들여쓰기가 유지됩니다
- 다른 모듈의 버전 항목을 덮어쓰던 문제 해결
- macOS 기본 Python 3.9에서 실행되지 않던 문제 해결
- 릴리스 노트 생성과 체인지로그 중복·손상 문제 해결
- 한글 외 제목도 브랜치명에서 유지됩니다
- 빌드 프로파일의 개발용 값 검증 우회 문제 해결
- 라벨 지정 실수로 기존 라벨이 지워지던 문제 해결
- 스킬 명령의 잘못된 입력이 명확한 오류로 처리됩니다

**개선**
- 배포 전제(Secret, Dockerfile) 누락을 첫 단계에서 안내합니다
- React CI가 pnpm, yarn 프로젝트도 지원합니다
- Projects 연동 미설정 시 실패 대신 건너뜁니다
- 설치 직후 이슈 라벨이 자동으로 생성됩니다
- 수정한 워크플로 교체 시 백업 위치를 안내합니다

**문서**
- 설치 가이드에 라벨 동기화 안내 추가

---

## [4.28.0] - 2026-09-30

**PR:** #663  

**새 기능**
- 오픈소스 레포 컨설팅(pro-oss-consult)에서 About·토픽·Discussions·라벨을 바로 고칠 수 있습니다
- 변경 전 값을 미리 보여주고, 삭제와 공개 전환은 하지 않습니다

**개선**
- 일부 항목 조회가 실패해도 나머지 결과로 진단을 이어갑니다
- 호출 한도 초과나 네트워크 오류 때 다음에 할 일을 안내합니다
- 외부 레포의 글이 지시로 실행되지 않도록 안전장치를 강화했습니다
- 한글 파일명과 Gradle 기반 레포 진단이 더 정확해졌습니다
- 계정 전체 점검 시 다른 조직 레포가 섞이지 않습니다

**문서**
- 오픈소스 컨설팅 기준과 스토어 심사 요건 안내를 공식 문서 기준으로 정리했습니다
- README와 스킬 안내에 오픈소스 컨설팅을 추가했습니다

---

## [4.27.0] - 2026-09-30

**PR:** #659  

**새 기능**
- 오픈소스 레포를 점검할 때 로컬 저장소의 코드 변경 범위, 문구 하드코딩, 의존성, 커밋된 비밀 파일을 측정할 수 있습니다

**버그 수정**
- 댓글에 `happy`, `application` 같은 단어가 들어가도 앱 빌드가 잘못 반응하던 문제 해결
- GitHub 일시 오류 때문에 PR 댓글이 이슈 댓글로 오인되던 문제 해결
- 외부에서 들어온 값이 배포 스크립트에 그대로 들어가던 보안 문제 해결

**개선**
- iOS 배포 준비 단계가 불필요한 설치를 하지 않아 더 빨라졌습니다

**문서**
- iOS 테스트 빌드 번호 개선 작업 보고서 추가

---

## [4.26.0] - 2026-09-30

**PR:** #658  

**새 기능**
- 수정한 워크플로를 건너뛸 때 새 템플릿과 비교하는 방법을 안내

**개선**
- 빌드가 취소되면 진행 댓글이 취소됨으로 표시

---

## [4.25.1] - 2026-09-30

**PR:** #657  

**버그 수정**
- 공개 저장소에서 외부 사용자의 댓글로 앱 빌드가 실행되던 문제 차단
- 셀프호스트 Android 배포의 업로드 경로 설정이 비어 있던 문제 해결
- Windows에서 한글 커밋 메시지가 깨지던 문제 해결

**개선**
- 셀프호스트 Android 릴리스 키 서명을 선택적으로 사용 가능
- TestFlight 마법사에 인증서 파일 삭제 안내 추가

---

## [4.25.0] - 2026-09-30

**PR:** #655  

**새 기능**
- iOS 앱 버전 상태와 최근 빌드 번호를 직접 조회하는 실행 작업 추가
- 오픈소스 레포를 6가지 관점으로 점검하는 컨설팅 스킬 추가
- 빌드 번호가 시각 기준으로 정해져 동시에 빌드해도 겹치지 않음

**버그 수정**
- 출시 후 iOS 테스트 빌드가 TestFlight에서 거부되던 문제 해결
- 표시된 커밋과 실제 빌드된 커밋이 다르던 문제 해결
- Android 테스트 빌드 번호가 겹치던 문제 해결

**개선**
- 닫힌 버전은 다음 패치 버전으로 자동 전환해 빌드
- 번호 때문에 거부되면 새 번호로 자동 재시도
- 빌드 실패 시 원인을 한 줄로 바로 확인

**문서**
- 빌드 번호 규칙과 자동 전환 안내 문서 갱신

---

## [4.24.0] - 2026-09-29

**PR:** #642  

**새 기능**
- 이 컴퓨터에서 먹힌 조작 방식을 recall·learn·forget으로 꺼내고 남기고 지우게 하고, 성공·실패 카운터로 쓸수록 순서가 정확해지며 항목 수와 글자 수에 상한을 둬 토큰을 아낌. 비밀값과 호스트 마우스 좌표 방식은 저장도 꺼내기도 막고 손상된 파일은 빈 메모로 계속 진행

**버그 수정**
- iOS 시뮬레이터를 cliclick·AppleScript 같은 호스트 마우스 좌표 클릭으로 조작하지 못하게 막고, 프로젝트의 Maestro·integration_test 같은 위젯 텍스트 기반 E2E를 먼저 찾아 쓰거나 사용자에게 묻도록 절차를 바꿈. simctl로 좌표 없이 되는 실행·딥링크·권한·캡처와 앱 밖 웹 인증 창의 한계도 명시

**기타**
- Merge remote-tracking branch 'origin/main' into develop

---

## [4.23.0] - 2026-09-29

**PR:** #639  

**새 기능**
- 로그인이 필요하면 거절하지 않고 계정 입력·직접 로그인·건너뛰기를 물어 원격 세션에서도 진행할 수 있게 하고, 값은 --text-env로만 넘기며 자동 재시도 금지·기록 금지·끝난 뒤 변경 권고는 유지하고 pro-agent-test와 규칙을 맞춤

**기타**
- Merge remote-tracking branch 'origin/main' into develop

---

## [4.22.0] - 2026-09-25

**PR:** #637  

**개선**
- 디자인 요청서에 캡처 출처와 근거가 함께 표시됩니다
- 지금 앱에서 나오지 않는 상태를 요청하기 전에 알려 줍니다
- 근거가 부족한 요청서는 올리기 전에 멈출 수 있습니다

**버그 수정**
- 금지어 검사가 다른 낱말까지 잡던 문제 해결

---

## [4.21.0] - 2026-09-25

**PR:** #635  

**새 기능**
- 스토어 '새로운 기능' 문구를 고정 문구로 바꿀 수 있습니다
- iOS 심사 메모를 파일로 관리할 수 있습니다
- 앱·웹 화면을 띄우고 찍는 새 스킬(pro-launch)이 생겼습니다
- 빈 목록·오류 화면을 서버 없이 연출해 찍을 수 있습니다
- 구글·애플 로그인이 자동화 브라우저에서 덜 막힙니다
- 디자이너에게 보낼 디자인 요청서를 만들어 줍니다

**개선**
- QA 스킬이 더 가벼워지고 캡처 기능을 함께 씁니다
- Figma 읽기 규칙을 여러 스킬이 같이 씁니다
- 시안 대조용 화면 캡처 안내를 하나로 정리했습니다

**버그 수정**
- iOS 심사 메모 초기화가 되지 않던 문제 해결
- 문서에 안내된 일부 명령이 동작하지 않던 문제 해결

---

## [4.20.0] - 2026-09-22

**PR:** #627  

**새 기능**
- 시안대로 그려졌는지 값으로 확인합니다 — 어디가 다른지가 아니라 무엇이 틀렸는지 알려줍니다
- 둥글어야 할 모서리가 각진 것을 찾아냅니다
- 색이 다르거나 투명도가 빠진 곳을 짚어줍니다
- 그라디언트를 단색으로 깔아둔 곳을 찾아냅니다
- 그림자가 통째로 빠진 곳을 찾아냅니다
- 확인 결과가 심각하면 빌드를 멈출 수 있습니다
- 웹 확인 시 페이지가 열리는 동안 난 오류까지 모읍니다

**버그 수정**
- 화면이 열릴 때 발생한 오류를 놓치던 문제 해결

**개선**
- 실제 브라우저로 확인할 때 지켜야 할 안전 수칙을 문서에 담았습니다
- 모서리가 각져 보일 때 실제 원인을 찾는 방법을 안내합니다

**문서**
- 시안 확인에서 자주 놓치는 지점들을 정리했습니다

---

## [4.19.0] - 2026-09-22

**PR:** #624  

**새 기능**
- Figma 시안을 코드로 옮기고 같은지 확인하는 과정을 한 번에 처리합니다
- 시안의 색·간격·그림자를 하나도 빠짐없이 목록으로 뽑아 작업 목록으로 씁니다
- 그림자·안쪽그림자·글로우·블러를 종류별로 나눠 보여줍니다
- 아이콘과 이미지를 중복 없이 안전한 이름으로 한 번에 내려받습니다
- 시안 그림과 실제 화면을 픽셀로 맞대 어긋난 자리를 짚어줍니다
- React·Flutter·React Native 각각의 확인 방법을 담았습니다
- Play 스토어 비공개·공개 테스트 트랙으로 단계별 배포가 가능합니다
- 스크린샷 같은 증거물이 저장소에 쌓이지 않도록 자동으로 걸러냅니다

**버그 수정**
- 빌드 실패 로그를 조회하는 명령 세 개가 동작하지 않던 문제 해결
- 시안 정보를 읽어오지 못하던 문제 해결
- 여러 겹으로 된 그림자가 하나로만 세어지던 문제 해결
- 테스트 빌드가 실수로 스토어 심사에 올라갈 수 있던 기본 설정을 안전하게 변경

**개선**
- 작업 결과물이 저장되는 위치를 설정에 맞춰 일관되게 따릅니다
- 화면 전체가 밀린 것인지 낱낱이 다른 것인지 구분해 알려줍니다
- 숨긴 레이어는 세지 않아 결함 수가 부풀지 않습니다
- 삭제한 기능이 이미 설치된 환경에 남아 있던 문제 정리

**문서**
- 시안 확인 과정에서 자주 놓치는 지점들을 정리했습니다

---

## [4.18.1] - 2026-09-21

**PR:** #617  

**버그 수정**
- 릴리스가 조용히 누락되던 문제를 고쳤어요

**개선**
- 화면을 밟을 때 시안과 같은지도 함께 보게 했어요
- 에셋은 맞는데 다르게 보이는 경우를 짚어 주도록 했어요

---

## [4.18.0] - 2026-09-18

**PR:** #615  

**새 기능**
- 기기를 두 대 이상 쓰는 검증을 할 수 있습니다
- 보이는 것이 어긋난 곳을 찾는 점검 축이 생겼습니다

**버그 수정**
- 테스트 증거물이 저장소에 함께 담기던 문제 해결
- 커밋과 산출물 이름에 날짜가 번호 자리에 들어가던 문제 해결
- 릴리스 태그가 빈 버전으로 조용히 만들어지던 문제 해결
- 공용 코드 검사가 실행되지 않던 문제 해결
- 릴리스 노트 생성 방식이 실제 기본값과 달랐던 문제 해결

**개선**
- 예시에 남아 있던 외부 조직·앱 이름을 모두 정리했습니다
- 테스트 증거물이 정해진 자리에만 쌓이도록 바꿨습니다

**문서**
- 기기 여러 대 사용법과 화면 점검 기준 안내를 추가했습니다

---

## [4.17.0] - 2026-09-18

**PR:** #610  

**개선**
- 화면 캡처 용량을 상황에 맞게 더 줄일 수 있습니다

---

## [4.16.0] - 2026-09-18

**PR:** #609  

**개선**
- 테스트 중 저장되는 화면 캡처가 크게 가벼워졌습니다
- 화면을 주고받을 때 쓰는 데이터가 줄었습니다

---

## [4.15.2] - 2026-09-18

**PR:** #608  

**버그 수정**
- 커밋 메시지에 이슈 제목의 이모지와 말머리가 딸려 들어가던 문제를 해결했습니다
- 버그 수정 작업이 새 기능으로 기록되어 버전이 실제보다 크게 올라가던 문제를 해결했습니다

---

## [4.15.1] - 2026-09-18

**PR:** #607  

**버그 수정**
- 브라우저 테스트가 이전에 보던 화면을 잡던 문제를 해결했습니다
- 브라우저가 닫히지 않았는데 닫혔다고 표시되던 문제를 해결했습니다

**개선**
- 본인 확인 안내가 화면에 실제로 보이는 내용을 그대로 전달합니다

---

## [4.15.0] - 2026-09-18

**PR:** #605  

**새 기능**
- 테스트 빌드의 개발자 도구 설정이 앱에 실제로 반영됩니다
- 배포 빌드에 개발용 설정이 남아 있으면 빌드를 중단합니다
- 테스트 도구가 소셜 로그인 화면을 직접 통과합니다

**개선**
- 로그인에 쓰는 비밀번호가 작업 기록에 남지 않습니다
- 로그인 가능 여부를 미리 판단해 불필요한 시도를 줄였습니다

---

## [4.14.1] - 2026-09-18

**PR:** #602  

**버그 수정**
- iOS 테스트 빌드가 마지막 업로드 단계에서 항상 실패하던 문제를 해결했습니다
- 안드로이드 테스트 빌드와 자체 서버 빌드가 실패하던 같은 원인도 함께 고쳤습니다

**개선**
- 테스트 빌드가 실수로 앱 심사에 제출되지 않도록 범위를 고정했습니다

---

## [4.14.0] - 2026-09-18

**PR:** #600  

**버그 수정**
- 테스트 앱 빌드가 중간에 멈추던 문제를 해결했습니다

**새 기능**
- 앱·웹·서버가 아닌 대상도 점검할 수 있게 되었습니다
- 명령을 실행한 뒤 무엇이 만들어졌는지와 다시 실행해도 같은지를 함께 확인합니다

**개선**
- 나오지 말아야 할 파일이 생겼는지도 점검 기준으로 삼습니다
- 내 환경에서만 통과하는 부분과 한 곳을 고쳤을 때 영향받는 범위를 살피는 단계를 더했습니다

---

## [4.13.1] - 2026-09-18

**PR:** #596  

**버그 수정**
- 테스트 앱 빌드가 시작되자마자 실패하던 문제를 해결했습니다

**개선**
- 각 자동화가 저장소 권한 설정에 휘둘리지 않고 필요한 만큼만 쓰도록 정리했습니다

---

## [4.13.0] - 2026-09-18

**PR:** #594  

**개선**
- 화면을 직접 보여주는 서버도 화면까지 함께 점검하도록 테스트 대상 판단 방식을 바꿨습니다
- 한 번 확인한 내용은 프로젝트별로 기억해 다음 실행부터 다시 묻지 않습니다

---

## [4.12.2] - 2026-09-18

**PR:** #593  

**개선**
- 스킬을 설치할 때 쓰이지 않는 파일까지 함께 복사되던 것을 정리해 설치가 가벼워졌습니다

---

## [4.12.1] - 2026-09-18

**PR:** #592  

**버그 수정**
- 테스트 도구에서 확인한 내용을 저장하거나 새 테스트 흐름을 만들 때 아무것도 실행되지 않던 문제를 해결했습니다

**개선**
- 서버 주소를 정해진 형태로 짐작하지 않고, 프로젝트마다 지정해 둔 값을 쓰도록 바꿨습니다
- 테스트 증거 이미지를 저장소에 담지 않고 올리도록 안내를 통일했습니다
- 테스트 흐름을 만들고 미리 검증하는 절차를 사용법 안내에 추가했습니다

---

## [4.12.0] - 2026-09-18

**PR:** #590  

**개선**
- 테스트 도구가 프로젝트 구조를 짐작하지 않고, 확인한 내용을 저장해 두었다가 다음에 그대로 쓰도록 바꿨습니다
- 데이터베이스와 로그를 확인하는 방법을 프로젝트마다 자유롭게 지정할 수 있습니다
- 한 곳을 고쳤을 때 같은 성격의 다른 곳도 함께 살펴보도록 점검 단계를 더했습니다

---

## [4.11.0] - 2026-09-18

**PR:** #588  

**새 기능**
- 이슈와 PR에 스크린샷을 첨부할 수 있습니다
- 앱뿐 아니라 웹·서버도 실제로 실행해 검증할 수 있습니다
- 테스트하며 알아낸 것이 작업 공간을 새로 만들어도 남아 있습니다

**버그 수정**
- 파이썬 검사가 자동으로 돌지 않던 문제를 해결했습니다

---

## [4.10.1] - 2026-09-17

**PR:** #580  

**버그 수정**
- 테스트 산출물 폴더에서 특정 파일만 골라 저장소에 올릴 수 있습니다

---

## [4.10.0] - 2026-09-17

**PR:** #579  

**새 기능**
- Flutter E2E 스킬에서 서버 로그를 바로 받아볼 수 있습니다
- 삭제·탈퇴 후 참조가 끊긴 데이터를 한 번에 조사합니다

**개선**
- 실기기 테스트에서 겪은 함정들을 스킬 문서에 정리했습니다
- 테스트 산출물 폴더가 기본적으로 저장소에 올라가지 않습니다

---

## [4.9.1] - 2026-09-17

**PR:** #577  

**버그 수정**
- 이슈를 만들기만 해도 앱 빌드가 실행되던 문제 해결
- 안내 댓글로 인한 불필요한 실패 알림 제거

---

## [4.9.0] - 2026-09-17

**PR:** #575  

**새 기능**
- Flutter 앱을 실제 에뮬레이터에서 직접 조작해 검증하는 pro-flutter-e2e 스킬이 추가되었습니다
- 앱 구조를 한 번에 파악하고 기능별 시나리오 폴더를 만들어 줍니다
- 로그인처럼 반복되는 흐름을 한 곳에 두고 가져다 쓸 수 있습니다
- 코드에서 검증이 필요한 실패 경로를 찾아 제안합니다

**개선**
- 테스트 과정에서 나오는 로그와 화면 캡처가 실수로 저장소에 올라가지 않도록 막습니다
- 기록에 계정 정보가 섞이면 저장을 거부하고 이유를 알려줍니다

---

## [4.8.0] - 2026-09-16

**PR:** #570  

**버그 수정**
- AI 요약 키를 등록해도 적용되지 않던 문제 해결

**개선**
- 어떤 서비스의 키인지 이름으로 알 수 있게 변경
- 설치 직후 무엇을 하면 되는지 안내 추가
- 요금이 발생할 수 있는 기능을 기본에서 제외
- 설정 상태를 확인하는 진단 항목 추가

---

## [4.7.0] - 2026-09-16

**PR:** #568  

**새 기능**
- PR 변경 요약 댓글 기능 추가
- 릴리스 노트 생성 결과 안내 추가

**버그 수정**
- 릴리스 노트가 분류되지 않던 문제 해결
- 릴리스 시 불필요한 파일이 커밋되던 문제 해결
- 설정을 꺼도 일부 기능이 계속 동작하던 문제 해결

**개선**
- 릴리스 소요 시간 단축
- 설정 질문을 줄이고 자동 선택으로 전환

---

## [4.6.1] - 2026-09-16

**PR:** #563  

**버그 수정**
- 실행 기록이 중간에 끊겨 완료 안내가 빠지던 문제 해결

**개선**
- 실행이 끝나면 기록 파일 위치를 화면 맨 아래에 안내합니다
- 설치 외 모드에서는 불필요한 기록 파일을 만들지 않습니다

---

## [4.6.0] - 2026-09-16

**PR:** #562  

**새 기능**
- 실행할 때마다 무엇을 어떤 근거로 정했는지 기록이 남습니다
- 중간에 취소하거나 강제로 종료해도 그때까지의 기록이 보존됩니다
- 설정 상태를 한 번에 점검하는 진단 명령이 추가됐습니다

**버그 수정**
- 공통 워크플로우를 수정한 내용이 업데이트 때 사라지던 문제 해결
- 덮어쓰기 전 백업이 남지 않던 경로를 보완했습니다

**개선**
- 실행 기록이 저장소 이력을 더럽히지 않습니다
- 완료 화면에서 기록 파일 위치를 바로 확인할 수 있습니다
- 업데이트 시 직접 고친 파일과 템플릿 개선을 구분합니다

---

## [4.5.0] - 2026-09-16

**PR:** #559  

**새 기능**
- 설정이 어긋난 곳을 한 번에 확인하는 진단 명령이 생겼습니다
- 배포에 필요한 값이 등록됐는지 저장소 설정까지 점검합니다
- 업데이트할 때 내가 고친 파일과 템플릿 개선을 구분합니다

**개선**
- 손대지 않은 파일의 개선은 묻지 않고 바로 반영됩니다
- 내가 수정한 파일은 그대로 보존됩니다
- 진단은 토큰 없이도 실행됩니다

---

## [4.4.1] - 2026-09-16

**PR:** #556  

**버그 수정**
- 릴리스 이후 이어지는 작업이 실행되지 않던 문제 해결
- 같은 작업이 두 번 실행될 수 있던 조건 교정
- 코드 리뷰 봇을 쓰는 저장소에서 요약이 중복되지 않도록 수정

**개선**
- 이어지는 작업을 하나도 실행하지 못하면 릴리스 PR에 알려줍니다

---

## [4.4.0] - 2026-09-16

**PR:** #554  

**새 기능**
- 작업 PR에도 변경 요약이 자동으로 달립니다
- 커밋을 더 올리면 기존 요약 댓글이 갱신되어 하나로 유지됩니다
- 앱 심사로 이어지는 저장소는 요약에 안내가 함께 표시됩니다

**개선**
- 코드 리뷰 봇을 쓰는 저장소에서는 요약이 중복되지 않습니다
- 별도 설정이나 API 키 없이도 요약이 생성됩니다

---

## [4.3.0] - 2026-09-16

**PR:** #552  

**새 기능**
- 설치가 끝나면 값이 채워지지 않은 항목을 위치까지 알려줍니다
- 이 저장소에 실제로 필요한 인증 정보 목록을 설치 직후 안내합니다
- 토큰을 따로 만들지 않아도 릴리스가 끝까지 진행됩니다

**버그 수정**
- PR 미리보기 배포에서 일부 단계만 로그인에 실패하던 문제 해결

**개선**
- 릴리스 이후 이어지는 작업이 누락 없이 실행됩니다
- 설정 안내가 꼭 필요한 항목만 보여주도록 정리됐습니다

---

## [4.2.47] - 2026-09-15

**PR:** #548  

**개선**
- 새로 만드는 프로젝트도 커밋 내용에 맞춰 버전이 오릅니다
- 버전 관리 안내 문서가 실제 동작과 일치하도록 정리됐습니다
- 버전 파일에 적힌 설명이 현재 규칙을 그대로 알려줍니다

**문서**
- 커밋 종류에 따라 버전이 어떻게 오르는지 안내를 추가했습니다
- 직접 푸시할 때의 버전 처리 방식과 그 이유를 명시했습니다

---

## [4.2.46] - 2026-09-15

**PR:** #547  

**새 기능**
- 릴리스 버전이 변경 내용에 맞춰 자동으로 올라갑니다
- 기능이 추가된 릴리스는 가운데 자리 버전이 오릅니다
- 호환성이 깨지는 변경은 앞자리 버전으로 올릴 수 있습니다

**개선**
- 버전 판정 결과가 항상 동일해 릴리스마다 흔들리지 않습니다
- 기존 프로젝트는 직접 켜기 전까지 지금 방식 그대로 동작합니다
- 빌드 번호는 이전과 같이 릴리스마다 하나씩 올라갑니다

---

## [4.2.45] - 2026-08-08

**PR:** #544  

**버그 수정**
- 최신 버전으로 올려도 예전 버전이 실행되던 문제 해결
- 일부 환경에서 도구가 실행되지 않고 종료되던 문제 해결
- 안내 문서를 찾지 못해 정해진 절차를 건너뛰던 문제 해결

**개선**
- 여러 곳에 설치된 경우 항상 최신 것을 사용하도록 변경
- 설치되지 않은 항목이 있어도 나머지를 정상 확인하도록 변경
- 문서 위치 규칙을 기준 문서에 명시해 재발 방지

---

## [4.2.44] - 2026-07-27

**PR:** #541  

**개선**
- 이미 확인한 내용을 다시 조사하지 않아 작업이 더 빨라졌습니다
- 작업 성격에 맞는 실행 방식을 안내합니다

---

## [4.2.43] - 2026-07-27

**PR:** #539  

**문서**
- 최근 추가된 기능의 구현 보고서 추가

---

## [4.2.42] - 2026-07-27

**PR:** #538  

**새 기능**
- 문제가 생겼을 때 과거에 같은 일을 겪었는지 자동으로 찾아봅니다
- 어렵게 해결한 내용을 나중에 그대로 따라 할 수 있는 형태로 남깁니다
- 프로젝트별 기록과 공통 기록을 구분해 저장합니다

---

## [4.2.41] - 2026-07-27

**PR:** #536  

**개선**
- 잘 쓰이지 않던 기능을 정리해 명령 목록이 간결해졌습니다
- 설계와 계획 작업의 안내 흐름을 하나로 정리했습니다

---

## [4.2.40] - 2026-07-27

**PR:** #534  

**문서**
- 최근 수정 내역을 정리한 구현 보고서 추가

---

## [4.2.39] - 2026-07-27

**PR:** #533  

**문서**
- 프로젝트 보드 연동 설정 안내를 실제 절차에 맞게 정리

---

## [4.2.38] - 2026-07-27

**PR:** #532  

**개선**
- 프로젝트 보드 연동을 설정 화면에서 등록할 수 있게 되었습니다

**버그 수정**
- 일부 환경에서 커밋 메시지 정리가 다르게 동작하던 문제 해결

---

## [4.2.37] - 2026-07-27

**PR:** #531  

**버그 수정**
- 프로젝트 보드 연동 설정에 예시가 아닌 값이 들어 있던 문제 해결

---

## [4.2.36] - 2026-07-27

**PR:** #530  

**버그 수정**
- Claude Code 외 다른 개발 도구에서 기능이 동작하지 않던 문제 해결
- 여러 버전이 설치된 경우 최신 버전이 선택되지 않던 문제 해결
- 설치가 확인되지 않아도 오류 없이 넘어가던 문제 해결

---

## [4.2.35] - 2026-07-26

**PR:** #527  

**새 기능**
- 분석, 계획 등 5개 도구에 저장 경로 계산 기능 추가
- 산출물 저장 위치를 원하는 폴더로 지정 가능
- 문서를 만들기 전 확인받고 저장하도록 개선

**버그 수정**
- 커밋 메시지 정리 기능이 macOS에서 동작하지 않던 문제 해결
- 안내 문서가 존재하지 않는 위치를 가리키던 문제 수정

**개선**
- 도구를 수정하면 즉시 반영되도록 실행 방식 변경
- 작업 범위를 시작 전에 확인하도록 변경
- 저장 경로 규칙을 한 곳에서 관리하도록 정리
- 정리에 실패하면 잘못된 커밋 대신 중단하도록 보강

**문서**
- 확인 절차와 질문 기준을 담은 안내 문서 신설
- 설정 가능한 항목 목록 최신화

---

## [4.2.34] - 2026-07-26

**PR:** #522  

**새 기능**
- Firebase 배포 설정 마법사 가이드 신설
- 마법사에 미리보기 모드 추가
- 문서를 목적별로 찾는 안내 페이지 추가

**버그 수정**
- 안내된 배포 키 이름이 실제와 달라 배포가 실패하던 문제 해결
- 존재하지 않는 명령이 안내되던 문제 수정
- 배포 없음을 골라도 서버 설정이 설치되던 문제 해결
- 마법사의 잘못된 링크 주소 수정
- 일부 환경에서 마법사 실행이 실패하던 문제 해결

**개선**
- 배포 마법사 세 종의 화면과 사용법을 통일
- 시작 화면에 예상 소요 시간과 준비물 표시
- 진행 상황이 저장돼 나중에 이어서 진행 가능
- 설정 명령을 이름표 방식으로 바꿔 입력 실수 방지
- 마법사에서 상세 가이드로 바로 이동 가능

**문서**
- 자동화 동작 설명을 실제 동작과 일치시킴
- 배포 설정에 필요한 값 목록을 최신화

---

## [4.2.33] - 2026-07-21

**PR:** #520  

**버그 수정**
- iOS 빌드가 개발 환경을 준비하지 못해 실패하던 문제 해결

---

## [4.2.32] - 2026-07-21

**PR:** #519  

**버그 수정**
- iOS 빌드가 개발 도구를 찾지 못해 실패하던 문제 해결
- iOS 빌드 준비 단계가 간헐적으로 중단되던 문제 해결

---

## [4.2.31] - 2026-07-21

**PR:** #518  

**버그 수정**
- 코드 검사가 Android·iOS 양쪽에서 중단되던 문제 해결
- 테스트 빌드 워크플로우가 실행되지 않던 문제 해결
- 앱이 하위 폴더에 있을 때 빌드가 중단되던 문제 해결
- 일부 프로젝트에서 Android 빌드 준비 단계가 실패하던 문제 해결

---

## [4.2.30] - 2026-07-21

**PR:** #515  

**버그 수정**
- 테스트 빌드 워크플로우가 실행되지 않던 문제 해결
- 앱이 하위 폴더에 있을 때 준비 단계에서 중단되던 문제 해결

**문서**
- 여러 작업이 동시에 진행될 때 지켜야 할 규칙 안내 추가

---

## [4.2.29] - 2026-07-21

**PR:** #514  

**버그 수정**
- Firebase 테스트 배포가 실패하던 문제 해결
- 앱이 하위 폴더에 있을 때 배포 인증에 실패하던 문제 해결

**개선**
- Firebase 설정 화면에서 단계를 자유롭게 오갈 수 있도록 개선
- 설정 중 자주 막히는 지점에 대한 안내 보강

---

## [4.2.28] - 2026-07-21

**PR:** #512  

**버그 수정**
- 앱 파일이 배포 단계로 전달되지 않아 배포가 중단되던 문제 해결
- 앱이 하위 폴더에 있는 구조에서 빌드가 실패하던 문제 해결

**개선**
- 단일 폴더 구조와 하위 폴더 구조 모두에서 빌드가 동작하도록 개선
- Firebase 앱 등록 시 잘못된 방식을 선택하지 않도록 안내 보강

---

## [4.2.27] - 2026-07-21

**PR:** #511  

**버그 수정**
- 앱이 하위 폴더에 있을 때 Android 설정이 실행되지 않던 문제 해결

**개선**
- 설정 화면의 입력 예시를 알아보기 쉬운 값으로 통일
- iOS와 Android 설정에서 같은 형식의 예시를 보여주도록 개선

---

## [4.2.26] - 2026-07-21

**PR:** #509  

**버그 수정**
- 새로 만든 Flutter 프로젝트가 빌드되지 않던 문제 해결
- 앱이 하위 폴더에 있는 구조에서 빌드가 중단되던 문제 해결
- 플러그인을 쓰지 않는 앱에서 빌드가 멈추던 문제 해결
- 빌드된 앱 파일이 배포 단계로 전달되지 않던 문제 해결

**개선**
- 단일 폴더 구조와 하위 폴더 구조 모두에서 빌드가 동작하도록 개선
- 개발 환경과 빌드 환경의 버전 차이를 미리 확인하도록 안내 추가

---

## [4.2.25] - 2026-07-21

**PR:** #507  

**버그 수정**
- 폴더를 선택해도 경로가 사라지던 문제 해결
- 프로젝트가 하위 폴더에 있으면 설정이 실행되지 않던 문제 해결
- 안내된 파일명과 실제 생성 파일이 다르던 문제 해결

**개선**
- iOS 인증서 설정 안내를 실제 진행 순서대로 재구성
- 인증서 목록이 비어 있어도 정상임을 안내
- 인증서 개수 제한과 정리 방법 안내 추가
- 준비물이 제대로 만들어졌는지 확인하는 방법 제공
- 팀 식별자를 잘못 입력하면 즉시 알려주도록 개선
- 앱 권한 선택 시 실제로 필요한 항목만 구분해 안내
- Windows와 macOS 각각에 맞는 경로 안내 제공
- 등록해야 할 설정값 설명을 빠짐없이 보완

---

## [4.2.24] - 2026-07-20

**PR:** #505  

**개선**
- 마법사 첫 환영 배너, 감지 로그, 그리고 호환성 경고(`BREAKING CHANGES`) 카드 내부의 모든 중간점(`·`, `—` 등) 기호들을 전면 숙청하고 깔끔한 대시(`-`) 및 쉼표(`,`) 기호로 통일했습니다.

---

## [4.2.23] - 2026-07-20

**PR:** #504  

**개선**
- 마법사 선택 메뉴의 라벨을 훨씬 더 명료하고 직관적인 단어 위주로 축약 정비했습니다. (대안 A 채택)
- 터미널 및 콘솔 화면에서 시각적 혼란을 주던 모든 중간점(`·`, `—` 등) 기호들을 전면 제거하고 단정한 대시(`-`) 및 쉼표(`,`), 슬래시(`/`) 기호로 통일했습니다.

---

## [4.2.22] - 2026-07-20

**PR:** #503  

**새 기능**
- 이전 통합 설정을 안전하게 보존하면서 원클릭으로 최신화하는 '업데이트 모드'가 신설되었습니다.

**개선**
- 업데이트 실행 시 기존 워크플로우에 정의해 두었던 환경 변수 실값을 새 템플릿에 안전하게 자동 이월하여 보존합니다.
- 이미 설치된 에이전트 스킬들을 대화형 질문 없이 조용히 최신 스킬 패키지로 유지 보정합니다.

**문서**
- 마법사 업데이트 모드 추가에 따른 설계 상세 스펙 및 세부 구현 보고서가 보완되었습니다.

---

## [4.2.21] - 2026-07-20

**PR:** #501  

**개선**
- Flutter 배포 마법사 설정 스크립트가 하나의 실행 파일로 통합되었습니다
- 마법사 설정 명령이 Windows와 macOS에서 동일한 방식으로 동작합니다
- 마법사 안내 화면의 실행 명령과 다운로드 파일이 새 방식으로 갱신되었습니다
- 템플릿 업데이트 시 사용하지 않는 구버전 마법사 파일이 자동 정리됩니다

---

## [4.2.20] - 2026-07-17

**PR:** #499  

**개선**
- 모바일 앱 프로젝트 통합 시 불필요한 서버 배포 질문이 사라졌습니다
- 프로젝트 성격 질문이 해당되는 프로젝트에서만 표시됩니다
- 이전에 잘못 저장된 서버 배포 설정이 자동으로 정리됩니다
- 수정 메뉴에 해당되지 않는 배포 항목이 더 이상 표시되지 않습니다

---

## [4.2.19] - 2026-07-14

**PR:** #497  

**개선**
- 설치 완료 화면의 마이그레이션 가이드 안내가 더 명확해졌습니다. 가이드 파일에 무엇이 담겼고 AI Agent에게 어떻게 확인을 맡기는지 알려줍니다

---

## [4.2.18] - 2026-07-14

**PR:** #496  

**개선**
- 마이그레이션 가이드와 완료 안내 문구를 읽기 쉬운 문장부호로 다듬었습니다

---

## [4.2.17] - 2026-07-14

**PR:** #495  

**새 기능**
- 마법사 실행이 끝나면 변경 내역과 확인해야 할 일을 정리한 마이그레이션 가이드 문서가 자동으로 만들어집니다
- 버전 업그레이드에서 통과한 주요 변경 사항의 조치 방법이 가이드 문서에 함께 기록됩니다
- 설치 과정의 모든 결정과 화면 출력이 기록 파일로 남아 문제 추적이 쉬워졌습니다

---

## [4.2.16] - 2026-07-14

**PR:** #492  

**버그 수정**
- 마법사가 기억하는 배포 설정 값이 실제 설치된 값과 다르게 저장되던 문제 해결
- 설정 입력 화면의 기본값이 알아보기 어려운 임시 문자로 표시되던 문제 해결
- 마법사가 직접 만들어 준 개발 브랜치를 완료 안내에서 다시 만들라고 알려주던 문제 해결

**개선**
- 쓰이지 않는 워크플로우 파일이 프로젝트에 복사되지 않도록 개선

**문서**
- 내부 개발 보고서 문서 보강

---

## [4.2.15] - 2026-07-13

**PR:** #488  

**새 기능**
- 잘못 감지된 프로젝트 타입을 설치 대상에서 바로 제외할 수 있습니다
- 타입 변경 후 남아있던 이전 타입의 워크플로우를 자동으로 찾아 정리합니다

**버그 수정**
- 프로젝트 경로 확인 시 잘못된 경로를 수락해야만 진행되던 문제 해결

**개선**
- 직접 만든 커스텀 워크플로우는 정리 대상에서 안전하게 보호됩니다

---

## [4.2.14] - 2026-07-12

**PR:** #486  

**새 기능**
- 통합 시작 시 프로젝트 성격을 먼저 물어 관련 질문만 보여줍니다
- 서버 앱이면 라이브러리 배포 질문을, 라이브러리면 서버 배포 질문을 건너뜁니다
- 배포를 안 하는 프로젝트는 관련 질문을 모두 생략합니다

**개선**
- 자신에게 해당 없는 배포 옵션을 답할 필요가 없어졌습니다
- 기존처럼 모든 옵션을 직접 고르는 방식도 계속 선택할 수 있습니다

---

## [4.2.13] - 2026-07-12

**PR:** #484  

**버그 수정**
- 통합 설정에서 한 항목만 수정해도 전체를 다시 묻던 문제 해결

**개선**
- 서버 배포와 라이브러리 배포를 먼저 명확히 구분해 안내합니다
- 라이브러리 배포를 안 할 때 선택이 더 분명해졌습니다
- 코드 리뷰를 켜면 실제 연동에 필요한 추가 설정을 안내합니다
- 릴리스 노트 생성 방식이 실패해도 자동 대체됨을 알려줍니다
- 개발 브랜치 설정 안내 문구가 이해하기 쉬워졌습니다

---

## [4.2.12] - 2026-07-12

**PR:** #479  

**새 기능**
- 기본/배포 브랜치를 다르게 쓰는 저장소도 워크플로우가 자동으로 맞춰 동작합니다
- 배포 브랜치가 없으면 마법사가 확인 후 만들어줍니다
- 구버전 산출물 문서 폴더를 확인 후 새 이름으로 안전하게 이동합니다
- 이슈 자동 안내 댓글이 외부 서비스 의존 없이 동작합니다

**개선**
- 호환성 변경 안내가 요약 형태로 읽기 쉬워졌습니다
- 설치 완료 요약이 실제 설치된 파일만 정확하게 보여줍니다
- 구버전 Synology 설정이 새 옵션으로 자동 승계됩니다

**문서**
- 브랜치 규칙 가이드가 추가되었습니다

---

## [4.2.11] - 2026-07-12

**PR:** #475  

**문서**
- 이슈 기록 문서의 보관 위치가 최신 폴더 구조로 정리되었습니다

---

## [4.2.10] - 2026-07-12

**PR:** #474  

**문서**
- NPX 마법사 가이드 문서가 새로 추가되었습니다
- 배포·패키지 배포 옵션 선택 방법 안내가 문서화되었습니다
- 구버전 워크플로우 자동 정리 기능 사용법과 주의사항이 문서화되었습니다
- 체인지로그 문서가 새 릴리스 노트 생성 방식 기준으로 개편되었습니다
- 버전 관리 문서에 모노레포 폴더 구성 안내가 추가되었습니다
- 문서 곳곳에 남아있던 옛 이름·명령어 표기가 최신 기준으로 정리되었습니다

---

## [4.2.9] - 2026-07-12

**PR:** #472  

**새 기능**
- 템플릿 업데이트 시 구버전 워크플로우를 자동 감지해 정리합니다
- 정리된 파일은 백업본으로 보관되어 언제든 복원할 수 있습니다
- 배포용 구버전 워크플로우는 건드리지 않고 안내만 합니다
- 릴리스 노트 자동 생성이 실패하면 대체 방식으로 자동 전환됩니다

**버그 수정**
- 워크플로우만 업데이트하면 구버전 설정이 변환되지 않아 버전 관리가 실패하던 문제 해결

**개선**
- 구버전 설치 스크립트 실행 시 새로운 설치 방법(npx) 안내로 교체되었습니다

**문서**
- 문서 정리 설계와 구현 보고서가 추가되었습니다

---

## [4.2.8] - 2026-07-10

**PR:** #469  

**새 기능**
- CodeRabbit 없이도 릴리스 노트가 자동 생성됩니다 (GitHub AI 기본, API 키 불필요)
- 릴리스 노트 생성 방식을 선택할 수 있습니다 (GitHub AI / OpenAI 호환 / 커밋 분석)
- 생성 실패 시 다음 방식으로 자동 전환되고 PR 댓글로 알려드립니다
- 마커 파일이 없는 프로젝트도 소스 파일을 분석해 타입을 추천합니다

**버그 수정**
- Windows에서 일부 스크립트가 실행되지 않던 문제를 해결했습니다

**개선**
- 템플릿 통합이 npx 한 가지 경로로 통일되었습니다 (구 통합 스크립트는 지원 종료)
- 릴리스 노트 생성 로직이 모든 운영체제에서 동일하게 동작하도록 개선되었습니다

---

## [4.2.7] - 2026-07-10

**PR:** #468  

**새 기능**
- GitHub 작업을 github 스킬 하나로 통일했습니다
- 이슈 만들기를 github 스킬에서 바로 할 수 있습니다
- 댓글 수정과 삭제를 지원합니다
- 라벨을 기존 것 유지하며 하나만 추가하거나 뺄 수 있습니다
- 담당자를 기존 담당자 유지하며 추가하거나 뺄 수 있습니다
- PR 머지, 닫기, 상태 확인을 지원합니다

**개선**
- 이슈 관련 작업 시 어떤 기능을 쓸지 헷갈리던 점을 정리했습니다
- 배포 기능이 develop, main 외 다른 브랜치 구조도 지원합니다

---

## [4.2.6] - 2026-07-10

**PR:** #465  

**새 기능**
- 설치나 업데이트 시 예전 버전의 흔적을 자동으로 정리합니다.
- 예전에 저장한 설정이 새 위치로 자동으로 옮겨집니다.
- 여러 편집기 환경에서 정리가 한 번에 이뤄집니다.

**버그 수정**
- 정리 과정에서 다른 도구의 항목까지 지워지던 문제를 해결했습니다.

**개선**
- 예전 설정을 다시 등록할 필요 없이 그대로 이어서 쓸 수 있습니다.
- 정리 후 필요한 기능이 곧바로 다시 준비됩니다.

---

## [4.2.5] - 2026-07-10

**PR:** #463  

**개선**
- 여러 스킬 모음을 함께 쓸 때 이름이 겹쳐 일부 스킬이 로드되지 않던 문제를 해결했습니다
- 모든 스킬 이름을 pro- 로 통일해 어떤 환경에서도 충돌 없이 인식됩니다

**문서**
- 스킬 호출 방법 안내를 새 이름 기준으로 갱신했습니다

**기타**
- 스킬 이름이 변경되었습니다. 기존 커맨드는 더 이상 동작하지 않으니 플러그인을 다시 설치한 뒤 pro- 로 시작하는 새 이름으로 호출하세요

---

## [4.2.4] - 2026-07-09

**PR:** #461  

**새 기능**
- 스킬 커맨드가 projectops:issue 형태로 통일되었습니다
- 릴리스 노트 생성기를 선택할 수 있게 되었습니다
- 배포 브랜치를 별도로 지정할 수 있게 되었습니다
- CodeRabbit 없이도 changelog가 자동 생성됩니다

**개선**
- 통합 마법사가 npx 한 줄로 단일화되었습니다
- CodeRabbit 미사용 시 불필요한 설정 파일이 빠집니다
- 설정 파일이 새 위치로 자동 이전됩니다(기존 설정 보존)
- 릴리스 시 최대 10분 대기가 사라졌습니다

**기타**
- 프로젝트 이름이 projectops로 정리되었습니다

---

## [4.2.3] - 2026-07-09

**PR:** #454  

**버그 수정**
- 설치 마법사에서 방향키로 항목을 옮길 때 메뉴가 아래로 밀려나던 문제 해결

**개선**
- 처음 설치인지 업데이트인지 왜 그렇게 판단했는지 안내가 추가되었습니다

---

## [4.2.2] - 2026-07-09

**PR:** #453  

**개선**
- 범용(basic) 프로젝트에서는 해당 없는 배포 질문을 더 이상 묻지 않습니다
- 배포 방식을 물을 때 왜 필요한지 안내 문구가 함께 나옵니다
- 설치 마법사의 프로젝트 정보 화면 정렬이 깔끔하게 맞춰졌습니다

---

## [4.2.1] - 2026-07-09

**PR:** #452  

**새 기능**
- 배포 방식(서버·Vercel·없음)과 라이브러리 배포처를 각각 선택할 수 있습니다
- Vercel 배포 워크플로우가 새로 추가되었습니다
- 저장소 초기화가 별도 도구 없이 어떤 환경에서도 동작합니다

**개선**
- 배포/라이브러리 설정이 프로젝트 종류와 무관하게 자유롭게 조합됩니다
- 기존 배포 설정은 새 방식으로 자동 변환됩니다

---

## [4.1.3] - 2026-07-09

**PR:** #451  

**새 기능**
- 버전 관리 스크립트가 Python 기반으로 전환되어 Windows에서도 바로 실행됩니다
- 별도 도구(yq/jq) 설치 없이 버전 관리가 동작합니다

**개선**
- 릴리스 노트 길이 제한 도구가 독립 실행 파일로 분리되었습니다
- 템플릿 통합 시 새 스크립트 구성이 함께 설치됩니다

**문서**
- 배포/publish 방식 재설계 스펙 문서가 추가되었습니다

---

## [4.1.2] - 2026-07-09

**PR:** #450  

**새 기능**
- npm 패키지 자동 배포 워크플로우가 추가되었습니다 (선택 설치)
- 마법사에서 npm publish 포함 여부를 질문하고 설정을 기억합니다
- 이미 배포된 버전은 자동으로 건너뛰어 중복 배포를 방지합니다

---

## [4.1.1] - 2026-07-09

**PR:** #449  

**새 기능**
- React 배포 시 Next.js SSR 실행 옵션과 컨테이너 자동 재시작을 기본 지원합니다

**개선**
- 프로젝트 타입 설정이 하나의 목록으로 통일되어 중복 관리가 사라졌습니다
- next 타입이 react로 통합되어 Next.js 프로젝트도 react 하나로 관리됩니다
- 이전 형식 설정 파일은 명확한 전환 안내와 함께 감지됩니다

**문서**
- 마법사 첫 화면 개편 설계와 신규 CLI 계획 문서가 추가되었습니다
- 지원 타입·버전 관리 문서가 새 기준으로 정리되었습니다

---

## [4.0.4] - 2026-07-08

**PR:** #447  

**새 기능**
- 설치 마법사 첫 화면 새단장 — 배너·프로젝트 분석·AI 도구 상태를 한눈에 표시
- 배포 설정값을 전부 기본값/하나씩/골라서 입력하는 3가지 방식 지원
- 기존 워크플로우 충돌 시 백업 교체·참고용 추가·건너뛰기 선택 가능
- 모노레포에서 타입별 프로젝트 폴더를 자동으로 찾아 제안

**버그 수정**
- 재설치 시 앱 빌드 번호와 버전이 초기화되던 문제 해결
- Spring 배포 워크플로우에 설정 파일 경로가 비어 들어가던 문제 해결
- 템플릿 업데이트 시 호환성 주의사항이 안내되지 않던 문제 해결

**개선**
- 설치 완료 후 결과 요약과 다음 할 일 안내 추가
- 자동화(CI) 환경에서는 화면 출력을 한 줄로 간결화

---

## [4.0.3] - 2026-07-08

**PR:** #445  

**버그 수정**
- Windows에서 설치 마법사 메뉴 선택 시 멈추던 문제를 해결했습니다
- 버전 확인 명령이 정상적으로 버전을 표시하도록 고쳤습니다

---

## [4.0.2] - 2026-07-08

**PR:** #444  

**개선**
- 자동 검증 환경을 실제 지원 범위에 맞게 정비해 안정성을 높였습니다

---

## [4.0.1] - 2026-07-08

**PR:** #443  

**새 기능**
- 템플릿 통합·설치를 명령어 한 줄로 실행할 수 있게 되었습니다
- Windows·macOS·Linux 어디서든 동일하게 동작합니다

**개선**
- 세 운영체제에서 자동으로 동작을 검증하도록 안정성을 강화했습니다
- 설치 안내 문서를 더 쉬운 방식 중심으로 정리했습니다

---

## [3.0.195] - 2026-07-08

**PR:** #442  

**개선**
- AI 스킬(Claude·Cursor·Gemini·Codex 등)을 npx 한 줄로 설치·업데이트·제거할 수 있게 되었습니다

---

## [3.0.194] - 2026-07-08

**PR:** #441  

**개선**
- npx 한 줄로 템플릿을 통합할 수 있는 CLI 마법사를 추가했습니다

---

## [3.0.193] - 2026-07-08

**PR:** #440  

**개선**
- 템플릿 통합 마법사의 npx 전환 작업을 계속 진행했습니다

---

## [3.0.192] - 2026-07-08

**PR:** #435  

**문서**
- 릴리스 자동 배포 동작 방식에 대한 설명을 추가했습니다

---

## [3.0.191] - 2026-07-08

**PR:** #434  

**버그 수정**
- 릴리스 후 배포와 버전 정보 동기화가 자동으로 실행되지 않던 문제를 해결했습니다

---

## [3.0.190] - 2026-07-08

**PR:** #432  

**개선**
- 템플릿 통합 마법사의 npx 전환을 위한 기반 작업을 시작했습니다
- 브랜치 운영 방식을 develop/main 표준 구조로 정리했습니다

**문서**
- 브랜치 전략 전환 작업 내역을 문서로 정리했습니다

---

## [3.0.189] - 2026-07-08

**PR:** #431  

**개선**
- 배포 파이프라인이 새 브랜치 구조에서 안정적으로 동작하도록 정비했습니다
- 앱 배포 자동화가 예상치 못한 지점에서 멈추던 문제를 예방했습니다

**문서**
- 개발·배포 흐름 안내를 최신 구조에 맞게 다듬었습니다
- 프로젝트 통합 시 안내되는 초기 설정 절차를 명확히 정리했습니다
- 새 도구 준비를 위한 설계 자료를 추가했습니다

---

## [3.0.188] - 2026-07-07

**PR:** #430  

**새 기능**
- GitHub 연동 CLI 도구(`github_cli`) 상에 누락되어 있던 Actions 빌드/오류 실시간 조회(`actions`) 서브커맨드 구현 완비

**버그 수정**
- 보고서 결과 댓글 상에서 특수 기호 혼용으로 인해 터지던 Mermaid 그래프 문법 오류 긴급 패치 완료

**개선**
- 뷰포트 크기에 따른 가독성 저하를 예방하기 위해 가로형 흐름도(`flowchart LR`) 금지 및 수직 하강형(`flowchart TD`) 명세 완전 강제화
- Mermaid 파싱 실패를 유발하는 `subgraph` 명세 내 특수 문자 및 한글 혼용 전면 제한 및 가이드 문서화 수칙 공인

**문서**
- 이슈 본문 누락 방지 설계 및 완결 결과 정식 보고서 산출물 기록 보관

---

## [3.0.187] - 2026-07-07

**PR:** #429  

**새 기능**
- 이슈 수정 시 본문 파일을 직접 지정해 내용을 업데이트할 수 있게 되었습니다.
- 이슈 생성 시 본문 길이 정보가 함께 제공됩니다.

**버그 수정**
- 본문 파일이 없을 때 조용히 진행되던 동작을 수정해, 이제 명확한 오류로 안내합니다.
- 관련 도구 전반에서 동일한 오류 형식과 경로 정보가 일관되게 표시됩니다.

**문서**
- 릴리스 노트와 프로젝트 문서를 최신 버전 및 명칭으로 정리했습니다.

---

## [3.0.186] - 2026-07-07

**PR:** #429  

**새 기능**
- 이슈 본문을 사후에 안전하게 수정할 수 있는 `--body-file` 파라미터 추가
- GitHub 연동 도구를 통한 이슈 본문 사후 복구 기능 지원

**버그 수정**
- 이슈 생성 시 템플릿 파일 누락을 감지하고 조용히 빈 본문으로 생성되던 오류 해결

**문서**
- 이슈 본문 예외 검증 및 복구 설계 사양서 및 계획서 추가
- 표준 브랜치(develop/main) 전략 전환 완료 보고서 및 인수인계서 추가

---

## [3.0.182] - 2026-07-02

**PR:** #423  

**개선**
- 라이브러리 배포용 Spring 프로젝트에는 불필요한 서버 배포 워크플로우가 설치되지 않습니다

---

## [3.0.181] - 2026-06-28

**PR:** #421  

**버그 수정**
- 설정 입력 시 첫 글자가 중복으로 표시되던 문제 해결
- 입력한 글자를 지울 수 없던 문제 해결

**개선**
- 입력 칸에서 방향키·한글 입력이 자연스럽게 동작합니다

---

## [3.0.179] - 2026-06-27

**PR:** #419  

**버그 수정**
- macOS에서 설치 마법사가 중간에 종료되던 문제 해결
- macOS에서 버전을 자동으로 인식하지 못하던 문제 해결
- 설치 명령어 실행 시 첫 줄에 오류 메시지가 뜨던 문제 해결
- macOS에서 배포 환경설정 항목이 하나만 표시되던 문제 해결
- 설치 중단 시 임시 폴더가 남던 문제 해결

---

## [3.0.174] - 2026-06-27

**PR:** #417  

**버그 수정**
- 설치 명령어 실행 시 첫 줄에 오류 메시지가 뜨던 문제 해결

---

## [3.0.173] - 2026-06-27

**PR:** #416  

**버그 수정**
- macOS에서 버전을 자동으로 인식하지 못하던 문제 해결
- 설치 중단 시 임시 폴더가 남던 문제 해결

**개선**
- 설치 마법사 설정 처리 과정이 더 안정적으로 정리됨

---

## [3.0.170] - 2026-06-24

**PR:** #413  

**새 기능**
- 배포 설정 값마다 어디에 쓰이는지 함께 표시됩니다
- 설정 입력 방식을 전부 기본값·하나씩·골라서 중에 고를 수 있습니다
- 설정 미리보기에 설명과 예시, 기본값을 한눈에 보여줍니다
- 좁은 화면에서도 설정 화면이 깨지지 않게 자동으로 맞춰집니다

**버그 수정**
- 메뉴에서 긴 항목 선택 시 화면이 겹쳐 보이던 문제 해결
- 통합할 때 설정 설명과 예시가 안 보이던 문제 해결

---

## [3.0.163] - 2026-06-23

**PR:** #411  

**새 기능**
- 설치 마법사가 입력 항목마다 설명과 예시를 보여줍니다
- 헷갈리던 입력 항목 이름을 용도에 맞게 정리했습니다

**버그 수정**
- Windows에서 안내 문구가 깨지던 문제 해결
- macOS·Windows에서 마법사가 중단되던 문제 해결

**개선**
- 입력값이 어디에 쓰이는지 더 명확해졌습니다

---

## [3.0.161] - 2026-06-23

**PR:** #408  

**새 기능**
- iOS 앱을 App Store 심사까지 자동 제출할 수 있습니다
- 배포 범위를 3단계(업로드만/제출직전/심사제출)로 선택할 수 있습니다
- Flutter 프로젝트가 하위 폴더에 있어도 자동 배포가 동작합니다

**버그 수정**
- 안드로이드 배포가 실제로는 실패했는데 성공으로 표시되던 문제를 해결했습니다

**개선**
- iOS 배포 설정이 한 곳에서 일관되게 관리됩니다
- 배포 마법사에 배포 단계 안내가 추가되었습니다

---

## [3.0.159] - 2026-06-23

**PR:** #407  

**개선**
- 워크플로우 설정 마법사의 질문 방식이 더 단순해졌습니다
- 프로젝트 종류별 기본값을 자동으로 더 정확히 채웁니다
- 설정 질문 문구를 한곳에서 관리하도록 정리했습니다

**버그 수정**
- 기존 프로젝트 통합 시 설정 질문이 안 뜨던 문제 해결
- 일부 값이 잘못 채워지던 문제 해결
- Windows 환경에서 설정 자동 채움 오류 해결

---

## [3.0.149] - 2026-06-20

**PR:** #404  

**개선**
- 이슈를 만들면 담당자가 자동으로 지정됩니다
- 워크플로우 버전 동기화가 충돌 없이 자동으로 완료됩니다

---

## [3.0.146] - 2026-06-20

**PR:** #401  

**새 기능**
- 배포 스킬이 앱스토어 심사로 직결되는 저장소를 자동으로 알아보고, 릴리스 노트를 더 신중히 쓰도록 안내합니다
- 백엔드 저장소는 영향 없이 기존처럼 배포됩니다

---

## [3.0.144] - 2026-06-18

**PR:** #398  

**개선**
- 설정이 이미 있는데도 다시 묻던 문제를 해결했습니다

---

## [3.0.143] - 2026-06-18

**PR:** #397  

**버그 수정**
- Windows에서 설치 마법사가 프로젝트 이름을 자동으로 채우지 못하던 문제 해결

---

## [3.0.142] - 2026-06-17

**PR:** #394  

**문서**
- 이번 개선 내용을 정리한 문서를 추가했습니다

---

## [3.0.141] - 2026-06-17

**PR:** #393  

**새 기능**
- 설정 수정 시 현재 상태를 매번 다시 보여줍니다

**버그 수정**
- Windows에서 업데이트 중 멈추던 문제를 해결했습니다

**개선**
- 오류 안내 메시지를 더 명확하게 정리했습니다

---

## [3.0.137] - 2026-06-16

**PR:** #389  

**새로운 기능**
- 배포 워크플로우가 범용 SSH+Docker 방식으로 확대되어 다양한 서버 환경 지원
- SSH 인증 방식 선택 기능 추가 (비밀번호/키 기반)

**개선 사항**
- 선택적 워크플로우를 Nexus 라이브러리 배포와 GitHub Secret 백업으로 재구성
- 배포 가이드 및 문서 업데이트

**기타**
- 버전 3.0.132로 업데이트

---

## [3.0.132] - 2026-06-16

**PR:** #387  

**버그 수정**
- 다른 프로젝트에서 스킬 실행 시 발생하던 오류 해결
- 스킬이 설정 파일을 못 찾던 문제 해결

---

## [3.0.131] - 2026-06-15

**PR:** #385  

**개선**
- 설치 정보 확인 화면의 '수정하기'에서 시놀로지 포함 여부도 바꿀 수 있습니다

---

## [3.0.130] - 2026-06-15

**PR:** #384  

**개선**
- 설치 마법사에서 '예/아니오' 선택 순서가 항상 동일하게 표시됩니다
- 시놀로지 NAS 배포 관련 질문에 쉬운 설명을 추가했습니다

---

## [3.0.129] - 2026-06-15

**PR:** #383  

**개선**
- 설정 파일을 덮어쓸지 물을 때 '건너뛰기' 선택이 한눈에 보이도록 정리했습니다

---

## [3.0.128] - 2026-06-15

**PR:** #382  

**개선**
- 설치 마법사에서 같은 선택지가 두 번 보이던 화면을 정리했습니다
- 이미 설정된 프로젝트는 폴더 경로를 다시 묻지 않습니다
- 코드 리뷰 기능을 켤 때 무엇이 설정되는지 안내가 추가됐습니다

---

## [3.0.127] - 2026-06-15

**PR:** #380  

**개선**
- AI 작업 가이드 문서를 하나의 언어로 통일했습니다
- 작업 산출물 저장 위치를 일관되게 정리했습니다

---

## [3.0.126] - 2026-06-13

**PR:** #379  

**새 기능**
- 설치 마법사가 배포에 필요한 값을 직접 물어보고 자동으로 채워줍니다
- 포트·JDK 버전 등은 엔터만 누르면 프로젝트에 맞는 기본값이 들어갑니다
- 한 번 입력한 설정을 기억해 다음 설치 때 기본값으로 제안합니다

**개선**
- 설정 파일 위치를 자동으로 찾아 채워주어 수동 작업이 줄었습니다

---

## [3.0.125] - 2026-06-13

**PR:** #378  

**새 기능**
- 마법사 설치 시 배포 설정이 프로젝트에 맞게 자동으로 채워집니다
- 프로젝트 이름·포트·JDK 버전 등을 설치 중에 물어보고 적용합니다

**개선**
- 설치 마법사의 확인 단계 기본 선택이 더 편하게 바뀌었습니다
- 워크플로우 예시 값들이 일관되게 정리되었습니다

---

## [3.0.123] - 2026-06-13

**PR:** #377  

**개선**
- 설치 마법사가 각 단계를 더 친절하게 안내합니다
- 감지된 프로젝트 정보를 한눈에 요약해 보여줍니다
- 프로젝트 폴더를 물어볼 때 전체 경로를 함께 안내합니다
- 안내 문구의 표현을 일관되게 다듬었습니다

---

## [3.0.122] - 2026-06-12

**PR:** #375  

**개선**
- AI 코딩 도우미가 더 일관되고 정확한 결과를 내도록 개선
- 계획·분석·구현 단계마다 자체 검증을 강화해 품질이 균일해짐

---

## [3.0.121] - 2026-06-12

**PR:** #373  

**새 기능**
- 설치 마법사에서 PI 도구를 지원합니다
- PI 전문가 모드를 켜고 끌 수 있습니다

**개선**
- Windows와 macOS에서 모두 안정적으로 동작합니다

---

## [3.0.120] - 2026-06-12

**PR:** #371  

**개선**
- Windows에서도 마법사 메뉴를 방향키로 선택할 수 있습니다
- 메뉴 선택 화면이 macOS와 Windows에서 동일하게 동작합니다

**문서**
- 마법사 화살표 메뉴 사용법 가이드를 추가했습니다

---

## [3.0.119] - 2026-06-11

**PR:** #369  

**개선**
- AI 스킬 설치 상태를 더 알아보기 쉽게 표시합니다
- 스킬을 한 곳에 일관되게 설치하도록 단순화했습니다
- 설치 화면의 불필요한 선택 단계를 줄였습니다

---

## [3.0.118] - 2026-06-11

**PR:** #367  

**문서**
- 설치 안내 문서의 잘못된 항목을 바로잡았습니다
- 지원하는 AI 도구 목록을 최신 상태로 정리했습니다

---

## [3.0.117] - 2026-06-11

**PR:** #365  

**버그 수정**
- 설치 마법사에서 화살표를 누르면 갑자기 종료되던 문제 해결
- 일부 선택 화면이 옛 방식으로 남아있던 문제 해결
- 여러 경로 후보 중 고를 때 화살표로 선택할 수 있습니다

**개선**
- 모든 선택 화면을 화살표 이동 방식으로 통일했습니다
- Windows와 macOS에서 동일하게 동작하도록 정비했습니다

---

## [3.0.115] - 2026-06-11

**PR:** #364  

**새 기능**
- 설치 마법사가 한국어 설명으로 더 알아보기 쉬워졌습니다
- 설치할 항목을 먼저 고르고 필요한 것만 묻도록 개선했습니다
- 여러 종류가 섞인 프로젝트도 한 번에 인식합니다
- 설치 확인 화면에서 적용될 설정을 한눈에 볼 수 있습니다
- 메뉴를 화살표로 이동하고 Enter로 선택할 수 있습니다

**버그 수정**
- 이미 설정된 프로젝트가 종류 없음으로 잘못 인식되던 문제 해결
- 버전 정보가 초기화되던 문제 해결
- 메뉴에서 항목이 중복 표시되던 문제 완화

**개선**
- 설치 진행 순서가 더 자연스러워졌습니다
- Windows와 macOS에서 동일하게 동작하도록 정비했습니다

---

## [3.0.111] - 2026-06-11

**PR:** #362  

**버그 수정**
- 앱 빌드 댓글 명령어의 단어 순서가 달라도 정상 동작하도록 수정

---

## [3.0.110] - 2026-06-11

**PR:** #361  

**버그 수정**
- 배포 작업 후 임시 파일이 프로젝트에 남던 문제 해결
- 여러 작업을 동시에 돌릴 때 배포 노트가 섞이던 문제 해결

**개선**
- 배포 과정에서 작업 폴더가 깔끔하게 유지됩니다
- 여러 프로젝트가 한 폴더에 흩어진 구성에서도 버전 동기화가 동작합니다

---

## [3.0.109] - 2026-06-11

**PR:** #359  

**새 기능**
- 하위 폴더에 나뉘어 있는 프로젝트도 버전 관리가 가능해졌습니다
- 여러 종류의 프로젝트가 한 저장소에 함께 있어도 인식합니다

**버그 수정**
- 경로를 입력할 때 띄어쓰기 때문에 거부되던 문제 해결
- 일부 프로젝트에서 버전 동기화가 중간에 멈추던 문제 해결

**개선**
- 설정 과정에서 경로를 직접 지정할 수 있게 되었습니다

---

## [3.0.107] - 2026-06-10

**PR:** #357  

**버그 수정**
- Windows 설치 마법사에서 메뉴가 줄줄이 쌓이며 깨지던 문제 해결
- 항목 선택 중 입력 오류로 설치가 멈추던 문제 해결
- 여러 항목을 고를 때 입력한 번호만 정확히 선택되도록 수정

**개선**
- Windows 설치 마법사 메뉴 선택 방식이 더 안정적으로 동작합니다

---

## [3.0.103] - 2026-06-10

**PR:** #356  

**버그 수정**
- 여러 프로젝트 타입을 함께 사용할 때 일부 타입의 버전이 동기화되지 않던 문제 해결
- 여러 타입을 쓸 때 일부 배포 설정 선택지가 표시되지 않던 문제 해결

---

## [3.0.102] - 2026-06-09

**PR:** #355  

**새 기능**
- 한 저장소에 여러 프로젝트 타입을 함께 설정할 수 있습니다
- 템플릿 설치 시 타입을 여러 개 한번에 선택할 수 있습니다
- 여러 타입의 버전 파일이 한 번에 같이 동기화됩니다

---

## [3.0.101] - 2026-06-09

**PR:** #352  

**버그 수정**
- 템플릿 설치 화면에서 화살표 키로 항목을 고를 때 메뉴가 갑자기 닫히던 문제 해결

---

## [3.0.100] - 2026-06-09

**PR:** #350  

**새 기능**
- 앱 빌드 댓글에서 빌드할 브랜치를 직접 지정할 수 있습니다

---

## [3.0.98] - 2026-06-09

**PR:** #348  

**버그 수정**
- 업데이트 안내 문구가 길 때 앱 배포가 실패하던 문제를 해결했습니다

---

## [3.0.97] - 2026-06-08

**PR:** #346  

**버그 수정**
- Flutter 앱 빌드가 갑자기 실패하던 문제를 해결했습니다

---

## [3.0.96] - 2026-06-02

**PR:** #344  

**문서**
- 테스트케이스 작성 규칙을 더 명확하게 다듬었습니다

---

## [3.0.95] - 2026-06-02

**PR:** #343  

**새 기능**
- 구현 보고서에 기능 흐름도가 그림으로 표시됩니다
- 테스트케이스가 항목별 표 형식으로 더 보기 쉬워졌습니다

---

## [3.0.94] - 2026-06-02

**PR:** #342  

**문서**
- 최근 완료된 작업 내역을 정리한 보고서 문서 추가

---

## [3.0.93] - 2026-06-02

**PR:** #341  

**개선**
- 커밋·이슈·배포 확인 단계를 자동으로 건너뛰는 옵션 추가
- 같은 작업을 반복할 때 발생하던 마찰 감소

---

## [3.0.92] - 2026-06-02

**PR:** #339  

**버그 수정**
- 배포 PR 생성 시 릴리스 노트 본문이 누락되던 문제 해결

**개선**
- 커밋 메시지에 자동 서명·멘션이 끼어들지 않도록 차단 강화

---

## [3.0.90] - 2026-06-02

**PR:** #338  

**개선**
- 배포 시 릴리스 노트가 사라지는 현상을 자동으로 복구하도록 처리

---

## [3.0.87] - 2026-06-02

**PR:** #336  

**버그 수정**
- 잘못된 명령 입력 시 오류 안내가 보이지 않던 문제 해결
- 일부 환경에서 실행이 비정상 종료되던 문제 해결

**개선**
- 명령 도구 사용 시 더 친절한 안내 메시지 제공
- 자동 배포 동작이 더 안정적으로 진행됩니다

**문서**
- 도구 사용 가이드 일부 정정

---

## [3.0.85] - 2026-06-02

**PR:** #333  

**기타**
- SUH-DEVOPS-TEMPLATE 버전 관리 : docs : v3.0.86 릴리즈 문서 업데이트 (PR #335)
- changelog-deploy 워크플로우 본문 관리 책임 분리 (라벨 컨트랙트) : feat : 스킬이 본문 담아 만든 PR에 release-notes:ready 라벨 자동 부여, AUTO-CHANGELOG-CONTROL 워크플로우는 그 라벨이 있으면 본문 초기화 step 전체 skip해 race 본질 차단, gh_client.add_issue_labels 헬퍼 추가, 라벨 동기화 파일에 신규 라벨 등록 https://github.com/Cassiiopeia/SUH-DEVOPS-TEMPLATE/issues/334
- SUH-DEVOPS-TEMPLATE 버전 관리 : docs : v3.0.84 릴리즈 문서 업데이트 (PR #332)
- changelog-deploy deploy-status verdict 판정 race로 본문 반복 사라짐 : fix : 워크플로우 매칭을 name(라벨)에서 path(파일 식별자)로 변경(name 'AUTO UPDATE PROJECT CHANGELOG' 매칭 실패 근본 해결), workflow=null+PR 생성 120초 이내면 waiting_for_automerge 가드, AUTO-CHANGELOG-CONTROL 워크플로우 step 2에 body 비어있을 때 3회 retry로 GitHub API replication lag 대응 https://github.com/Cassiiopeia/SUH-DEVOPS-TEMPLATE/issues/331
- changelog-deploy deploy-status verdict 판정 race로 본문 반복 사라짐 : fix : 워크플로우 in_progress 시 has_summary=false여도 waiting_for_automerge로 판정해 race 가드 추가, SKILL.md 7단계 라우팅 표에 즉시 update-pr 호출 금지·60초 재확인 후 두 번 연속일 때만 fix 모드 진입 명시 https://github.com/Cassiiopeia/SUH-DEVOPS-TEMPLATE/issues/331
- changelog-deploy 릴리스 노트 사용자 승인 게이트 + 자동화 옵션 : docs : 첫 실행 자동화 제안 메시지 명확화(무엇을 자동화하는지·전환 방법 안내), 자동 모드 진행 메시지 친화화 https://github.com/Cassiiopeia/SUH-DEVOPS-TEMPLATE/issues/328
- SUH-DEVOPS-TEMPLATE 버전 관리 : docs : v3.0.82 릴리즈 문서 업데이트 (PR #330)
- _cli.py 서브커맨드 시그니처·JSON·문서화 표준 강화 : docs : 이슈 로컬 사본 추가 https://github.com/Cassiiopeia/SUH-DEVOPS-TEMPLATE/issues/329
- template_integrator 단일 선택 메뉴 인터랙티브 UI : docs : 이슈·구현 보고서 로컬 사본 추가 https://github.com/Cassiiopeia/SUH-DEVOPS-TEMPLATE/issues/326
- plan/analyze/implement 재설계 : docs : 구현 보고서 추가 https://github.com/Cassiiopeia/SUH-DEVOPS-TEMPLATE/issues/323
- skill 내부 py 실행 구조 MCP-style 표준화 및 OS 호환성 강건화 : docs : 작업완료 댓글·PR 본문 로컬 사본 추가 https://github.com/Cassiiopeia/SUH-DEVOPS-TEMPLATE/issues/322
- changelog-deploy 릴리스 노트 사용자 승인 게이트 + 자동화 옵션 : feat : deploy 5.5단계·fix 4.5단계 신규로 PR 생성 전 본문 표시 후 사용자 승인 받음, config로 자동/수동 모드 토글(글로벌+레포별 오버라이드), 첫 실행 시 자연어 자동화 제안 https://github.com/Cassiiopeia/SUH-DEVOPS-TEMPLATE/issues/328
- 멀티 프로젝트 타입 구현 계획서 추가 : docs : #302 17개 task plan
- 멀티 프로젝트 타입 지원 설계 문서 추가 : docs : #302 spec
- SUH-DEVOPS-TEMPLATE 버전 관리 : docs : v3.0.78 릴리즈 문서 업데이트 (PR #327)

---

## [3.0.86] - 2026-06-02

**PR:** #335  

*변경사항 정보 없음*

---

## [3.0.84] - 2026-06-02

**PR:** #332  

**기타**
- changelog-deploy deploy-status verdict 판정 race로 본문 반복 사라짐 : fix : 워크플로우 매칭을 name(라벨)에서 path(파일 식별자)로 변경(name 'AUTO UPDATE PROJECT CHANGELOG' 매칭 실패 근본 해결), workflow=null+PR 생성 120초 이내면 waiting_for_automerge 가드, AUTO-CHANGELOG-CONTROL 워크플로우 step 2에 body 비어있을 때 3회 retry로 GitHub API replication lag 대응 https://github.com/Cassiiopeia/SUH-DEVOPS-TEMPLATE/issues/331
- changelog-deploy deploy-status verdict 판정 race로 본문 반복 사라짐 : fix : 워크플로우 in_progress 시 has_summary=false여도 waiting_for_automerge로 판정해 race 가드 추가, SKILL.md 7단계 라우팅 표에 즉시 update-pr 호출 금지·60초 재확인 후 두 번 연속일 때만 fix 모드 진입 명시 https://github.com/Cassiiopeia/SUH-DEVOPS-TEMPLATE/issues/331
- changelog-deploy 릴리스 노트 사용자 승인 게이트 + 자동화 옵션 : docs : 첫 실행 자동화 제안 메시지 명확화(무엇을 자동화하는지·전환 방법 안내), 자동 모드 진행 메시지 친화화 https://github.com/Cassiiopeia/SUH-DEVOPS-TEMPLATE/issues/328

---

## [3.0.82] - 2026-06-02

**PR:** #330  

**New Features**
- 릴리스 노트 생성 후 사용자 승인 게이트 추가
- 인터랙티브 단일 선택 메뉴 UI 확장 (화살표 네비게이션, ESC 취소)
- 다중 프로젝트 타입 지원 계획 추가

**Documentation**
- 3-layer 아키텍처 설계 및 구현 보고서 추가
- 릴리스 노트 승인 게이트 설계 명세 추가
- 다중 프로젝트 타입 설계 및 계획 문서 추가
- 스킬 CLI 서브커맨드 표준화 및 인터랙티브 메뉴 UI 구현 계획 추가

**Chores**
- 플러그인 및 확장 버전 3.0.78로 업데이트
- README 버전 정보 업데이트
- 설정 파일에 자동 승인 옵션 추가

---

## [3.0.78] - 2026-06-01

**PR:** #327  

**새 기능**
- 메뉴 선택을 키보드로 빠르게 할 수 있도록 개선

**개선**
- Windows·macOS 모두에서 안정적으로 동작하도록 정리
- 기능을 영역별로 나눠 관리성·확장성 향상
- 작업 안내 메시지를 더 명확하게 표시

**문서**
- skill 작성·구조 가이드 정비
- 옛 표기 잔재 정리

---

## [3.0.74] - 2026-05-31

**PR:** #321  

**새 기능**
- GitHub 스킬에 레포 탐색, Actions Secret 관리, 여러 이슈 동시 조회 명령이 추가되었습니다

**개선**
- 스킬 문서의 즉석 Python 사용 안내를 재사용 CLI 명령 중심으로 정리했습니다
- GitHub API 명령의 반환 정보와 테스트 검증 범위를 확장했습니다

**문서**
- 신규 GitHub 서브커맨드 설계 기준과 전체 스킬 문서 검증 규칙이 추가되었습니다

---

## [3.0.73] - 2026-05-31

**PR:** #320  

**문서**
- 기능 확장 시 따를 설계 가이드 문서가 추가되었습니다

---

## [3.0.72] - 2026-05-31

**PR:** #319  

**개선**
- 배포 완료 확인 대기 시간이 더 짧아졌습니다

---

## [3.0.71] - 2026-05-31

**PR:** #318  

**개선**
- 배포 완료 확인이 더 빠르게 이뤄지도록 개선되었습니다

---

## [3.0.70] - 2026-05-31

**PR:** #317  

**개선**
- 배포 진행 상태를 한 번에 확인하는 기능이 추가되었습니다
- 배포 후 머지 상태 확인이 더 빠르고 안정적으로 동작합니다

---

## [3.0.68] - 2026-05-31

**PR:** #315  

**버그 수정**
- GitHub 스킬에서 토큰을 못 읽어 작업이 실패하던 문제 해결
- 설정 파일만 있으면 토큰을 자동으로 인식하도록 개선

**개선**
- GitHub 작업 도구 이름이 더 명확해졌습니다
- 설정 안내 문서가 더 알기 쉽게 정리됐습니다

---

## [3.0.63] - 2026-05-31

**PR:** #311  

**버그 수정**
- 일부 명령어가 다른 프로젝트에서 인식되지 않던 문제 해결
- 일부 환경에서 배포 과정이 중단되던 문제 해결

**개선**
- 작업 요청이 정해진 절차를 더 안정적으로 따르도록 개선
- 커밋 자동화 과정이 더 정확해졌습니다

**기타**
- 불필요한 로컬 인덱스 파일이 버전 관리에서 제외되었습니다

---

## [3.0.59] - 2026-05-28

**PR:** #307  

**기타**
- 버전 정보 표기를 최신 상태로 동기화했습니다.

---

## [3.0.59] - 2026-05-28

**PR:** #306  

**새 기능**
- GitHub Actions 실행 로그를 바로 조회할 수 있습니다

**개선**
- 스킬의 GitHub 연동 동작이 더 안정적으로 바뀌었습니다
- Windows와 macOS 양쪽에서 더 안정적으로 실행됩니다

**문서**
- 스킬 이름을 정리해 호출 오류가 발생하던 문제를 해결했습니다

---

## [3.0.57] - 2026-05-24

**PR:** #304  

**새 기능**
- worktree 생성 시 로컬 설정 파일(.env, 키 파일, 인증 파일 등) 자동 복사 기능 추가
- Spring 프로젝트를 GitHub Packages(Maven)에 자동 배포하는 CI/CD 워크플로우 추가

---

## [3.0.55] - 2026-05-22

**PR:** #303  

**새 기능**
- Spring Boot 무중단 배포 옵션 추가 (Traefik / Nginx 방식 선택 가능)

**개선**
- 배포 자동화 도구 안정성 향상

**문서**
- 무중단 배포 가이드 문서 추가
- Java 라이브러리 GitHub Packages 배포 설계 문서 추가
- 멀티 프로젝트 타입 지원 작업 문서 추가
- 스킬 명칭 정리 산출물 정리

**기타**
- Windows 환경 임시 파일 무시 처리

---

## [3.0.49] - 2026-05-19

**PR:** #300  

**? ??**
- ?? AI Skills ??? `suh-` ??? ??? ? ????? ?? ?? ?? (25? ??)

**??**
- Skills ?? ??? ? ??? ????? ?????? GitHub?? ???? ????? ??

---

## [3.0.48] - 2026-05-18

**PR:** #298  

**New Features**
- Firebase App Distribution 배포 설정 마법사(5단계 웹 UI) 추가
- GitHub Actions Secret 관리 기능 확장
- Codex 플러그인 마켓플레이스 지원 추가

**Bug Fixes**
- 테스트케이스 스킬 MD 파일 저장 경로 수정

**Documentation**
- Firebase 설정 마법사 사용 안내 업데이트
- Codex 플러그인 설치 가이드 추가

**Chores**
- 버전 업데이트 (3.0.42 → 3.0.48)
- 스킬 문서 경로 규칙 통일

---

## [3.0.42] - 2026-05-14

**PR:** #294  

**버그 수정**
- Flutter Android 배포 시 환경변수 파일이 비어 있던 문제 해결

---

## [3.0.41] - 2026-05-09

**PR:** #292  

**새 기능**
- Gemini CLI와 Codex CLI 스킬 설치 지원 추가
- 여러 에이전트 환경에서 스킬을 설치할 수 있도록 확장

**개선**
- worktree 생성 시 필요한 로컬 설정 파일 누락 방지 강화
- 로컬 설정 파일 후보를 확인하고 선택 복사하도록 개선
- 복사하지 않은 후보를 마지막에 확인할 수 있도록 개선

**문서**
- 멀티 에이전트 설치 방식 안내 추가
- worktree 로컬 파일 복사 기준과 보고서 갱신

---

## [3.0.37] - 2026-05-08

**PR:** #289  

**버그 수정**
- Windows 환경에서 이슈 스킬 실행 오류 해결

---

## [3.0.36] - 2026-05-05

**PR:** #287  

**개선**
- worktree 생성 시 민감 파일을 프로젝트 타입에 무관하게 자동 복사하도록 개선

**문서**
- init-worktree 민감 파일 복사 로직 개선 보고서 추가
- 민감 정보 마스킹 규칙 강화 보고서 추가

---

## [3.0.33] - 2026-05-01

**PR:** #285  

**버그 수정**
- 문서 작성 시 실제 DB 계정명이 노출되던 문제 해결
- 마스킹 처리 시 의미 없는 별표(`***`) 대신 명명된 플레이스홀더를 사용하도록 개선

**개선**
- 문서 저장 전 민감정보 자동 검토 범위를 plan, analyze, ppt 스킬까지 확대

---

## [3.0.32] - 2026-04-25

**PR:** #283  

**개선**
- GitHub 스킬 동작 안정성 개선 (PAT 인식, 레포 자동 감지, 워크트리 환경 대응 등 5건)
- config 설정 파일 구조 단일화 및 Git 컨텍스트 확인 방식 표준화

**문서**
- GitHub 스킬 개선 시리즈 구현 보고서 5건 추가
- config 통합 및 Git 컨텍스트 프로토콜 보고서 추가
- 불필요한 plan 문서 정리

---

## [3.0.29] - 2026-04-25

**PR:** #282  

**새 기능**
- GitHub 스킬에서 레포 탐색(explore) 기능 추가 — 내 레포 목록, Org 레포 목록, 단일 레포 상세(README·언어 구성·최근 커밋) 조회 가능

**개선**
- GitHub 스킬 트리거 발화 확장 — 레포 탐색 관련 요청에도 스킬이 정확히 호출되도록 개선

---

## [3.0.28] - 2026-04-24

**PR:** #280  

**버그 수정**
- github 스킬에서 다른 레포 작업 요청 시 현재 레포로 잘못 감지하는 문제 해결
- Windows 환경에서 이슈 조회 시 발생하던 Python 파이프 오류 해결
- 한글이 포함된 브랜치명으로 PR 생성 시 422 오류 해결
- github 스킬이 config 파일을 찾지 못하고 플러그인 캐시를 탐색하던 문제 해결

**개선**
- github 스킬 트리거 키워드 강화 — PR 생성·이슈 댓글 등 GitHub 작업 요청 시 더 정확하게 스킬 호출
- 멀티 레포 환경에서 대상 레포를 arguments로 명시하는 흐름 추가
- PR 생성 시 remote 브랜치 존재 여부 사전 확인 단계 추가
- config 파일 접근 방식 명확화 — Search·find 탐색 대신 Read tool 직접 사용 원칙 문서화

---

## [3.0.27] - 2026-04-24

**PR:** #279  

**?? ??**
- ?? ??? ???? GitHub ?? ? ?? ???? ?? ???? ?? ??
- Windows ???? GitHub API ?? ?? ? ?? ?? ?? ??
- ?? ?????? PR ?? ? 422 ?? ?? ?? ??
- ?? ?? ?? ?? ?? ??? ??? ??? ???? ?? ??

**??**
- GitHub ?? ??(PR ??, ??, ?? ?? ?) ? ?? ?? ??? ??? ??
- ?? ?? ?? ?? ?? ???? ?? ??

---

## [3.0.25] - 2026-04-24

**PR:** #274  

**버그 수정**
- issue 스킬로 처음 설정 파일을 만들 때 다른 스킬(github, commit, changelog-deploy, report)이 설정을 읽지 못하던 문제 해결

---

## [3.0.24] - 2026-04-24

**PR:** #273  

**버그 수정**
- Windows 환경에서 배포 시 PR 본문 한글이 깨지는 문제 해결
- 배포 스킬의 인증 토큰 읽기 오류 수정

---

## [3.0.23] - 2026-04-24

**PR:** #271  

**??**
- ?? ?? ??? ??? ???? ?? ??? ??
- ?? ?? ?? ? ??? ? ?? ???? ?? ?? ?? ??

**??**
- ?? ?? ????? ?? ?? ?? ??, ?? ???? ??

---

## [3.0.21] - 2026-04-24

**PR:** #270  

**새 기능**
- github skill로 PR 생성 시 제목·본문 자동 규칙 적용 (이모지·태그 제거, 이슈 링크 추가)

**버그 수정**
- Windows 환경에서 Python 실행 오류 해결

---

## [3.0.19] - 2026-04-24

**PR:** #266  

**버그 수정**
- Windows/macOS 환경에서 GitHub 댓글·이슈·PR 생성 시 한국어·이모지 포함 내용이 전송 실패하던 문제 해결

---

## [3.0.18] - 2026-04-22

**PR:** #265  

**문서**
- Skills 목록 24종에서 25종으로 업데이트
- 이슈 #252, #255 구현 완료 보고서 추가

---

## [3.0.17] - 2026-04-22

**PR:** #264  

**새 기능**
- macOS/Linux/Windows 모두 지원하는 SSH 접속 기능 추가

**문서**
- ssh 스킬 크로스플랫폼 구현 완료 보고서 추가

---

## [3.0.15] - 2026-04-22

**PR:** #263  

**새 기능**
- SSH로 원격 서버에 접속해 명령을 실행하고 결과를 확인하는 스킬 추가 (AWS EC2, 시놀로지 NAS, Linux 서버 등 범용 지원)
- 비밀번호 인증과 PEM 키 인증 방식 모두 지원
- 여러 서버를 설정 파일에 등록해두고 이름으로 선택하는 기능 지원

**문서**
- Skills 가이드 및 README에 ssh 스킬 설명 추가

---

## [3.0.14] - 2026-04-22

**PR:** #261  

**새 기능**
- deploy PR 본문에 릴리스 노트가 먼저 작성된 경우 워크플로우가 덮어쓰지 않도록 보호 기능 추가

**버그 수정**
- 스킬 커밋 메시지 템플릿에 이모지·태그가 포함되던 문제 수정

**개선**
- /commit 스킬이 별도 파일 없이 브랜치명에서 이슈 번호를 자동 추출하도록 구조 단순화
- 스킬 간 임시 컨텍스트 파일(.suh-template/context/) 의존성 제거

**문서**
- 커밋 메시지 이모지·태그 금지 규칙 문서화

---

## [3.0.8] - 2026-04-22

**PR:** #258  

**개선**
- 여러 레포 사용 환경에서 이슈 등록 시 현재 작업 중인 레포를 자동으로 인식하도록 개선

**버그 수정**
- 이슈 본문에 줄바꿈이 포함될 때 내용이 깨지는 문제 해결
- 이슈 라벨 '작업 전' 띄어쓰기 오류로 라벨이 중복 생성되는 문제 해결

---

## [3.0.4] - 2026-04-22

**PR:** #254  

**버그 수정**
- issue 스킬에서 동일한 이슈가 여러 개 중복 생성되는 문제 해결

---

## [3.0.3] - 2026-04-22

**PR:** #253  

**문서**
- Skills 목록이 24종으로 업데이트되어 실제 제공 스킬과 문서가 일치
- changelog-deploy, github, skill-creator 스킬 설명 및 사용법 추가
- 개발 사이클 흐름도에 배포 단계가 반영되어 전체 워크플로우 파악 가능
- changelog-deploy 스킬의 배포 여부 판단 로직 개선

---

## [3.0.1] - 2026-04-21

**PR:** #249  

**새 기능**
- Config 설정 파일이 글로벌 단일 파일 구조로 통합되어 관리가 편리해짐
- PAT와 저장소 정보를 하나의 글로벌 설정 파일로 일괄 관리 가능

**개선**
- 프로젝트 문서 전면 개편 및 프로젝트 가치 재정의로 가독성 향상

---

## [2.9.26] - 2026-04-21

**PR:** #248  

**새 기능**
- skill-creator 스킬 추가 — CREATE / REVIEW / IMPROVE 3가지 모드로 스킬 생성·리뷰·개선 지원 (10개 파일)
- changelog-deploy 스킬에 skill-creator 통합 및 deploy·changelogfix 병합 지원

**개선**
- Skills config 처리 방식 전환 — Python CLI 의존 제거, agent가 Read/Write 툴로 직접 config 처리
- GitHub API 호출을 curl 직접 호출로 전환, OS별 홈디렉토리 감지 표준화

**문서**
- CLAUDE.md 1058줄 → 339줄 압축, 핵심 정보만 유지
- common-rules.md에 이슈 MD 파일명 규칙·hotfix 예외·GitHub API 에러 표 추가
- config-rules.md 신규 추가 — config 경로·스키마·읽기/쓰기 표준 정의
- 문서 폴더 정리 — .issue/.report 문서를 docs/suh-template로 이동, TMP 파일 정리
- deploy 스킬 릴리스 노트 작성 기준 추가, common-rules curl ssl-no-revoke 가이드 추가

---

## [2.9.24] - 2026-04-20

**PR:** #242  

**버그 수정**
- `create-issue` 호출 시 GITHUB_PAT 환경변수 미전달로 missing_pat 에러 발생 문제 수정 — `_get_pat()`에 config 파일 자동 폴백 로드 추가로 환경변수 없이도 PAT 자동 인식
- `template_integrator.sh` 플러그인 업데이트 시 config.json 소실 문제 수정 — 업데이트 전후 캐시 경로 비교 후 이전 설정 자동 마이그레이션 (일반/FORCE 모드 모두 적용)

**문서**
- 이슈 #230 #232 #234 #235 #236 #238 구현 보고서 추가

---

## [2.9.22] - 2026-04-20

**PR:** #239  

**버그 수정**
- 플러그인으로 설치된 프로젝트에서 `suh_template` 모듈을 못 찾는 문제 수정 — SCRIPTS_PATH 자동 탐지 로직 추가 (로컬 scripts/ 우선, 없으면 Claude 플러그인 캐시에서 탐색)
- `create-issue` 호출 시 존재하지 않는 라벨 전달로 GitHub API 422 에러 발생 문제 수정 — 이슈 생성 전 레포 라벨 목록 사전 조회 및 필터링
- `deploy`·`changelogfix` 스킬에서 `gh` CLI 의존성 제거 — `suh_template CLI`의 `list-prs`, `create-pr`, `update-issue`로 전면 교체
- `python3` 하드코딩으로 Windows 호환성 깨지는 문제 수정 — PYTHON 변수 폴백 패턴 적용
- 플러그인 업데이트 시 `config.json` 소실 문제 수정 — 이전 버전 캐시에서 자동 마이그레이션

**기타**
- 이슈 파일 추가 및 Cursor 메타 파일·임시 다운로드 폴더 gitignore 등록

---

## [2.9.21] - 2026-04-20

**PR:** #237  

**버그 수정**
- 플러그인으로 설치된 프로젝트에서 `suh_template` 모듈을 못 찾는 문제 수정 — SCRIPTS_PATH 자동 탐지 로직 추가 (로컬 scripts/ 우선, 없으면 Claude 플러그인 캐시에서 탐색)
- `create-issue` 호출 시 존재하지 않는 라벨 전달로 GitHub API 422 에러 발생 문제 수정 — 이슈 생성 전 레포 라벨 목록 사전 조회 및 필터링
- `python3` 하드코딩으로 Windows 호환성 깨지는 문제 수정 — PYTHON 변수 폴백 패턴으로 크로스 플랫폼 호환성 적용
- 플러그인 업데이트 시 `config.json` 소실 문제 수정 — 업데이트 후 이전 버전 캐시에서 자동 마이그레이션

**기타**
- 이슈 파일 추가 및 Cursor 플러그인 메타 파일, 임시 다운로드 폴더 gitignore 등록

---

## [2.9.19] - 2026-04-19

**PR:** #231  

**새 기능**
- deploy, changelogfix 스킬 추가 — main push 후 deploy PR 생성·릴리스 노트 자동 작성·automerge까지 원스텝으로 처리
- Cursor Skills user/project scope 분리 설치 지원 (`~/.cursor/skills/` 또는 `.cursor/skills/`)
- Cursor Skills 설치 소스 선택 지원 (원격 repo 최신 버전 또는 로컬 `skills/` 폴더)

**개선**
- IDE Skills 통합 상태 표시 개선 — Claude Code·Cursor 각 scope별 설치 버전과 최신 여부를 설치 진입 시 한눈에 표시
- 삭제 시 대상 경로(플러그인 data 디렉토리 포함)를 명시적으로 출력
- 업데이트 메뉴에서 이미 최신 버전인 경우 "이미 최신 — 재적용" 레이블로 구분

**버그 수정**
- Synology 워크플로우 포함 여부 재질문 버그 수정 — Agent Skill 설치(모드 5) 선택 시에도 Synology 질문이 뜨던 문제 해결
- `_remove_claude_plugin_data` 불필요한 "없음(정상)" 로그 메시지 제거

**문서**
- common-rules 커밋 컨벤션 예시 수정 (이모지+태그 제거)

---

## [2.9.18] - 2026-04-19

**PR:** #229  

**새 기능**
- `deploy` 스킬 추가 — main push 후 deploy PR 자동 생성, 릴리스 노트 즉시 작성으로 CodeRabbit 10분 대기 없이 automerge 진행
- `changelogfix` 스킬 추가 — deploy PR automerge 실패 시 PR 재생성으로 워크플로우 재트리거하는 복구용 스킬

**개선**
- `common-rules.md`에 AI 행동 강제 원칙 추가 — 확인 없는 커밋/이슈생성 금지, 이슈 이모지 컨벤션 명문화, 이슈 등록 순서 강제

---

## [2.9.15] - 2026-04-19

**PR:** #226  

**기타**
- 📄[문서][README/Docs] SUH-DEVOPS-TEMPLATE 전체 문서 개편 및 프로젝트 가치 재정의 : chore : 통합 스크립트 docs/suh-template gitignore 제거 + 이슈 파일 추가 https://github.com/Cassiiopeia/SUH-DEVOPS-TEMPLATE/issues/227
- 📄[문서][README/Docs] SUH-DEVOPS-TEMPLATE 전체 문서 개편 및 프로젝트 가치 재정의 : docs : README 재구성·가치 어필 강화, SKILLS.md /commit 스킬 추가 및 개발 사이클 플로우 업데이트 https://github.com/Cassiiopeia/SUH-DEVOPS-TEMPLATE/issues/227
- ⚙️[기능개선][Skills] commit 스킬 superpowers 원칙 준수 개선 : feat : commit 스킬 신규 생성, docs/suh-template 공개 전환, 커밋 컨벤션·민감정보 마스킹 규칙 추가 https://github.com/Cassiiopeia/SUH-DEVOPS-TEMPLATE/issues/225

---

## [2.9.14] - 2026-04-19

**PR:** #224  

**New Features**
- 자동 이슈 컨텍스트 기반 커밋 메시지 생성 및 커밋 기능 추가
- 이슈 정보 및 커밋 템플릿 로컬 저장 기능 추가

**Documentation**
- 커밋 메시지 컨벤션 표준화 및 스킬 라우팅 가이드 추가
- 버전 업데이트 (v2.9.14)

**Chores**
- 로컬 생성 파일 저장 경로 통합 (`docs/suh-template/`)
- 다양한 스킬 문서 및 초기화 스크립트 개선

---

## [2.9.9] - 2026-04-07

**PR:** #215  

**Chores**
- 애플리케이션 버전을 2.9.9로 업데이트했습니다.
- Cassiiopeia 플러그인 버전을 2.9.8로 업데이트하고 소스 참조 방식을 개선했습니다.

---

## [2.9.8] - 2026-04-07

**PR:** #213  

**Chores**
- 플러그인 및 앱 버전 업데이트 (v2.9.6 / v2.9.8)
- 내부 계획 문서 정리

**Documentation**
- README의 최신 버전 정보 업데이트

**Improvements**
- Issue Mode에서 생성된 이슈를 마크다운 파일로 자동 저장
- 이슈 템플릿 형식 및 서식 규칙 개선

---

## [2.9.6] - 2026-04-03

**PR:** #211  

**새로운 기능**
- 플러그인이 Cassiiopeia 마켓플레이스에 등록되어 마켓플레이스를 통해 검색 및 설치 가능해졌습니다.
- 플러그인 메타데이터가 공식화되었으며, DevOps 자동화 관련 19개 이상의 스킬 정보가 추가되었습니다.

**Chores**
- 내부 명령 문서가 재구성되었습니다.

---

## [2.8.1] - 2026-03-10

**PR:** #201  

**새로운 기능**
- Synology NAS에 GitHub 시크릿 자동 업로드 워크플로우 추가
- iOS TestFlight 빌드 상태 보고 및 진행 상황 추적 개선

**문서**
- Synology 워크플로우 지원 관련 설명서 업데이트

**Chores**
- 버전 2.8.1로 업그레이드
- Flutter 빌드 도구 설치 안정성 향상

---

## [2.7.28] - 2026-02-14

**PR:** #196  

**New Features**
- 이슈 자동 작성 기능 추가: GitHub 이슈 제목과 본문을 자동 생성하고 로컬에 저장
- Git 워크트리 초기화 개선: 원격 브랜치 자동 감지 및 추적 브랜치 생성
- 설치 대상 선택 옵션 추가: `--target` 옵션으로 Claude/Cursor 명령어 선택 설치 가능

**Documentation**
- 배포 및 템플릿 통합 가이드 업데이트

**Chores**
- .issue 폴더를 .gitignore에 추가하여 자동 생성 파일 제외
- 버전 업데이트 (v2.7.20 → v2.7.28)

---

## [2.7.20] - 2026-02-04

**PR:** #191  

**새 기능**
- 버전이 v2.7.20으로 업데이트되었습니다.

**개선사항**
- 빌드 프로세스 및 내부 코드 관리가 개선되었습니다.

---

## [2.7.18] - 2026-02-04

**PR:** #190  

**버그 수정**
- Ruby 3.4+ 호환성 개선으로 문자열 처리 안정성 강화

**변경사항**
- Fastlane 버전을 2.225에서 2.228로 업데이트하여 Ruby 3.4+ 공식 지원
- 버전을 2.7.18로 업데이트

---

## [2.7.17] - 2026-02-04

**PR:** #188  

**Documentation**
- 다양한 플랫폼의 CI/CD 워크플로우 문서 개선 및 정리
- GitHub Secrets 섹션 레이블 및 설명 표준화
- 필수 및 선택적 시크릿 구성 요소 명확화

**Chores**
- 애플리케이션 버전을 2.7.17로 업데이트
- 빌드 번호 증가

---

## [2.7.16] - 2026-02-04

**PR:** #187  

**Chores**
- 버전 업데이트: v2.7.15 → v2.7.16
- 빌드 워크플로우 최적화 및 키 관리 체계 개선
- 빌드 트리거 메커니즘 단순화 및 안정성 강화

**Documentation**
- 빌드 트리거 프로세스 문서 업데이트
- 빌드 진행 상황 및 결과 표시 방식 개선

---

## [2.7.15] - 2026-02-04

**PR:** #185  

**Chores**
- 버전을 2.7.15로 업데이트했습니다.
- 빌드 인프라를 현대화하고 워크플로우를 최적화했습니다.
- README 문서를 갱신하고 프로젝트 URL 정보를 추가했습니다.

---

## [2.7.12] - 2026-01-28

**PR:** #183  

**새로운 기능**
- 커스텀 브랜치 매개변수를 통한 미리보기 워크플로우 지원 추가
- 고급 명령어로 커스텀 브랜치 제어 가능 (build, destroy, status)

**개선 사항**
- 기존 폴더를 삭제하지 않고 보존하는 더 안전한 파일 처리 방식 적용
- 브랜치명 처리 로직 개선으로 특수문자 포함 브랜치명 직접 사용 지원

**버전**
- v2.7.9에서 v2.7.12로 업데이트

---

## [2.7.9] - 2026-01-27

**PR:** #179  

**새로운 기능**
- Git 워크트리 생성 시 설정 파일 자동 복사 기능 추가
- GitHub Projects 동기화 성능 최적화를 위한 캐싱 메커니즘 추가

**버그 수정**
- Windows 환경에서 UTF-8 인코딩 및 경로 처리 개선
- 이슈 처리 워크플로우 최적화

**Chores**
- 버전 업데이트 (v2.7.7 → v2.7.9)

---

## [2.7.7] - 2026-01-25

**PR:** #177  

**버그 수정**
- 템플릿 통합 로직을 개선하여 선택적 옵션의 기본값을 명확히 설정했습니다.
- 템플릿 옵션 저장 프로세스를 안정화하여 모든 필수 경로에서 설정이 제대로 저장되도록 개선했습니다.

**기타**
- 버전을 v2.7.7로 업데이트했습니다.

---

## [2.7.6] - 2026-01-25

**PR:** #176  

**New Features**
- 템플릿 설정 폴더 자동 복사 기능 추가

**Improvements**
- 템플릿 통합 워크플로우 개선
- 버전 관리 및 메타데이터 정확성 향상

**Chores**
- 버전 업데이트 (v2.7.4 → v2.7.6)
- 문서 배지 업데이트

---

## [2.7.4] - 2026-01-24

**PR:** #173  

**New Features**
- /init-workflow 명령어를 통해 브랜치 이름 기반 Git 워크트리 자동 생성 지원
- 존재하지 않는 브랜치는 자동으로 생성되며, 특수문자를 안전하게 처리하여 폴더명 자동 생성

**Documentation**
- 워크트리 관리 도구 및 워크플로우 사용 가이드 문서 추가

**Chores**
- 버전 업데이트 (v2.7.4)

---

## [2.7.3] - 2026-01-22

**PR:** #171  

**새로운 기능**
- GitHub Projects 동기화 시스템이 동적 URL 기반 설정을 지원하여 더 유연한 프로젝트 관리 가능
- 여러 워크플로우에 런타임 구성 옵션 추가로 빌드 및 배포 자동화 커스터마이징 향상

**개선 사항**
- 워크플로우 에러 핸들링 및 검증 강화로 문제 진단 용이
- 다양한 프로젝트 유형의 CI/CD 파이프라인 안정성 개선

**문서**
- GitHub Projects 동기화 가이드 및 워크플로우 주석 표준 문서 추가

---

## [2.7.1] - 2026-01-22

**PR:** #169  

**New Features**
- 이슈 라벨 체계가 개편되었으며, 새로운 라벨(담당자확인, 작업완료, 보류)이 추가되었습니다.
- 주요 변경사항을 추적하는 Breaking Changes 관리 시스템이 도입되었습니다.

**Documentation**
- 이슈 자동화 및 GitHub Projects 동기화 설명서가 업데이트되었습니다.

**Chores**
- 버전이 2.7.1로 업데이트되었습니다.

---

## [2.6.22] - 2026-01-21

**PR:** #165  

**신규 기능**
- GitHub Projects 상태를 이슈 레이블로 자동 동기화하는 마법사 추가
- Flutter 배포 마법사에 사용자 정의 Secrets 관리 기능 추가
- GitHub Secrets 변환 도구 UI 추가
- Flutter CI 워크플로우로 자동 코드 분석 및 플랫폼별 빌드 검증 지원

**문서**
- GitHub Projects Sync 완벽 설치 및 운영 가이드 추가

**유지보수**
- Xcode 버전 업데이트 (26.0)
- 시스템 버전 정보 업데이트 (v2.6.22)

---

## [2.6.9] - 2026-01-19

**PR:** #161  

**Chores**
- 버전이 2.6.9로 업데이트되었습니다.
- 빌드 및 배포 구성이 개선되었습니다.

---

## [2.6.8] - 2026-01-19

**PR:** #158  

**개선 사항**
- 배포 환경 설정을 통합하여 포트 및 컨테이너 관리 단순화
- 헬스 체크 로직 강화 및 배포 구성 유연성 증대

**제거된 기능**
- Spring Boot Synology 무중단(Blue/Green) 배포 워크플로우 삭제

**개선**
- 프로젝트 유형 자동 감지 알고리즘 최적화

**문서**
- 배포 가이드 및 워크플로우 문서 업데이트

**기타**
- 버전 2.6.6 → 2.6.8 업데이트

---

## [2.6.6] - 2026-01-14

**PR:** #155  

**새로운 기능**
- Flutter 빌드 명령어 다양화: 앱 빌드, APK 빌드, iOS 빌드 독립 실행 지원
- 워크플로우 진행 상황 실시간 추적 및 댓글 업데이트 기능 추가

**문서**
- 종합적인 문서 체계 확충: 버전 관리, 변경 로그 자동화, PR 미리보기, 이슈 자동화, 문제 해결 가이드
- README 구조 개선 및 기능별 설명 재구성

**개선사항**
- 버전 업그레이드: v2.6.6
- Xcode 버전 업데이트: 16.3 → 16.4
- 자동 버전 섹션 마커 개선

---

## [2.6.0] - 2026-01-12

**PR:** #148  

**새로운 기능**
- Python 프로젝트를 위한 CI/CD 워크플로우 추가
- Synology 배포 환경에서 PR/이슈 기반 프리뷰 환경 생성 기능 추가
- Spring 프로젝트 프리뷰 워크플로우를 PR 및 이슈 모두 지원하도록 확장

**개선 사항**
- 환경 변수 설정의 유연성 향상 (ENV_FILE 또는 ENV 선택 지원)
- 상태 확인 및 배포 모니터링 기능 강화

**문서**
- Flutter 테스트 빌드 트리거 가이드 업데이트

---

## [2.5.3] - 2026-01-09

**PR:** #143  

**새로운 기능**
- Synology NAS 배포 지원 추가
- 포괄적인 Synology 배포 가이드 문서 추가 (Docker, SSH, SMB 구성 포함)

**개선사항**
- 워크플로우의 Google 서비스 파일 처리 안정성 향상

**문서**
- 민감 정보 마스킹 예시 수정
- 버전 2.5.3으로 업데이트

---

## [2.5.0] - 2026-01-08

**PR:** #140  

**New Features**
- Play Store 및 TestFlight 마법사가 v1.1.0으로 업그레이드
- ZIP, JSON, TXT 형식으로 설정 내보내기/가져오기 기능 추가
- 모든 시크릿 일괄 복사 기능 추가
- 단계 표시기 클릭을 통한 직접 네비게이션 기능 추가

**Bug Fixes**
- 키스토어 처리 및 파일 잠금 상황 개선
- Android SDK 검색 및 자동 설정 플로우 개선
- Gradle 서명 설정 경로 해석 개선

**Chores**
- 템플릿 통합 로직 및 워크플로우 최적화
- 버전 2.5.0으로 업그레이드

---

## [2.4.4] - 2026-01-07

**PR:** #137  

**새로운 기능**
- Flutter CI/CD 자동화 시스템 출시: Android Play Store와 iOS TestFlight 배포를 위한 완벽한 마법사 도구 추가
- 서명 키, 키스토어, 보안 구성 자동 생성 및 설정 기능
- Git 작업의 신뢰성 향상: 경합 조건 방지를 위한 재시도 메커니즘 추가

**문서**
- Flutter CI/CD 시스템 전체 가이드 및 워크플로우 문서 추가
- Play Store 및 TestFlight 마법사 사용 설명서 제공
- 테스트 빌드 트리거 워크플로우 가이드 추가

**기타**
- 버전 2.4.2 → 2.4.4 업데이트

---

## [2.4.2] - 2026-01-05

**PR:** #135  

**문서화**
- 민감 정보 마스킹 지침 추가: API 키, 비밀번호, 토큰 등의 마스킹 규칙 및 올바른 마스킹 예시 포함

**개선 사항**
- 자동화 워크플로우 안정성 강화 (race condition 방지)
- PowerShell 호환성 개선

**기타**
- 버전 업데이트 (v2.4.2)

---

## [2.4.0] - 2026-01-03

**PR:** #131  

**New Features**
- PR 미리보기 배포 프로세스에 실시간 진행 상황 추적 시스템 추가
- 배포 피드백 개선으로 빌드, 도커, 배포 각 단계의 소요 시간 표시
- 향상된 오류 메시지로 문제 발생 위치 명확화

**Bug Fixes**
- 배포 중 상태 검사 개선으로 서비스 가용성 확인 신뢰도 향상

**Chores**
- 버전 업데이트 (2.4.0)

---

## [2.3.1] - 2026-01-03

**PR:** #130  

**신규 기능**
- Spring Boot 프로젝트용 PR 프리뷰 환경 자동화 워크플로우 추가

**문서**
- Spring Boot 테스트 생성기 가이드 추가

**기타**
- 버전 2.3.1로 업데이트

---

## [2.3.0] - 2026-01-02

**PR:** #128  

**New Features**
- TestFlight 마법사에 Step Indicator 클릭 기능과 호버 효과 추가
- Template Integrator에 Custom Command 설치 모드 추가 지원
- PR 자동 병합 워크플로우 개선으로 더욱 안정적인 통합 지원

**Documentation**
- 개발 워크플로우 및 명령 가이드 업데이트

**Chores**
- 버전 2.3.0 릴리스

---

## [2.2.10] - 2025-12-12

**PR:** #116  

**New Features**
- 블루/그린 배포 전략을 통한 무중단 CI/CD 파이프라인 구현
- Docker 기반 자동화된 빌드 및 원격 배포 오케스트레이션 추가

**Chores**
- 버전을 2.2.10으로 업데이트
- 프로젝트 관련 설정 파일 업데이트

---

## [2.2.9] - 2025-12-12

**PR:** #115  

**Documentation**
- 구현 보고서 작성 가이드 및 템플릿 추가

**Chores**
- 자동화된 워크플로우 개선으로 배포 프로세스 강화
- 프로젝트 설정 및 무시 파일 관리 기능 확장
- 버전 업데이트 (v2.2.8 → v2.2.9)

---

## [2.2.8] - 2025-12-12

**PR:** #114  

**새로운 기능**
- 자동 테스트 케이스 생성 기능 추가
- Flutter 안드로이드 테스트 APK 빌드 자동화
- Flutter iOS TestFlight 배포 자동화 추가
- 앱 빌드 트리거 시스템 구현
- .gitignore 항목 정규화 및 중복 제거 기능 추가

**개선 사항**
- Flutter 설정 워크플로우 재구조화
- 에이전트 프롬프트 복사 기능 제거

**기타**
- 버전 업데이트 (v2.2.8)
- 내부 문서화 정리

---

## [2.2.0] - 2025-12-01

**PR:** #106  

**New Features**
- Flutter iOS TestFlight 배포를 위한 브라우저 기반 설정 마법사 추가 (자동 파일 생성 및 비밀번호 관리)
- Flutter Android Play Store 배포를 위한 통합 설정 마법사 추가 (Fastlane 자동화 포함)
- 마법사 기반 iOS/Android 배포 구성으로 설정 프로세스 간소화

**Bug Fixes**
- iOS TestFlight CI/CD 워크플로우 개선 및 환경 변수 관리 최적화

**Chores**
- 사용되지 않는 유틸리티 도구 제거
- 버전 업그레이드 (v2.1.16 → v2.2.0)

---

## [2.1.17] - 2025-11-28

**PR:** #104  

**Chores**
- 버전을 2.1.17로 업데이트했습니다.
- iOS 빌드 서명 구성을 개선했습니다.

---

## [2.1.16] - 2025-11-28

**PR:** #103  

**새로운 기능**
- Flutter OAuth 키 생성기 도구 추가 - Android 키스토어에서 Google, Kakao, Facebook 등의 OAuth 키를 추출하는 기능 제공
- iOS TestFlight 시크릿 헬퍼 도구 추가 - GitHub Actions용 CI/CD 시크릿을 브라우저에서 생성하는 기능 제공

**Documentation**
- 두 개의 새로운 유틸리티 도구에 대한 사용 가이드 추가

**Chores**
- 버전을 2.1.14에서 2.1.16으로 업데이트
- iOS TestFlight 배포 워크플로우 개선

---

## [2.1.14] - 2025-11-26

**PR:** #101  

**Chores**
- 버전 2.1.14로 업데이트
- 자동화 워크플로우 구성 최적화
- 메타데이터 갱신

---

## [2.1.13] - 2025-11-26

**PR:** #100  

**Chores**
- 애플리케이션이 버전 2.1.13(빌드 62)으로 업데이트되었습니다.
- 자동화된 빌드 및 배포 파이프라인이 강화되었습니다.
- 릴리스 배포 프로세스가 개선되어 더욱 안정적인 업데이트를 제공합니다.

---

## [2.1.12] - 2025-11-26

**PR:** #98  

릴리스 노트

신기능

이슈 생성 시 자동으로 브랜치 이름 및 커밋 메시지 생성 기능 추가

개선사항

버전 업데이트 실패 시 상세한 진단 메시지 및 권장 수정 사항 제공
자동 배포 워크플로우 최적화 및 안정성 강화
QA 이슈 생성 프로세스 개선

Chores

버전 2.1.12로 업데이트 (빌드 번호 61)

---

## [2.1.11] - 2025-11-26

**PR:** #97  

**새로운 기능**
- Next.js를 새로운 프로젝트 타입으로 지원 추가
- Next.js 프로젝트용 CI/CD 워크플로우 추가
- 자동화된 빌드 및 Docker 배포 파이프라인 구현

**개선 사항**
- 버전 관리 도구 업그레이드 (v2.1.11)
- 버전 추적 및 동기화 메커니즘 강화

**Chores**
- 프로젝트 템플릿 및 설정 업데이트

---

## [2.1.7] - 2025-11-26

**PR:** #95  

**새로운 기능**
- 이슈 브랜치 및 커밋 메시지 자동 생성 모듈 추가
- 이슈 작성 또는 편집 시 자동 댓글 기능 추가

**업데이트**
- 버전 2.1.7로 업그레이드
- 메타데이터 업데이트

---

## [2.1.6] - 2025-11-26

**PR:** #93  

**New Features**
- QA 자동화 봇: 댓글에서 @suh-lab create qa 언급 시 QA 이슈 자동 생성
- 파일 관리 유틸리티: 폴더 복사, 삭제, 디렉토리 관리 기능 추가
- Spring 프로젝트용 CI/CD 무중단 배포 워크플로우 (Blue/Green)

**Documentation**
- 개발자 가이드 추가: 설계, 테스트, 리팩토링, 코드리뷰, 문제 해결 등

**Chores**
- 버전 업데이트 (v2.1.0 → v2.1.6)
- 이슈 템플릿 및 스크립트 개선

---

## [2.1.0] - 2025-10-28

**PR:** #86  

**새로운 기능**
- Windows 환경 자동화 스크립트 추가로 프로젝트 통합 프로세스 간소화
- 한글 경로 처리 기능 추가로 Windows 호환성 강화
- React/Next.js 프로젝트용 CI/CD 워크플로우 추가

**문서**
- 플랫폼별 설치 가이드 개선 (Windows, macOS/Linux)
- 대화형 모드 및 CLI 사용 방법 상세화

**Chores**
- 버전 2.0.3 → 2.0.10 업데이트
- Python 아티팩트 제외 설정 추가
- Spring 프로젝트 워크플로우 활성화

---

## [2.0.3] - 2025-10-12

**PR:** #80  

**신기능**
- 템플릿 설정 가이드(SETUP-GUIDE.md) 자동 다운로드 추가 및 전체/버전/워크플로우 모드 결과 요약에 포함

**개선**
- 템플릿 통합 과정을 ‘복사’에서 ‘다운로드’ 방식으로 전환하고 안내/성공 메시지 업데이트

**변경**
- 버전 자동 감지 실패 시 기본 버전을 0.0.1로 설정

**문서**
- README의 최신 버전 표기 갱신

**작업**
- 버전 2.0.3 및 코드 42로 상승, 관련 메타데이터와 예시 동기화 업데이트

---

## [2.0.1] - 2025-10-12

**PR:** #79  

**신기능**
- GitHub Discussions 템플릿 통합 지원 추가
- AI 코드 리뷰 설정 파일 선택적 복사 지원
- .gitignore 자동 생성/갱신으로 기본 예외 규칙 유지
- 실행 요약·상태 메시지에 신규 항목 반영

**문서**
- README의 최신 버전 표기를 자동 동기화 방식으로 전환

**잡무**
- 버전 정보를 2.0.1로 업데이트하고 빌드 번호를 증가
- 버전 타임스탬프 최신화

---

## [2.0.0] - 2025-10-12

**PR:** #77  

**New Features**
- PR 요약 감지·자동 변경로그 생성·자동 병합/배포 파이프라인 추가
- 이슈 생성 시 커밋/브랜치 가이드 자동 댓글
- 배포 브랜치 푸시 시 README 버전 자동 갱신
- 레이블 구성 동기화 및 자동 버전 관리

**Refactor**
- 초기화/통합 절차 안정화(안전한 입출력, 비대화형 대응) 및 워크플로 복사/정리 개선

**Chores**
- 샘플 CI/CD 제거 및 프로젝트 타입별 불필요 워크플로 자동 정리
- 버전 2.0.0 릴리스

**Documentation**
- README 전면 개편, 신규 설정 가이드 추가, 기여 가이드 링크 업데이트
- 불필요 문서 정리(아키텍처/설치 가이드)

---

## [1.3.17] - 2025-10-11

**PR:** #75  

**New Features**
- 기존 프로젝트에 템플릿을 손쉽게 적용하는 인터랙티브 통합 스크립트를 추가했습니다. 여러 통합 모드, 프로젝트 타입 자동 감지, 비대화식 환경 지원, 백업 및 안내 메시지를 제공합니다.

**Documentation**
- 아키텍처 가이드 신설. 기여 가이드, README, 설정 가이드를 전면 개편하여 빠른 시작, 지원 타입, 워크플로우, 문제 해결, 릴리스 지침을 강화했습니다.

**Chores**
- 워크플로우가 스크립트의 새 위치를 참조하도록 정비했습니다.
- 초기화 스크립트의 표시문구에서 하드코딩된 버전 표기를 제거했습니다.
- 버전 및 메타데이터를 최신 상태로 갱신했습니다.

---

## [1.3.1] - 2025-10-11

**PR:** #73  

**New Features**
- 동적 기본 브랜치 감지·적용으로 워크플로 자동화 개선
- 버전 코드 관리(get/increment) 추가 및 Flutter 빌드번호 동기화
- 템플릿 초기화 워크플로/스크립트 도입(1회 자동 초기 설정)

**Chores**
- 배포 플로우 개편: deploy/main 통합, 포트 기본값 정리, 로그/메시지 개선
- 기본 브랜치 참조를 동적으로 변경, 푸시/체크아웃 일관화
- 일부 테스트/보조 워크플로 제거 및 유지보수
- 외부 API 도메인 업데이트
- 버전 업데이트(1.3.1) 및 메타데이터 확장(Python 지원, 문서 보강)

**Documentation**
- Analyze/Build/Design/Document/Figma/Implement/Refactor/Review/Test/Troubleshoot 가이드 추가 및 설정/버전 문서 보강

---

## [1.1.13] - 2025-09-27

**PR:** #64  

**신규 기능**
- Spring Boot용 CI/CD 워크플로우 추가: main/test 브랜치 자동 빌드·배포, Docker 이미지 태깅·캐시로 배포 안정성 향상.

**버그 수정**
- 버전 관리 파이프라인에서 오류 메시지 가려짐 해소로 실패 원인 파악 용이.

**문서**
- 버전 관리 오류 분석·해결 가이드 추가(변경 사항, 사용법, 트러블슈팅 포함).

**작업(Chores)**
- 버전 업데이트: 1.1.13.
- 병렬 실행 제어로 중복 버전 증가 방지.
- 로컬 설정 파일(.claude/settings.local.json) Git 추적 제외.

---

## [1.1.10] - 2025-09-20

**PR:** #59  

**문서**
- README의 최신 버전 표기를 v1.1.9에서 v1.1.10(2025-09-20)으로 업데이트했습니다.
- 애플리케이션 동작, 기능, API에는 변경 사항이 없습니다.
- 사용자 환경에는 영향이 없으며, 화면상 표시되는 버전 정보만 최신 상태로 반영되었습니다.
- 설치/업데이트 절차와 사용 방법 문서는 기존과 동일합니다.

---

## [1.1.10] - 2025-09-20

**PR:** #58  

**Chores**
- 버전 확인 후 자동 요약 댓글 중간 단계 제거.
- PR 제목에 🚀 이모지를 2분간 폴링해 감지, 미감지 시 표준 형식으로 자동 갱신하는 단계 추가.
- 폴링 이후 요약 요청 댓글 단계 복원.
- 병합·배포 작업 의존성 정비 및 불필요한 스마트 폴링 경로/작업 제거.
- PATCH 기반 제목 업데이트와 상태 로그 개선.

**Chores (Version)**
- 버전 1.1.9 → 1.1.10 업데이트 및 메타데이터 갱신.

---

## [1.1.9] - 2025-09-20

**PR:** #57  

*변경사항 정보 없음*

---

## [1.1.9] - 2025-09-20

**PR:** #56  

**문서화**
- README의 최신 버전 표기를 최신 상태로 업데이트.

**잡무(Chores)**
- 애플리케이션 버전을 1.1.9로 갱신하고 메타데이터를 업데이트.

**기타/CI**
- PR 제목 자동 업데이트 로직 강화 및 예비 경로 추가.
- 인증 토큰 처리와 권한 설정을 명시해 워크플로 실행 안정성 향상.
- 로깅을 확장해 변경 사항을 명확히 기록.
- 폴링 윈도우를 단축해 처리 속도 개선.

---

## [1.1.8] - 2025-09-20

**PR:** #55  

*변경사항 정보 없음*

---

## [1.1.6] - 2025-09-20

**PR:** #53  

*변경사항 정보 없음*

---

## [1.1.5] - 2025-09-20

**PR:** #51  

**문서**
- README의 프로젝트 명칭을 “GitHub 프로젝트 운영 자동화 템플릿”으로 업데이트했습니다. 문서 말미의 줄바꿈 및 경미한 형식을 정리하여 가독성을 개선했습니다.

**Chores**
- 중앙 버전을 1.1.5로 상향하고 예제의 버전 표기를 일치시켰습니다. 마지막 업데이트 시각을 갱신했으며, 사용 예제 주석의 서식을 소폭 다듬어 일관성을 높였습니다.

---

## [1.1.2] - 2025-09-20

**PR:** #47  

- 신기능
- 버그 수정

**문서**
- README의 최신 버전 표기를 v1.1.1에서 v1.1.2로 업데이트.

**작업(Chores)**
- 자동화 워크플로에서 PR 번호 대신 PR URL을 사용하도록 제목 변경 요청 로직 개선.
- 버전을 1.1.2로 상향하고 관련 메타데이터를 갱신.

---

## [1.1.1] - 2025-09-20

**PR:** #46  

**문서화**
- README에서 가이드라인 파일연결을 추가했습니다

**설정**
- 버전 1.1.1 업데이트

---

## [1.0.16] - 2025-09-20

**PR:** #45  

**문서화**
- README의 "최신 버전" 표기를 v1.0.15에서 v1.0.16으로 업데이트했습니다(날짜 2025-09-20 유지). 설치 방법, 사용 예시, 구성 옵션 등의 문서 내용은 동일하며 기능적 변경은 없습니다. 이번 변경은 표시 정정에 한정되며, 기존 배포물과의 호환성이나 동작에는 영향이 없습니다. 코드, 테스트, 빌드 설정의 수정은 포함되지 않습니다.

---

## [1.0.13] - 2025-09-20

**PR:** #42  

**문서**
- 릴리스 정보의 최신 버전 표기를 v1.0.12에서 v1.0.13(2025-09-20)으로 갱신했습니다. 사용자 안내 내용과 사용 방법은 기존과 동일하며 추가 변경 사항은 없습니다. 애플리케이션 기능이나 동작에는 영향이 없습니다. 버전 식별이 명확해져 릴리스 추적이 용이합니다. 개발·운영 환경 설정이나 사용자 인터페이스에는 변화가 없습니다.

---

## [1.0.13] - 2025-09-20

**PR:** #41  

**Chores**
- 릴리스 자동화 워크플로의 코멘트 전송을 JSON 기반으로 정리해 안정성과 호환성을 개선했습니다.
- 후처리 및 정리 과정을 추가해 유지보수성을 높였습니다.
- 버전을 1.0.13으로 업데이트했습니다.

**Documentation**
- README의 표시 버전을 최신 상태로 갱신했습니다.

---

## [1.0.12] - 2025-09-20

**PR:** #40  

**문서화**
- 프로젝트 브랜딩을 “SUH-DEVOPS-TEMPLATE”로 변경하고 배지 버전을 v1.0.10으로 갱신.
- README 전면 개편: 핵심 특징, AI 기반 자동화 섹션, 모듈형 설정 흐름, 고급 디버깅/온보딩, 트러블슈팅 강화.
- 신규 SETUP-GUIDE.md 추가: 빠른 시작 체크리스트, 필수 파일 복사 가이드, 토큰/브랜치 보호 설정, 프레임워크별 버전 동기화, 검증 시나리오 및 문제 해결.

**작업**
- 버전 상승: 1.0.10 → 1.0.12 및 메타데이터 업데이트.

---

## [1.0.10] - 2025-09-20

**PR:** #39  

**신규 문서화**
- README의 표시 버전을 v1.0.6에서 v1.0.9(2025-09-20)로 업데이트했습니다.

**작업(Chores)**
- 자동화 워크플로의 PR 코멘트 전송 방식을 더 견고한 페이로드 구성으로 개선하여 신뢰성을 높였습니다.
- 애플리케이션 버전을 1.0.10으로 업데이트하고 최근 갱신 시각을 반영했습니다.

---

## [1.0.9] - 2025-09-20

**PR:** #38  

**문서화**
- README 최신 버전 표기를 v1.0.6(2025-09-18)로 업데이트.

**Chores**
- GitHub Actions 개선: PR 코멘트 트리거 문구 갱신 및 제목 변경 요청 단계 추가.
- 신규 CI Build Check 워크플로 추가(컴파일/테스트/빌드 상태 보고 및 체크런 생성).
- Nexus 배포 워크플로 추가(태그 기반 버전 산출 및 퍼블리시).
- version.yml 버전 1.0.9로 상향 및 타임스탬프 갱신.
- 내부 문서 템플릿 파일 제거.

---

## [1.0.6] - 2025-09-18

**PR:** #36  

**문서**
- README 최신 버전 배지를 v1.0.5로 갱신.

**작업(Chores)**
- 애플리케이션 버전을 1.0.6으로 업데이트하고 메타데이터(last_updated) 갱신.
- CI 워크플로에서 인증 토큰을 새로운 시크릿으로 교체.
- 이슈 코멘트 워크플로의 성공 판정을 200에서 전체 2xx 범위로 확장하고 상태 코드가 표시되도록 로그 개선.

---

## [1.0.5] - 2025-09-03

**PR:** #33  

**문서화**
- 개발 보고서 작성용 가이드라인 문서들을 신규 추가(기능, 버그 수정, 발표용). 입력/출력 형식, 섹션 구조, 작성 지침, 품질 체크리스트를 포함해 표준화된 프로세스 제공.
- 가이드라인을 적용한 결과 보고서 샘플 추가(버전 정보 포함)로 활용 예시와 테스트/검증 흐름 제시.
- README의 최신 버전 배지 업데이트.

**Chores**
- 프로젝트 버전 1.0.5로 상향 및 메타데이터 갱신.

---

## [1.0.4] - 2025-08-20

**PR:** #31  

**New Features**
- 버전 관리자 기능 강화: 다중 프로젝트 유형 지원, 양방향 버전 동기화, 증분/설정/검증 명령 추가, 엄격 실행과 개선된 로그.
- GitHub Actions v2.0: 자동 동기화, 안전한 커밋·태그 처리, 상세 완료 요약 출력.

**Documentation**
- 버전 관리자 사용 안내 문서 추가.
- README 최신 버전 표기 및 사용 예 갱신.
- 워크플로우 가이드 업데이트.

**Chores**
- 버전 설정 구조 단순화 및 메타데이터 도입.
- 애플리케이션 버전 1.0.4로 업데이트.

---

## [1.0.3] - 2025-08-15

**PR:** #30  

**New Features**
- 자동 버전 동기화 범위 확대(스프링 멀티모듈·React Native·Expo) 및 형식 검증 강화
- README 버전 표기 유연화(다양한 헤더 감지)와 날짜 표시 토글 추가
- PR 자동 머지 로직 고도화(병합 가능 여부 판단, 대체 경로 적용) 및 베이스 브랜치 동기화

**Documentation**
- 기능/버그 정리용 표준 템플릿 추가
- README 최신 버전 표기 갱신

**Chores**
- 버전 1.0.3로 업데이트
- 변경사항 자동 스테이징으로 커밋/푸시 흐름 간소화
- 이슈 코멘트 실패 안내 문구 보강

---

## [1.0.0] - 2025-08-12

**PR:** #27  

**문서화**
- README의 버전 표기 및 사용 예시를 업데이트하고, 스크립트 명칭을 version_manager.sh로 반영했습니다.

**작업**
- CI 워크플로우 전반에서 스크립트 경로/이름을 하이픈에서 언더스코어 형식(version_manager.sh)으로 통일하고, 권한 설정 및 버전 조회 단계의 메시지를 정리했습니다.

**릴리스**
- 패치 버전으로 0.0.7 업데이트.

---

## [0.0.6] - 2025-08-12

**PR:** #26  

**문서화**
- 기여 가이드라인을 간소화했습니다. 커밋 메시지·문서화·이슈/PR 템플릿 관련 블록을 제거하고, 테스트 동작 확인을 위한 이미지 첨부 요구 사항을 추가했습니다. 코드나 API 변경은 없습니다.

**잡무(Chores)**
- 프로젝트 버전을 0.0.6으로 상향했습니다. 기능적 변화나 설정 변경은 없으며, 기존 메타데이터와 자동 증가/변경 로그 설정은 그대로 유지됩니다.

---

## [0.0.4] - 2025-08-12

**PR:** #25  

**문서**
- 자동 생성 체인지로그와 소스 안내 추가
- 예시에서 특정 설정 파일이 선택 사항임을 명시
- 시작 가이드에 복제 범위와 README 버전 표기 안내 보강
- 워크플로우 트리거 설명 추가(자동 체인지로그, README 버전 자동 업데이트)
- README 버전 표기 형식 일반화
- 경고 문구 제거 및 사용 흐름 간소화
- 명령어·예제를 최신 관리 스크립트와 서브커맨드 기준으로 업데이트

**작업**
- 버전을 0.0.4로 업데이트

---

## [0.0.2] - 2025-08-12

**PR:** #24  

**Documentation**
- 기여 가이드 간소화: 개발 환경/브랜치 전략/프로세스/예시 등 방대한 섹션을 정리하고 커밋 메시지 가이드라인을 간결화했습니다.
- 라이선스 섹션 표기 일관성 개선(맞춤법 수정).

**Chores**
- 애플리케이션 버전 업데이트: 0.0.1 → 0.0.2.

---

