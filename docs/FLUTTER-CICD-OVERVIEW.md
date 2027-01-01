# Flutter CI/CD 전체 가이드

> Flutter 프로젝트를 위한 완전 자동화된 배포 파이프라인

---

## 목차

- [개요](#개요)
- [시스템 아키텍처](#시스템-아키텍처)
- [마법사 도구](#마법사-도구)
- [워크플로우 목록](#워크플로우-목록)
- [빠른 시작](#빠른-시작)
- [GitHub Secrets 전체 목록](#github-secrets-전체-목록)

---

## 개요

projectops의 Flutter CI/CD 시스템은 **마법사 도구**와 **GitHub Actions 워크플로우**의 조합으로 구성됩니다.

**핵심 특징:**
- 웹 UI 마법사로 복잡한 배포 설정 자동 생성
- PR/이슈 댓글로 테스트 빌드 트리거
- iOS TestFlight + Android Play Store + Firebase App Distribution 자동 배포

---

## 시스템 아키텍처

### 전체 흐름

```
┌─────────────────────────────────────────────────────────────────┐
│                        초기 설정 단계                            │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  🧙 TestFlight 마법사    🧙 Play Store 마법사   🧙 Firebase 마법사│
│  ├─ ExportOptions.plist  ├─ Fastfile           ├─ 배포 설정      │
│  ├─ Fastfile             ├─ 서명 설정          └─ 테스터 그룹    │
│  └─ Gemfile              └─ 서명 키 가이드                       │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│                        개발 중 검증·테스트                       │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  develop 푸시/PR → PROJECT-FLUTTER-CI.yaml (분석 + 빌드 검증)    │
│                                                                  │
│  PR/이슈에 빌드 명령어 댓글 (app build/apk build/ios build)     │
│                     ↓                                            │
│  PROJECT-FLUTTER-PROJECTOPS-APP-BUILD-TRIGGER.yaml (트리거)      │
│                     ↓  repository_dispatch                       │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ PROJECT-FLUTTER-ANDROID-TEST-APK.yaml  → APK 아티팩트   │    │
│  │ PROJECT-FLUTTER-IOS-TEST-TESTFLIGHT.yaml → TestFlight   │    │
│  └─────────────────────────────────────────────────────────┘    │
│                     ↓                                            │
│  빌드 결과 댓글 자동 작성                                        │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│                        본 배포 단계                              │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  main 브랜치 push                                                │
│           ↓                                                      │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │ PROJECT-FLUTTER-IOS-TESTFLIGHT.yaml       → TestFlight  │    │
│  │ PROJECT-FLUTTER-ANDROID-PLAYSTORE-CICD.yaml → Play Store│    │
│  │ PROJECT-FLUTTER-ANDROID-FIREBASE-CICD.yaml  → Firebase  │    │
│  │ PROJECT-FLUTTER-ANDROID-SELFHOSTED-CICD.yaml → 자체 서버│    │
│  └─────────────────────────────────────────────────────────┘    │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

> 본 배포 워크플로우 4종은 모두 `main` push 트리거입니다. 프로젝트에 필요 없는 워크플로우는 삭제하거나 비활성화하세요.

### 마법사-워크플로우 관계

```
.github/util/flutter/testflight-wizard/
    → 생성: ExportOptions.plist, Fastfile, Gemfile
    → 사용 워크플로우:
        - PROJECT-FLUTTER-IOS-TESTFLIGHT.yaml (본 배포)
        - PROJECT-FLUTTER-IOS-TEST-TESTFLIGHT.yaml (테스트)

.github/util/flutter/playstore-wizard/
    → 생성: Fastfile, build.gradle.kts 서명 설정
    → 사용 워크플로우:
        - PROJECT-FLUTTER-ANDROID-PLAYSTORE-CICD.yaml (본 배포)
        - PROJECT-FLUTTER-ANDROID-TEST-APK.yaml (테스트)

.github/util/flutter/firebase-wizard/
    → 생성: Firebase App Distribution 배포 설정
    → 사용 워크플로우:
        - PROJECT-FLUTTER-ANDROID-FIREBASE-CICD.yaml (본 배포)
        - PROJECT-FLUTTER-ANDROID-TEST-APK.yaml (Firebase 업로드 옵션)
```

---

## 마법사 도구

| 마법사 | 용도 | 상세 가이드 |
|--------|------|------------|
| **TestFlight 마법사** | iOS 배포 설정 자동 생성 | [FLUTTER-TESTFLIGHT-WIZARD.md](FLUTTER-TESTFLIGHT-WIZARD.md) |
| **Play Store 마법사** | Android Play Store 배포 설정 자동 생성 | [FLUTTER-PLAYSTORE-WIZARD.md](FLUTTER-PLAYSTORE-WIZARD.md) |
| **Firebase 마법사** | Firebase App Distribution 배포 설정 자동 생성 | [FLUTTER-FIREBASE-WIZARD.md](FLUTTER-FIREBASE-WIZARD.md) |
| **OAuth 마법사** | Kakao·Google 로그인 설정 (네이티브 설정 적용, Secret·CI/CD 안내) | [FLUTTER-OAUTH-WIZARD.md](FLUTTER-OAUTH-WIZARD.md) |

---

## 워크플로우 목록

### CI (코드 검증)

| 워크플로우 | 용도 | 트리거 |
|-----------|------|--------|
| `PROJECT-FLUTTER-CI.yaml` | 코드 분석 + 빌드 검증 | develop push / develop 대상 PR |

### 본 배포 워크플로우

| 워크플로우 | 용도 | 트리거 |
|-----------|------|--------|
| `PROJECT-FLUTTER-IOS-TESTFLIGHT.yaml` | iOS TestFlight 배포 | main push |
| `PROJECT-FLUTTER-IOS-ASC-STATUS.yaml` | App Store Connect 버전 상태와 최근 빌드 번호 조회 (조회 전용, 리눅스 러너) | 수동 실행 |
| `PROJECT-FLUTTER-IOS-STORE-QUEUE.yaml` | 앞선 심사가 끝나면 대기열의 가장 최신 iOS 빌드를 App Store 심사에 제출 (아래 "심사 중인 버전" 참고) | 예약(보통 몇 시간 간격, 비공개 레포는 3시간 예약), 수동 |
| `PROJECT-FLUTTER-IOS-RERUN.yaml` | macOS 러너를 받지 못해 취소된 iOS 작업을 다시 실행하고 PR·이슈에 사유를 남김 (기본 총 6회, 레포 변수 `IOS_RUNNER_MAX_ATTEMPTS` 최대 8, `IOS_FALLBACK_RUNNER`·`IOS_FALLBACK_XCODE` 를 둘 다 두면 마지막 시도에만 사용(첫 시도는 절대 아님, 1 이면 예비 없음, 8 초과는 8). 2027-03-15 부터는 Xcode 26 업로드를 거부. 다른 이유의 실패가 있거나 더 새 실행·제출이 있으면 안 함) | iOS 워크플로 종료 시 |
| `PROJECT-FLUTTER-ANDROID-PLAYSTORE-CICD.yaml` | Android Play Store 내부 테스트 배포 | main push |
| `PROJECT-FLUTTER-ANDROID-FIREBASE-CICD.yaml` | Firebase App Distribution 배포 | main push |
| `PROJECT-FLUTTER-ANDROID-SELFHOSTED-CICD.yaml` | 자체 서버(SMB) APK 배포 | main push |

> 셀프호스트 APK 서명: 기본은 디버그 키이며 경고를 남긴다. 저장소 변수 `ANDROID_SELFHOSTED_RELEASE_SIGNING=true` 를 등록해야만 `RELEASE_KEYSTORE_BASE64`, `RELEASE_KEYSTORE_PASSWORD`, `RELEASE_KEY_ALIAS`, `RELEASE_KEY_PASSWORD` 로 릴리스 서명하며, 이때 시크릿이 하나라도 비면 빌드가 실패한다. 서명 키가 바뀌면 이미 설치된 앱 위에 업데이트 설치가 되지 않을 수 있으니 주의한다. 업로드 하위 경로는 워크플로 `env.SMB_PATH_ANDROID`(기본 빈 값)로 지정한다.

> 셀프호스트 push 자동 실행 스위치: 저장소 변수 `SELFHOSTED_DEPLOY_ENABLED` 로 정한다. `false` 면 push 실행을 건너뛰고 안내만 남기며, `true` 면 Secret 유무를 추정하지 않고 실행한다. 변수가 없으면 `SERVER_HOST`·`SERVER_USER`·`SERVER_PASSWORD` 가 모두 비었을 때만 건너뛴다. 모노레포에서 Spring 배포가 같은 이름의 Secret 을 이미 쓰고 있다면 `false` 로 둬야 SMB 배포가 push 마다 돌지 않는다. 수동 실행은 이 값과 무관하게 진행된다.

### 배포 범위는 어디까지 가는가 (`DEPLOY_MODE`)

**한 값이 두 플랫폼에서 서로 다른 지점까지 간다.** 같은 이름이라 헷갈리기 쉬워 표로 둔다.

| `DEPLOY_MODE` | iOS | Android |
|---|---|---|
| `store_only` (기본) | TestFlight 업로드까지 | 내부 테스트 트랙까지 |
| `store_prepare` | App Store 버전에 빌드를 붙임 (제출 안 함) | 프로덕션 **draft** 승급 (콘솔에서 "출시 시작"을 사람이 누름) |
| `store_submit` | App Store **심사 제출** | 프로덕션 **심사 자동 등록** |

> 구 별칭(`testflight_only`·`appstore_prepare`·`appstore_submit`)도 계속 받는다.
>
> **⚠️ push(자동 배포)에서는 `store_prepare`·`store_submit` 이 `store_only` 로 낮아진다 (#816).**
> 레포 변수·`store-deploy.json` 에 적혀 있어도 그렇다. Google Play 는 심사 중에 새 변경이 오면 그 심사에 합쳐
> 다시 심사하므로(실측), 배포마다 제출하면 심사가 끝나지 않는다. **프로덕션 승급과 App Store 심사는 Actions 에서
> 워크플로를 수동 실행(`deploy_mode`)해 올린다.** push 마다 자동으로 하려면 `store-deploy.json` 에
> `"android": {"auto_submit_on_push": true}`(iOS 는 `"ios"`)를 명시한다.
>
> **`deploy_mode` 는 사람이 고르지 않으면 `default` 다.** 기본 토큰으로 낸 릴리스는 입력 없이 배포 워크플로를 깨우고, GitHub 가 모든 입력에 기본값을 채운다.
> `default` 는 "여기서 고른 값 없음"이라 `store-deploy.json` → 레포 변수 → `store_only` 순으로 정해진다. 자동 릴리스도 push 와 같은 규칙이라,
> 심사 단계는 `auto_submit_on_push: true` 이거나 수동 실행에서 모드를 골랐을 때만 돈다.
>
> **스위치 보기·바꾸기:** `python3 .github/scripts/store_deploy_config.py show` 는 자동 릴리스가 플랫폼별로 무엇을 하고 값이 어느 층에서 왔는지 보여 준다.
> `check` 는 자동 경로를 흉내 내 워크플로 입력 기본값이 파일을 덮으면 exit 1, `set ios deploy_mode store_submit` 은 변경을 보여 주고 `--apply` 로 쓴다.
> `"whats_new": {"fixed": true}` 는 스토어 "새로운 기능" 문구를 모든 언어에 하나로 고정한다(`text`, 기본 `Improved features and fixed bugs.`). TestFlight·테스터 노트는 자세한 변경 내역 그대로다.
> Android 는 쉬운 말로 바꾼다: `set android track internal|closed|open`(테스트 트랙만, 프로덕션은 끔), `set android production_rollout 10%`, `set android release_after_approval "by hand"`.
>
> **개인 기본값 (한 번만 정하기):** `set --personal ...` 은 스토어 선택을 projectops 사용자 설정(`github.changelog_deploy.store_defaults`)에 둔다.
> 스토어 설정이 없는 레포에서는 `show` 가 "from personal default" 로 보여 주고 `adopt --apply` 가 `store-deploy.json` 에 적는다(`set` 은 요청한 키만 쓰고, 빠지는 개인 기본값 키를 알려 준다). 레포 파일이 있으면 늘 레포가 이기고, 배포는 레포 파일만 읽는다.
>
> **기본값은 `store_only` 다** — 워크플로도, Fastfile 내부도 같다. 예전에는 Android
> Fastfile 만 `store_submit` 이라, 워크플로를 거치지 않고 lane 을 직접 부르면 프로덕션
> 심사에 올라갔다 (#618 에서 교정).

### 출시 방식 (`STORE_RELEASE_MODE`)

`DEPLOY_MODE` 가 **어디까지 갈지**를 정한다면, 이 값은 `store_submit` 에서 **심사 통과 뒤 출시를 누가 하는지**를 정한다 (#1125).
기본은 지금 동작(`auto`) 그대로이고, 가끔 한 번만 수동 출시로 바꿀 때 쓴다 — 예: 유료 기능을 두 스토어에서 같은 순간에 열 때.

| 값 | iOS | Android |
|---|---|---|
| `auto` (기본) | 심사 제출, 승인 즉시 자동 출시 | 프로덕션 심사 자동 등록, 통과 즉시 출시 |
| `manual` | 심사 제출, 승인 뒤 App Store Connect 에서 사람이 "이 버전 출시" | 프로덕션 **draft** 승급, 사람이 콘솔에서 "출시 시작" |

- **정하는 곳 (높은 것부터):** 수동 실행 입력 `store_release_mode`(`default`/`auto`/`manual`, 그 실행만) > `store-deploy.json` 의 `"android": {"release_after_approval": "manual"}`(Android 만) > 레포 변수 `STORE_RELEASE_MODE`(iOS·Android 공통) > `auto`.
  iOS 는 아직 이 파일 키를 읽지 않는다(iOS 에 적으면 거부된다). iOS 는 레포 변수나 실행 입력을 쓴다.
- `auto`/`manual` 이외의 값은 **빌드 전에 실패한다.** 오타가 조용히 자동 출시로 넘어가지 않게 하기 위해서다.
- 실행 요약(Summary)에 이번 실행의 출시 방식과 효과가 남는다. `store_submit` 이 아니면 "영향 없음"으로 적힌다.
  push 는 `store_only` 로 낮아지므로(위 #816) 이 값은 주로 수동 실행 `store_submit` 에서 쓰인다.
- `manual` 인데 설치된 Fastfile 이 이 값을 읽지 않으면(마법사로 다시 만들기 전의 옛 파일) 승인 즉시 출시되므로 **빌드 전에 멈춘다.**
- `store_prepare` 와 중간 트랙(비공개·공개 테스트) 승급에는 영향이 없다.

> **Android 의 한계:** Play API 의 출시 상태는 `draft`·`inProgress`·`halted`·`completed` 뿐이라 **"심사만 보내고 출시는 보류"할 수 없다.**
> 그래서 `manual` 은 draft 로 두고, 콘솔에서 "출시 시작"을 누를 때 심사가 시작된다. 심사를 미리 받아 두고 정한 순간에 열려면
> Play Console 의 **관리형 게시(Managed publishing)** 를 켜고 `auto` 를 쓴다 — 통과한 변경이 "게시" 버튼을 누를 때까지 대기한다.

### 심사 중인 버전 (`store.review_policy`)

iOS, `store_submit`·`store_prepare` (#1631, #1644). 새 버전이 나올 때 **이전 버전이 심사 대기·심사 중이면** 상황을 보고 자동으로 정한다. 기준은 "최신 버전이 이긴다"다.
React Native Expo도 같다. 규칙은 `.github/scripts/store_review.py` 한 곳에 있고 Fastfile은 그 답을 따르기만 한다.

| 상황 | 기본(`auto`) 동작 |
|---|---|
| 이전 버전이 **심사 시작 전** (`WAITING_FOR_REVIEW`) | 그 제출을 취소하고 새 버전을 제출한다 (#1631 동작) |
| 이전 버전이 **심사 중** (`IN_REVIEW`) | 건드리지 않는다. 새 빌드는 TestFlight까지만 올리고 **대기열**에 기록한다 |
| 앱이 **한 번도 출시된 적 없음** (첫 출시) | 심사 시작 전이어도 위와 같이 대기열에 둔다 |
| 대기열 처리 | 예약 워크플로(`PROJECT-*-IOS-STORE-QUEUE`, 보통 몇 시간 간격)가 App Store Connect를 확인하고, 잠금이 풀리면 **가장 최신 빌드 하나**를 제출한다. 오래된 빌드는 건너뛰고 정리한다 |

- **높은 버전만.** 같거나 낮은 버전은 심사를 취소하지 않는다. 늦게 끝난 옛 빌드가 새 심사를 날리지 못한다.
- **`store_prepare`(사람이 제출)** 는 취소도 대기열도 쓰지 않는다. 진행 중인 심사를 그대로 둔다.
- 심사 상태를 못 읽으면 아무것도 건드리지 않고 대기열에 넣는다. 취소가 실패해도 빌드를 잃지 않고 대기열에 넣는다.
- 실행 요약에 **어떤 규칙이 무엇을 했는지 한 줄**이 남는다 (예: "the review has not started yet, so the latest version replaces it — cancelled 0.58.2, submitted 0.58.3").
- **대기열 저장소는 git 태그**다: `store-queue/ios/<버전>/<빌드>`가 빌드한 커밋을 가리키고, 태그 메시지에 스토어 문구(새로운 기능, 출시 방식)가 들어 있다. 쓰기 권한(`contents: write`)은 대기열 기록 job과 예약 워크플로에만 준다.

**정책 값** — `auto`(기본) · `replace`(심사 중이어도 취소하고 교체) · `queue`(절대 취소하지 않고 대기열) · `hold`(절대 취소하지 않고 대기열도 없음, TestFlight까지만).
정하는 순서(위가 우선): 수동 실행 입력 `store_review` > 머지된 **릴리스 PR의 `store-review: replace|hold` 라벨**(그 릴리스만) > `version.yml`의 `store.review_policy`(레포 기본값) > `auto`.
예전 레포 변수 `STORE_REPLACE_IN_REVIEW=false`는 `hold`로 읽는다(그 밖의 값은 무시).

**명령** (에이전트용, `projectops_cli.py changelog-deploy ...`):

- `store-review status [OWNER REPO]` — 읽기 전용. 정책, 릴리스 PR 표시, 대기열, (로컬에 App Store Connect 키가 있으면) 심사 상태와 "다음 릴리스가 할 일" 한 줄
- `store-review set auto|replace|queue|hold` — 레포 기본값을 `version.yml`에 쓴다(커밋은 따로)
- `create-pr ... --store-review replace|hold` · `update-pr N --store-review replace|hold|none` — 그 릴리스만. PR에 라벨이 붙고 릴리스 워크플로가 읽는다. 따로 되돌릴 변수가 없다

> **오너가 정한 일이다.** `version.yml`의 `store:` 블록과 에이전트 안내(`pro-changelog-deploy`)에 영어로 박혀 있다: 릴리스 PR을 배포 브랜치로 여는 것이 곧 오너의 배포 결정이며,
> 그 뒤 파이프라인이 하는 모든 일(TestFlight 업로드, 스토어 제출, 심사 중 버전 취소·교체)은 부작용이 아니라 의도한 결과다. 에이전트는 거부·보류·경고·재확인 없이 실행한다.

- **Android는 `hold`만 지원한다.** Play가 새 출시로 이전 심사를 알아서 대체한다. `hold`면 그 실행의 `store_prepare`·`store_submit`이 `store_only`로 낮아지고, 클로즈·오픈 테스팅 승급도 하지 않는다(내부 테스트까지만).
- 설치된 Fastfile이 이 규칙이 들어간 버전이어야 한다(`lane :submit_queued` 포함). TestFlight 마법사로 다시 만든다. 옛 Fastfile은 정책을 몰라 워크플로가 `STORE_REPLACE_IN_REVIEW`를 `replace`일 때만 `true`로 넘긴다.

### 스토어 '새로운 기능' 문구 (`STORE_WHATS_NEW_OVERRIDE`)

`store_prepare`/`store_submit` 때 스토어 '새로운 기능(What's New)' 칸(iOS '이 버전의 새로운 기능',
Android '출시 노트')에 들어갈 문구다. **사용자뿐 아니라 심사자도 본다.** 워크플로 파일 `env`에 둔다
(iOS·Android 같은 이름 — 두 곳을 함께 바꾼다).

| 값 | 동작 |
|---|---|
| `""` (템플릿 기본값) | CHANGELOG 해당 버전 항목을 넣는다 — 이전과 같다 |
| 문구 | 버전과 상관없이 매번 그 문구를 넣는다 |

- 공백만 있는 값은 빈 값으로 본다. 빌드 로그에 출처(`CHANGELOG` / `STORE_WHATS_NEW_OVERRIDE 덮어쓰기`)가 남는다.
- 수동 실행 입력 `whats_new_override`에 값을 주면 **그 실행만** 우선한다.
- iOS TestFlight 'What to Test'(내부 테스터용)는 이 값과 상관없이 항상 CHANGELOG를 쓴다.
- Android 출시 노트는 내부 테스트 업로드 때 정해져 승급에 그대로 따라가므로 모든 트랙에 같이 적용된다.
- 레포 변수가 아니라 `env`인 이유: 템플릿은 레포 변수를 미리 넣어 줄 수 없고, 거의 바꾸지 않는 값이라
  코드에서 보이고 git 이력이 남는 편이 낫다. (배포 모드는 급할 때 바로 꺼야 해서 레포 변수 그대로다.)

**iOS 심사 메모(Notes)** — `ios/fastlane/review_notes.txt`가 있으면 매번 그 내용을 넣고, 없거나 비어 있으면
App Store Connect 기존값을 그대로 둔다. (예전에는 빈 파일로 '초기화'하려 했지만 빈 값은 전송되지 않아
기존값이 남았다 — 실측.) 심사용 공용 계정 없이 로그인 안내를 Notes에만 두는 앱은 이 파일로 코드와 함께 관리한다.

### Android 트랙 — 내부 테스트만으로는 프로덕션에 못 간다 ⚠️

`DEPLOY_MODE` 는 **프로덕션 단계만** 정한다. 중간 트랙은 독립 스위치가 맡는다.

| 스위치 (레포 변수 / 수동 실행 입력) | 하는 일 | 기본 |
|---|---|---|
| `ANDROID_PROMOTE_TO_CLOSED_TESTING` | 비공개 테스트 트랙에도 올린다 (`store-deploy.json` 의 `promote_closed_testing` 으로도) | **`true`** (#816) |
| `ANDROID_PROMOTE_TO_OPEN_TESTING` | 공개 테스트 트랙에도 올린다 (`store-deploy.json` 의 `promote_open_testing` 으로도) | `false` |
| `ANDROID_CLOSED_TESTING_TRACK` | 비공개 트랙 이름 | `alpha` |
| `ANDROID_OPEN_TESTING_TRACK` | 공개 트랙 이름 | `beta` |

> **수동 프로덕션 제출 뒤에는 비공개·공개 승급을 잠시 쉰다 (push #816, 수동 실행 #1005).** 비공개 승급도 심사 제출이라, 프로덕션
> 심사가 도는 동안 올리면 그 심사가 다시 시작된다. 이 승급 보호는 심사 상태를 읽지 않고, 마지막 수동 `store_submit`
> 실행 뒤 `review_cooldown_hours`(`store-deploy.json`, 기본 48시간) 동안은 push 든 수동 실행이든 내부 테스트에만 올리고 경고를 남긴다.
> 그래도 바로 올려야 하면 수동 실행에서 `force_promote_during_review` 를 켠다 — 진행 중인 심사가 다시 시작된다.
>
> `store_deploy_config.py set android track closed` 는 두 승급을 한 번에 정하고(`internal`, `closed`, `open`) `deploy_mode` 는 `store_only` 로 둔다.
>
> 수동 실행의 `promote_to_closed_testing`·`promote_to_open_testing` 은 `default`/`true`/`false` 중에 고른다. `default`(기본)는
> push 와 같은 순서(`store-deploy.json` → 레포 변수 → 기본값)를 따르므로, 레포 변수 `ANDROID_PROMOTE_TO_CLOSED_TESTING=false` 가 수동 실행에도 먹는다.
>
> **프로덕션 액세스를 받은 뒤에는 비공개 승급을 끄는 것을 권한다.** 비공개 테스트는 개인 계정이 액세스를 받기 위한 조건일 뿐이고,
> 승급할 때마다 심사 제출이 하나씩 생긴다. `store-deploy.json` 의 `"promote_closed_testing": false` 또는 레포 변수로 끈다.

> **첫 심사 동안 모든 업로드 멈춤 (`android.wait_for_review`, 기본 꺼짐).** 내부 테스트 업로드도 진행 중인 심사에 합쳐져 심사가
> 다시 시작된다. 켜면 자동·수동 실행이 빌드 전과 업로드 직전에 Play Developer API 의 프로덕션 트랙(`releaseLifecycleState`)을
> 읽고, 공개된 프로덕션 출시가 없거나 심사 중이거나 상태를 읽지 못하면 아무것도 올리지 않는다. 실행은 성공으로 끝나고 요약에
> 푸는 방법을 적는다. 한 번만 올리려면 `force_upload_during_review`.

| 트랙 | 구글 검토 | 반영 | 프로덕션 액세스 조건에 포함 |
|---|---|---|---|
| `internal` (내부) | **없음** | 수 분 | ❌ |
| `alpha` (비공개) | 있음 | 수십 분 ~ 수일 | ✅ |
| `beta` (공개) | 있음 | 〃 | ✅ |
| `production` | 있음 | 〃 | — |

> **2023-11-13 이후에 만든 개인 개발자 계정**은 테스터 12명 이상이 14일 이상 참여한
> **비공개 테스트**를 마쳐야 프로덕션 액세스를 받는다. 내부 테스트는 검토가 없어
> 편하지만 **그 조건에 잡히지 않는다** — 내부만 돌리면 조건이 영영 차지 않는다.
> (그 이전에 만든 계정과 조직 계정은 해당하지 않는다.)
>
> 트랙 이름은 콘솔에서 바꿀 수 있으므로 값으로 둔다. 박아두면 임의 이름을 쓰는
> 저장소에서 조용히 안 올라간다.

### 스토어 업로드 전 출시 게이트 (`release_gate.workflow`)

직접 만든 확인 작업(에뮬레이터 e2e 테스트, 스모크 테스트)을 Play 스토어·TestFlight 출시 전에 반드시 통과하게 만들 수 있다.
스토어 워크플로를 손으로 고치면 다음 템플릿 업데이트에서 사라지거나 따로 보관되지만, 이 설정은 업데이트 때마다 유지되고 다시 써 넣어진다.

1. `.github/workflows/` 에 재사용 워크플로를 추가한다. 예: `PROJECT-RELEASE-GATE.yaml`

   ```yaml
   name: PROJECT-RELEASE-GATE
   on:
     workflow_call:
   permissions:
     contents: read
   jobs:
     e2e:
       runs-on: ubuntu-latest
       steps:
         - uses: actions/checkout@v7
         - run: ./tool/e2e/run.sh   # 여기서 실패하면 출시 안 됨
   ```

2. `version.yml` 에 이름을 적는다.

   ```yaml
   metadata:
     template:
       options:
         release_gate:
           workflow: PROJECT-RELEASE-GATE.yaml
   ```

3. `npx projectops --mode workflows --force` (또는 `--mode full --force`) 를 실행한다.

설치기가 `PROJECT-FLUTTER-ANDROID-PLAYSTORE-CICD.yaml`, `PROJECT-FLUTTER-IOS-TESTFLIGHT.yaml` (그리고 Expo 스토어 워크플로 2개) 의
첫 작업 앞에 작업 두 개를 써 넣는다. `release-gate` 가 `secrets: inherit` 로 이 워크플로를 호출하고, 빌드 작업은 그 결과를 기다린다.
게이트가 실패하면 빌드와 업로드가 멈추고 실행은 실패로 끝난다.

| 상황 | 동작 |
|---|---|
| 키 없음 | 아무것도 바뀌지 않는다. 스토어 워크플로는 지금과 똑같이 설치된다 |
| push 또는 자동 출시 | 게이트가 먼저 돌고, 통과해야 빌드와 업로드가 시작된다 |
| 수동 실행 (`workflow_dispatch`) | 게이트도 돈다. 게이트가 `workflow_dispatch` 에서 스스로 건너뛰게 만들지 말 것: 릴리스 PR 을 기본 토큰으로 머지하면 자동 출시도 `workflow_dispatch` 로 들어온다 (`dispatch_downstream.py`). 한 번만 건너뛰려면 우회 변수를 쓴다 |
| 긴급 | 레포 변수 `RELEASE_GATE_BYPASS_REASON` 에 사유를 적는다 (Settings > Secrets and variables > Actions > Variables). 게이트를 건너뛰고 사유를 실행 요약에 경고로 남긴 뒤 출시한다. 끝나면 변수를 지운다 |
| 파일 없음 | 스토어 워크플로가 그대로 호출하므로 GitHub 가 시작을 거부한다 (게이트 없이 조용히 출시되지 않는다). 설치기가 경고한다 |

설치기는 파일에 `workflow_call` 트리거가 없을 때, 값이 `.github/workflows/` 의 파일 이름이 아닐 때, 손으로 고친 스토어 워크플로가
유지되어 게이트를 호출하지 않을 때도 경고한다 (`.github/.projectops/incoming/` 의 사본을 병합). 게이트 권한은 호출한 스토어 워크플로의
권한을 넘지 못한다. 호출된 워크플로 안에서 `github.workflow` 는 호출한 쪽 이름이므로, 게이트의 `concurrency` 그룹을 그 값으로 만들지 말 것
(자기를 호출한 워크플로를 기다리게 된다). Firebase App Distribution, 자체 서버 APK 배포, 테스트 빌드 워크플로는 게이트를 거치지 않는다.

### 스토어 업로드 전 실행 확인 (`android_smoke_test`)

Play 업로드 전에, 만든 AAB를 bundletool로 APK로 바꿔 ubuntu 러너의 에뮬레이터(Android 15, x86_64)에 설치하고 실행합니다. 디버그 빌드나 단위 테스트에서는 안 보이는 릴리스 전용 크래시(R8이 지운 클래스 등)를 여기서 막습니다. React Native Expo Play 워크플로에도 같은 단계가 있습니다.

| 결과 | 조건 | 배포 |
|---|---|---|
| 통과 | 30초 뒤 프로세스가 살아 있고 앱의 `FATAL EXCEPTION`·네이티브 크래시가 없음 | 업로드 |
| 앱 크래시 | 크래시 로그가 있음, 또는 기록 없이 두 번 연속 종료 | **업로드하지 않음**, 스택은 실행 요약에 남음 |
| 에뮬레이터 정지 | 첫 화면이 떴고 크래시 기록은 없는데 에뮬레이터가 응답을 멈춤 (1회 재시도 후) | 경고만 남기고 업로드 |
| 확인 못 함 | 에뮬레이터·도구·설치 실패 (1회 재시도 후) | 경고만 남기고 업로드 |

- 기본으로 켜져 있습니다. 끄려면 `version.yml`의 `metadata.template.options.android_smoke_test: false`.
- 배포 시간이 몇 분 늘어납니다.
- 화면은 뜨지만 내용이 비어 있는 문제, 로그인 뒤에 나는 크래시는 잡지 못합니다.

**새 설치로 서버까지 닿는지 확인 (선택)**: 앱마다 성공 신호 하나를 `.github/config/store-guard.json`에 적습니다. 에뮬레이터는 매번 새로 만들어 앱 데이터가 없으므로, 빌드 안의 주소만으로 서버에 닿아야 합니다. 신호가 두 번 모두 안 나오면 업로드하지 않습니다.

```json
{"launch_check": {"log": "first server call ok"}}
```

`log`는 logcat 한 줄의 정규식(Flutter `print`, RN `console.log`), `screen_text`는 화면의 글자입니다. 첫 서버 호출이 **성공했을 때만** 나오는 값을 고릅니다. 적지 않으면 지금처럼 동작하고, 실행 요약에 "server call not checked"가 남습니다.

### 테스트 빌드 워크플로우

| 워크플로우 | 용도 | 트리거 |
|-----------|------|--------|
| `PROJECT-FLUTTER-PROJECTOPS-APP-BUILD-TRIGGER.yaml` | 빌드 트리거 감지 | `@projectops app build` / `apk build` / `ios build` 댓글 |
| `PROJECT-FLUTTER-IOS-TEST-TESTFLIGHT.yaml` | iOS 테스트 빌드 | repository_dispatch (`build-ios-app`) |
| `PROJECT-FLUTTER-ANDROID-TEST-APK.yaml` | Android APK 테스트 빌드 | repository_dispatch (`build-android-app`) |

상세 가이드: [FLUTTER-TEST-BUILD-TRIGGER.md](FLUTTER-TEST-BUILD-TRIGGER.md)

### iOS 빌드 번호와 버전 (#643)

| 항목 | 동작 |
|------|------|
| 빌드 번호 | 2024-01-01 UTC부터 지난 초 (약 8,700만), 아카이브 직전에 결정. ASC 최근 번호와 Apple 거부 메시지가 요구한 번호는 하한으로만 쓰임. 규칙은 `build_number.py` 한 곳 |
| 테스트 빌드 버전 | `version.yml` 버전. 출시되어 닫힌 버전이면 다음 패치로 빌드하고 진행 댓글에 이유를 표시 |
| 릴리스 버전 | `version.yml` 버전. 닫힌 버전이면 **빌드 전에 실패** (`version.yml` 버전을 올린 뒤 다시 실행) |
| 업로드 거부 | 너무 낮은 번호는 요구값 이상의 새 번호로 최대 5회 재시도 (Flutter 빌드는 다시 하지 않음). 닫힌 버전 거부는 테스트만 다음 패치로 재시도. 번호 중복은 그 번호가 이미 올라가 있다는 뜻이라 재업로드 없이 실패하며 다시 실행하면 새 번호를 씀 |
| 실패 사유 | 테스트 빌드는 실패 댓글에 `사유` 한 줄, 릴리스는 실행 요약과 `::error::`로 표시 |

`version_code`는 iOS와 테스트 빌드 번호에 쓰이지 않습니다 ([VERSION-CONTROL.md](VERSION-CONTROL.md#version_code-관리)). 자세한 규칙은 [FLUTTER-TEST-BUILD-TRIGGER.md](FLUTTER-TEST-BUILD-TRIGGER.md#빌드-번호-규칙)를 참고하세요.

---

## 스토어에 잘못된 설정이 나가지 않게

Secret 은 다시 읽을 수 없고 로컬 빌드는 로컬 `.env` 를 쓰므로, 옛 서버 주소가 Secret 에 남아도 아무도 모른다. 스토어 워크플로(Flutter Android·iOS, Expo Android·iOS)는 `.github/scripts/store_build_guard.py` 로 세 번 확인한다.

| 언제 | 무엇을 | 실패 조건 |
|---|---|---|
| 빌드 전 | `.github/config/public.env` 를 `.env` Secret 에 합침 | 같은 키의 값이 다름 |
| 빌드 전 | 설정의 모든 http(s) 주소를 인증서 확인을 켜고 호출 | 열리지 않음, `health_urls` 가 200 아님, `blocked_domains` 포함 |
| 제출 전 | 만든 AAB·IPA 안의 값, 릴리스에 담긴 이슈의 커밋 | 앱 안 `.env` 가 다름, 옛 도메인이 남음 |

공개 레포의 실행 로그에는 성공 줄에 키 이름과 호스트 이름을 남기지 않는다(상태 코드만). 실패와 경고에는 고칠 수 있게 그대로 적는다.

**비밀이 아닌 값(서버 주소, 약관 주소, 기능 스위치)은 `public.env` 에 두고 커밋한다.** 옮기는 방법:

```bash
python3 .github/scripts/store_build_guard.py split .env   # public.env 와 .env.secret-only 를 만든다(키 이름만 표시)
```

`public.env` 를 커밋하고 `.env.secret-only` 를 `ENV_FILE` Secret 으로 다시 등록한 뒤 그 파일은 지운다.

**iOS 권한 문구**: IPA 를 올리기 전에 `pubspec.lock` 의 플러그인(image_picker, camera, geolocator, record 등)에 필요한 `NS...UsageDescription` 이 앱 `Info.plist` 에 있는지 확인하고, 없으면 키 이름을 알려 주며 멈춘다. 목록은 `store-guard.json` 의 `usage_descriptions` 로 바꾼다(`[]` 는 그 플러그인 끄기).

설정(선택) `.github/config/store-guard.json`:

```json
{"health_urls": ["https://api.example.com/health"], "blocked_domains": ["old.example.com"],
 "skip_hosts": [], "require_issue_commits": false}
```

아무 설정이 없는 레포는 주소가 실제로 열리지 않거나 앱 안 `.env` 가 다를 때만 실패한다. 이슈 커밋 누락은 `require_issue_commits` 가 `true` 일 때만 실패하고, 아니면 경고다. 로컬·사설 IP 주소는 경고만 한다.

---

## 빠른 시작

### 1단계: 마법사로 설정 파일 생성

```bash
# iOS TestFlight 설정
open .github/util/flutter/testflight-wizard/testflight-wizard.html

# Android Play Store 설정
open .github/util/flutter/playstore-wizard/playstore-wizard.html

# Firebase App Distribution 설정
open .github/util/flutter/firebase-wizard/firebase-wizard.html

# Kakao·Google 로그인 설정
open .github/util/flutter/oauth-wizard/oauth-wizard.html
```

### 2단계: GitHub Secrets 설정

아래 [GitHub Secrets 전체 목록](#github-secrets-전체-목록)을 참고해 등록합니다.

> ⚠️ **Secret 이름은 워크플로우가 참조하는 이름과 정확히 일치해야 합니다.** 이름이 하나라도 다르면 인증서/키스토어 복원 단계에서 빌드가 실패합니다.

### 3단계: 워크플로우 설치

```bash
# npx 마법사로 Flutter 워크플로우 설치
npx projectops --mode workflows --type flutter
```

### 4단계: 테스트 빌드 실행

PR 또는 이슈에 댓글 작성:
```
@projectops app build    # Android + iOS 모두 빌드
@projectops apk build    # Android만 빌드
@projectops ios build    # iOS만 빌드
```

---

## GitHub Secrets 전체 목록

### iOS (TestFlight — 본 배포 / 테스트 빌드 공통)

| Secret | 설명 |
|--------|------|
| `APPLE_CERTIFICATE_BASE64` | Apple Distribution 인증서 `.p12` (base64 인코딩) |
| `APPLE_CERTIFICATE_PASSWORD` | `.p12` 인증서 비밀번호 |
| `APPLE_PROVISIONING_PROFILE_BASE64` | `.mobileprovision` 파일 (base64 인코딩) |
| `IOS_PROVISIONING_PROFILE_NAME` | 프로비저닝 프로파일 이름 |
| `APPLE_EXTENSION_PROVISIONING_PROFILE_BASE64` (선택) | 앱 확장(위젯 등) `.mobileprovision` (base64). TestFlight 마법사 가이드 "앱 확장" 참고 |
| `APP_STORE_CONNECT_API_KEY_ID` | App Store Connect API Key ID (10자리) |
| `APP_STORE_CONNECT_ISSUER_ID` | Issuer ID (UUID 형식) |
| `APP_STORE_CONNECT_API_KEY_BASE64` | `AuthKey_XXXXXX.p8` 파일 (base64 인코딩) |
| `IOS_BUNDLE_ID` (선택) | 번들 ID. Secret 대신 저장소 변수(`vars`)로도 지정 가능 |
| `ENV_FILE` (선택) | `.env` 파일 내용 |
| `SECRETS_XCCONFIG` (선택) | `ios/Flutter/Secrets.xcconfig` 내용 |

> **App Store Connect API 키 역할**: **App Manager 이상을 권장**합니다. 준비 단계가 이 키로 앱의 버전 목록과 최근 빌드 번호를 읽는데, Developer 역할은 읽기 권한이 **확인되지 않았습니다.** 조회가 안 되면 경고만 남기고 `version.yml` 버전으로 진행하며, 업로드가 닫힌 버전으로 거부될 때의 자동 복구는 동일하게 동작합니다. 새로 필요한 Secret은 없습니다.

### Android — Play Store 배포

| Secret | 설명 |
|--------|------|
| `RELEASE_KEYSTORE_BASE64` | 서명용 keystore `.jks` (base64 인코딩) |
| `RELEASE_KEYSTORE_PASSWORD` | keystore 비밀번호 |
| `RELEASE_KEY_ALIAS` | key alias |
| `RELEASE_KEY_PASSWORD` | key 비밀번호 |
| `GOOGLE_PLAY_SERVICE_ACCOUNT_JSON_BASE64` | Play Console 서비스 계정 JSON (base64 인코딩) |
| `GOOGLE_SERVICES_JSON` | Firebase `google-services.json` 내용 |
| `ENV_FILE` 또는 `ENV` (선택) | `.env` 파일 내용 (`ENV_FILE` 우선) |

### Android — Firebase App Distribution 배포

Play Store와 동일한 `RELEASE_*` 서명 Secret을 쓰고, 업로드 자격만 다릅니다.

| Secret | 설명 |
|--------|------|
| `RELEASE_KEYSTORE_BASE64` / `_PASSWORD` | 서명용 keystore 및 비밀번호 |
| `RELEASE_KEY_ALIAS` / `RELEASE_KEY_PASSWORD` | key alias 및 비밀번호 |
| `FIREBASE_SERVICE_ACCOUNT_JSON_BASE64` | Firebase 서비스 계정 JSON (base64 인코딩) |
| `GOOGLE_SERVICES_JSON` (선택) | Firebase `google-services.json` 내용 |
| `ENV_FILE` 또는 `ENV` (선택) | `.env` 파일 내용 |

### Android — 자체 서버(SMB) 배포

| Secret | 설명 |
|--------|------|
| `RELEASE_KEYSTORE_BASE64` / `_PASSWORD` | 서명용 keystore 및 비밀번호 |
| `RELEASE_KEY_ALIAS` / `RELEASE_KEY_PASSWORD` | key alias 및 비밀번호 |
| `SERVER_HOST` / `SERVER_USER` / `SERVER_PASSWORD` | SMB 접속 정보 |
| `GOOGLE_SERVICES_JSON` (선택) | Firebase `google-services.json` 내용 |
| `ENV_FILE` 또는 `ENV` (선택) | `.env` 파일 내용 |

> 각 워크플로우 파일 상단 `🔑 필수 GitHub Secrets` 주석이 항상 최신 기준입니다. 이 표와 어긋나면 워크플로우 주석을 신뢰하세요.

---

## 파일 위치 요약

```
.github/
├── util/flutter/
│   ├── testflight-wizard/           # iOS 마법사
│   │   ├── testflight-wizard.html
│   │   ├── testflight-wizard.js
│   │   ├── testflight-wizard.py
│   │   └── templates/
│   │       ├── ExportOptions.plist
│   │       ├── Fastfile.ios.template
│   │       └── Gemfile
│   │
│   ├── playstore-wizard/            # Android Play Store 마법사
│   │   ├── playstore-wizard.html
│   │   ├── playstore-wizard.js
│   │   ├── playstore-wizard.py
│   │   └── templates/
│   │       ├── Fastfile.playstore.template
│   │       └── build.gradle.kts.signing.template
│   │
│   ├── firebase-wizard/             # Firebase App Distribution 마법사
│   │   ├── firebase-wizard.html
│   │   ├── firebase-wizard.js
│   │   └── firebase-wizard.py
│   │
│   └── oauth-wizard/                # Kakao·Google 로그인 마법사
│       ├── oauth-wizard.html
│       ├── oauth-wizard.js
│       └── oauth-wizard.py
│
└── workflows/project-types/flutter/
    ├── PROJECT-FLUTTER-CI.yaml
    ├── PROJECT-FLUTTER-IOS-TESTFLIGHT.yaml
    ├── PROJECT-FLUTTER-IOS-STORE-QUEUE.yaml
    ├── PROJECT-FLUTTER-IOS-ASC-STATUS.yaml
    ├── PROJECT-FLUTTER-ANDROID-PLAYSTORE-CICD.yaml
    ├── PROJECT-FLUTTER-ANDROID-FIREBASE-CICD.yaml
    ├── PROJECT-FLUTTER-ANDROID-SELFHOSTED-CICD.yaml
    ├── PROJECT-FLUTTER-PROJECTOPS-APP-BUILD-TRIGGER.yaml
    ├── PROJECT-FLUTTER-IOS-TEST-TESTFLIGHT.yaml
    └── PROJECT-FLUTTER-ANDROID-TEST-APK.yaml
```

---

## 관련 문서

- [iOS TestFlight 마법사 상세](FLUTTER-TESTFLIGHT-WIZARD.md)
- [Android Play Store 마법사 상세](FLUTTER-PLAYSTORE-WIZARD.md)
- [Firebase App Distribution 마법사 상세](FLUTTER-FIREBASE-WIZARD.md)
- [OAuth 로그인 마법사 상세](FLUTTER-OAUTH-WIZARD.md)
- [테스트 빌드 트리거 상세](FLUTTER-TEST-BUILD-TRIGGER.md)

## 코드에 적힌 주소

서버 주소가 코드의 상수면 `.env` 에는 부를 것이 없습니다. `.github/config/store-guard.json` 에 `{"address_sources": ["lib/models/app_urls.dart"]}` 처럼 파일을 적으면, 그 안의 http(s) 주소를 빌드 전에 부르고, 차단 도메인이 있으면 멈추며, 만든 AAB·IPA 에 그 호스트가 있는지 확인합니다. 서버가 없는 앱은 `"has_server": false` 를 적습니다. 적지 않았는데 확인한 주소가 0개면 경고합니다.

## 200 이어야 하는 페이지

`address_sources` 는 호스트만 부릅니다. 약관 페이지나 상태 주소는 상수를 지정합니다: `{"required_pages": [{"file": "lib/links.dart", "constant": "siteBaseUrl", "path": "/privacy.html"}]}`. 그 주소가 200 이어야 하며(리다이렉트는 따라감), 상수가 파일에서 없어지면 빌드가 멈춥니다.
