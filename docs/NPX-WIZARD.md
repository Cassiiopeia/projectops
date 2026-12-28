# NPX 마법사 가이드 (npx projectops)

기존 프로젝트에 템플릿을 통합·업데이트하는 유일한 공식 경로입니다. 구 `template_integrator.sh`/`.ps1`은 v4.3.0에서 지원 종료(EOF)되었고 파일도 제거되었습니다 ([상세](TEMPLATE-INTEGRATOR.md)).

- **요구사항**: Node.js 20.12 이상
- macOS / Linux / Windows 공통 단일 경로

---

## 기본 사용법

```bash
# 대화형 마법사
npx projectops

# 비대화형 (CI 등)
npx projectops --mode full --type spring,react --force

# Agent Skills만 설치
npx projectops --mode skills

# 전체 옵션
npx projectops --help
```

| 모드 | 기능 |
|------|------|
| `full` | 워크플로우 + version.yml + 이슈 템플릿 + Skills 전체 통합 |
| `version` | version.yml만 |
| `workflows` | 워크플로우만 |
| `issues` | 이슈/PR 템플릿만 |
| `skills` | Agent Skills만 |

### 첫 설치: 카드 한 장

`version.yml`이 아직 없는 저장소에서는 마법사가 저장소를 읽어 카드 한 장을 보여 줍니다. 범위, 프로젝트 타입, 버전, 브랜치, 릴리스 구성, 배포, PR 댓글, 저장소 언어, 스킬을 넣을 AI 도구가 각각 어느 파일에서 알아냈는지와 함께 나옵니다. 아래에는 추가·수정될 파일 수와 `deploy` 브랜치를 어떻게 할지가 적힙니다. **Enter를 누르면 시작**하고, 커밋이나 push는 하지 않습니다.

- 바꾸고 싶은 것만 바꿉니다. 행을 고르고(화살표, `j`/`k`, 번호) 답하면 카드로 돌아옵니다.
- 배포는 저장소에 근거가 없으면 **안 함**입니다. 근거는 `vercel.json`, 또는 템플릿이 배포할 수 있는 타입의 `Dockerfile`입니다. 직접 만든 배포 워크플로우는 그대로 둡니다.
- 프로젝트 타입을 알려 주는 파일이 없으면 타입만 묻습니다.
- 카드에서 취소하거나 Ctrl+C를 누르면 아무것도 만들지 않습니다. `NO_COLOR`로 색을 끕니다.

이미 설치한 저장소의 업데이트와 비대화형 실행(`--force`)은 전과 같습니다.

선택 값은 전부 `version.yml`의 `metadata.template.options.*`에 저장되어, 다음 업데이트 시 재질문 없이 재사용됩니다.

> **마법사가 묻지 않는 옵션**: `semver_auto`(릴리스 버전 승격 폭, #546)는 질문 목록에 없습니다.
> 신규 통합은 `true`로 기록되고, **이미 통합된 레포는 업데이트를 해도 켜지지 않습니다**
> (기존 레포의 버전이 예고 없이 minor로 튀지 않게 하는 안전장치). 켜려면 `version.yml`의
> `metadata.template.options.semver_auto`를 직접 `true`로 바꾸면 됩니다.
> 판정 규칙은 [VERSION-CONTROL.md](VERSION-CONTROL.md) 참조.

---

## 프로젝트 성격(intent) 우선 질문 (#485)

두 개의 배포 축을 낱개로 물으면 "이게 나한테 해당되나?"를 판단하기 어렵습니다. 그래서 마법사는 타입 확정 직후 **프로젝트 성격을 먼저 한 번** 묻고, 그 답이 아래 두 축을 유도합니다.

| 선택 | 뜻 | 배포(deploy) 질문 | publish 질문 |
|------|-----|------------------|-------------|
| `app` | 실행물을 서비스한다 | 물음 | **스킵** (`publish=[]`) |
| `library` | 라이브러리/패키지를 배포한다 | **스킵** (`deploy=none`) | 물음 |
| `both` | 둘 다 | 물음 | 물음 |
| `none` | 둘 다 아니다 | **스킵** (`none`) | **스킵** (`[]`) |
| `manual` | 직접 고르겠다 | 물음 | 물음 |

- 저장 위치: `version.yml`의 `metadata.template.options.intent`
- 비대화형: `--intent app|library|both|none|manual`
- 구 version.yml처럼 `intent` 키가 없으면 저장된 `deploy`/`publish` 값에서 **자동 역추론**합니다 (하위호환). `--intent`를 지정하고 해당 축 플래그를 생략하면 intent가 그 축을 유도합니다.
- 수정 메뉴에는 "프로젝트 성격" 항목과 개별 축 항목이 함께 있습니다. 성격을 바꾸면 축이 재유도되고, 개별 축 항목은 그 축만 세밀 조정합니다.

---

## 배포/publish 2축 (#439)

배포는 서로 독립인 **두 개의 축**으로 표현됩니다. 위 intent 질문의 답에 따라 물어볼 축이 결정됩니다.

| 축 | 의미 | 다중성 | 값 | version.yml 키 |
|----|------|--------|-----|---------------|
| **deploy** | 실행물(서버/앱)을 어디에 올리나 | **택1** | `docker-ssh`(기본) · `vercel` · `none` | `options.deploy` |
| **publish** | 라이브러리/패키지를 어느 레지스트리에 내나 | **0..n 공존** | `nexus` · `npm` · `github-packages` | `options.publish` 배열 |

```bash
# 비대화형 지정
npx projectops --deploy docker-ssh --publish nexus,npm
```

### 축별로 포함되는 워크플로우

| 선택 | 포함되는 워크플로우 | 원본 위치 |
|------|-------------------|----------|
| `--deploy docker-ssh` | 각 타입의 서버 배포 세트 (Spring: SIMPLE/NONSTOP-TRAEFIK/NONSTOP-NGINX/PR-PREVIEW, Python: SIMPLE-CICD/NONSTOP-TRAEFIK/PR-PREVIEW, React: CICD/NONSTOP-TRAEFIK, Rust: SIMPLE-CICD. Rust 는 `Dockerfile` 이 있을 때만 기본값. 다른 서버 타입과 함께면 Rust 폴더에 자기 `Dockerfile` 이 있어야 설치) | `project-types/<type>/server-deploy/` |
| `--deploy-style simple` (기본) · `nginx` · `traefik` | 위 세트에서 **설치하고 push 때 실행할 배포 하나**. nginx는 Spring만, traefik은 Spring·React·Python. 없는 타입은 단일 컨테이너 배포 | 위와 같음 |
| `--deploy vercel` | `PROJECT-COMMON-VERCEL-DEPLOY` (VERCEL_TOKEN·VERCEL_ORG_ID·VERCEL_PROJECT_ID secret 필요) | `project-types/common/deploy/vercel/` |
| `--deploy none` | 서버 배포 워크플로우 제외 | - |
| `--publish nexus` | `PROJECT-SPRING-NEXUS-CI` / `-NEXUS-PUBLISH` | `project-types/spring/publish/nexus/` |
| `--publish npm` | `PROJECT-NODE-NPM-PUBLISH` (NPM_TOKEN secret) | `project-types/node/publish/npm/` |
| `--publish github-packages` | `PROJECT-SPRING-GITHUB-PACKAGES-PUBLISH` | `project-types/spring/publish/github-packages/` |
| `--publish crates` | `PROJECT-RUST-CRATES-PUBLISH` (CARGO_REGISTRY_TOKEN secret) | `project-types/rust/publish/crates/` |
| `--publish github-release` | `PROJECT-RUST-BINARY-RELEASE` | `project-types/rust/publish/github-release/` |
| `--secret-backup` | `PROJECT-COMMON-SECRET-FILE-UPLOAD` (opt-in) | `project-types/common/secret-backup/` |

crates.io 첫 게시는 설치할 때가 아니라 릴리스 브랜치에 다음 push 가 들어올 때 일어나고, 올린 버전은 지울 수 없습니다. 손으로 실행하면 `publish` 를 켜지 않는 한 dry-run 입니다. 게시 전에 사람 확인을 더 두려면 워크플로 job 에 GitHub Environment 승인을 거세요.

### 타입별 축 적용성 (#498)

두 축은 **타입에 따라 적용 자체가 안 될 수 있습니다.** 선택한 타입 집합의 합집합만 선택지로 노출됩니다.

| 타입 | deploy | publish |
|------|--------|---------|
| `spring` | `docker-ssh` · `vercel` | `nexus` · `github-packages` |
| `react` · `python` | `docker-ssh` · `vercel` | 없음 |
| `node` | `vercel` | `npm` |
| `rust` | `docker-ssh` | `crates` · `github-release` |
| `flutter` · `react-native` · `react-native-expo` | 없음 | 없음 |
| `basic` | 없음 | 없음 |

publish 는 그 타입에 워크플로우가 있는 대상만 보입니다. 선택한 타입 어디에도 없으면 publish 질문을 건너뜁니다.

- **두 축이 모두 빈 타입만 골랐다면 intent 질문까지 통째로 스킵**하고 `deploy=none`·`publish=[]`로 조용히 확정합니다. 모바일 앱 타입은 스토어 배포(Play Store/TestFlight/Firebase) 워크플로우가 타입 자체에 항상 포함되므로 서버 deploy 축과 무관하고, 레지스트리 publish 개념도 없습니다.
- 저장값이나 CLI 값이 적용 불가한 타입이면 **정리**됩니다. publish 대상이 빠지면 한 줄로 알리고(종료 코드 0), deploy 값 정리는 따로 알리지 않습니다 (구버전에서 flutter 단독인데 `deploy: docker-ssh`가 저장된 레포도 업데이트 시 `none`으로 정리됨 — 복사 결과는 어차피 동일).
- 수정 메뉴도 적용 불가한 축 항목("프로젝트 성격"·"배포 방식"·"publish 타겟")을 숨깁니다. 타입을 바꾸면 다음 진입부터 다시 노출됩니다.

### 알아둘 규칙
- **구 플래그 deprecated**: `--nexus`/`--npm-publish`는 각각 `--publish nexus`/`--publish npm`으로 해석되며 경고가 출력됩니다 (`--nexus`는 추가로 `--deploy none` 함의). 1 minor 유지 후 제거 예정.
- version.yml의 구 키(`nexus`/`npm_publish`)는 업데이트 시 신 축으로 자동 변환·기록됩니다.

---

## 모노레포 경로 (`project_paths`)

타입별 프로젝트가 서브폴더에 있으면 경로를 지정합니다. 상세는 [버전 관리](VERSION-CONTROL.md) 참조.

```bash
npx projectops --paths "flutter=app,react=client"
```

---

## 레거시 워크플로우 자동 마이그레이션 (#470)

`full`/`workflows` 모드로 통합·업데이트하면 마법사가 대상 레포의 **구세대 템플릿 워크플로우 잔재를 자동 감지**합니다. 구 워크플로우가 신 워크플로우와 공존하면 릴리스 PR 이중 처리·CI 중복 실행 같은 실해가 발생하기 때문입니다.

### 2티어 안전 정책

| 티어 | 판정 기준 | 조치 |
|------|----------|------|
| **safe** | 순수 리네임·대체 (공존 시 중복 실행 실해) | 대화형: 확인 1회 후 `.bak` 무해화 / 비대화형(`--force`): 자동 무해화 |
| **confirm** | 배포 파이프라인일 수 있음 (그 레포의 유일한 현역 배포 가능성) | 기본은 건드리지 않고 완료 요약·`--mode doctor`에 목록과 `git rm` 명령을 표시. 대화형은 `.bak` 여부를 묻고(기본 아니오), 비대화형은 `--remove-legacy`일 때만 `.bak` (#809) |

### 보장 사항

- **커스텀 워크플로우 불가침**: 레지스트리는 정확한 파일명 매칭만 사용합니다 (글롭 금지). 사용자가 직접 만든 워크플로우는 절대 건드리지 않습니다.
- **복원 가능**: safe 조치는 삭제가 아니라 `.bak` 확장자 무해화입니다. 되돌리려면 `.bak`을 제거하면 됩니다.
  ```bash
  mv .github/workflows/PROJECT-OLD-NAME.yaml.bak .github/workflows/PROJECT-OLD-NAME.yaml
  ```
- **멱등**: 같은 명령을 다시 실행해도 이미 처리된 항목은 재조치되지 않습니다.

### 감지 대상 (v4.3.x 스냅샷)

전체 목록의 SSOT는 `src/core/migrations/registry.js`입니다 (총 56항목). 요약:

| 분류 | 수 | 내용 |
|------|-----|------|
| **workflow / safe** | 18 | 1세대 리네임(`PROJECT-VERSION-CONTROL` 등), 구명칭 릴리스 워크플로우(`PROJECT-AUTO-CHANGELOG-CONTROL`·`PROJECT-COMMON-AUTO-CHANGELOG-CONTROL` → `PROJECT-COMMON-RELEASE-CHANGELOG`), 리브랜딩 리네임(`PROJECT-FLUTTER-SUH-LAB-APP-BUILD-TRIGGER` → `PROJECT-FLUTTER-PROJECTOPS-APP-BUILD-TRIGGER`), next 타입 폐지(`PROJECT-NEXT-CI`/`-CICD` → `PROJECT-REACT-*`), 구 확장자(.yml) CI 등 |
| **workflow / confirm** | 23 | SYNOLOGY 세대 배포 7종, 1세대 Spring/Python/Android/iOS 배포, AUTO-FILE-UPLOAD 계열, 구 Nexus publish 계열 등 — 전부 "현역 배포일 수 있음"이라 안내만 |
| **util-file / safe** | 12 | `.github/util/` 모듈 안의 폐기 파일 (Flutter 마법사 스크립트 Python 단일화 등). util 복사는 overlay라 구 파일을 지우지 않으므로 registry가 유일한 정리 경로 |
| **root-file / safe** | 2 | `SUH-DEVOPS-TEMPLATE-SETUP-GUIDE.md`·`SETUP-GUIDE.md` → `.github/PROJECTOPS-SETUP-GUIDE.md` (구 설치 가이드 잔재) |
| **legacy-dir / ask** | 1 | `docs/suh-template/` → `docs/projectops/` (스킬 산출물 폴더 구명칭 — 사용자 문서 보존 이동) |

### 고아 워크플로우 정리 (#487) — 레거시 마이그레이션과 다릅니다

레지스트리는 **리네임·폐기 전용**입니다. **타입 선택을 해제해서 남는 워크플로우**는 레지스트리가 아니라 `src/core/orphan-workflows.js`가 **템플릿 인벤토리 대조**로 동적 감지합니다.

- 예: `--type spring,flutter`로 통합했다가 `--type spring`으로 바꾸면, 남아 있는 `PROJECT-FLUTTER-*`가 고아로 감지됩니다.
- 판정은 **정확한 파일명 일치**만 사용합니다 (글롭·prefix 매칭 금지 → 사용자 커스텀 워크플로우 불가침).
- 대화형은 확인 후 `.bak` 무해화, **비대화형은 안내만 출력**하고 건드리지 않습니다.
- `common/`은 타입이 아니므로 고아 판정 대상에서 제외됩니다.

### 마이그레이션 실행 기록 (#493·#494)

`full`/`workflows` 마법사가 끝나면 **대상 레포**의 `docs/projectops/migration/`에 실행 기록 3계층이 남습니다. 무엇이 왜 바뀌었는지 사후 추적할 수 있습니다.

| 계층 | 파일 | 내용 |
|------|------|------|
| 1 | `PROJECTOPS-MIGRATION-GUIDE.md` | 고정 헤더(AI 해석 가이드라인) + 실행 엔트리 append-only. 동적 체크리스트, 통과한 breaking change 전문, yaml 메타 |
| 2 | `{stamp}_v{from}_to_v{to}.jsonl` | 파일별 결정·env 치환 전후값 이벤트 (파일명 grep으로 인과 추적) |
| 3 | `{stamp}_..._.log` | 터미널 출력 원문 미러 |

- 가이드의 워크플로우 목록·env 값은 2계층 이벤트에서 **파생**됩니다 (단일 소스).
- 민감값(PAT·token·secret·password 키)은 이벤트 기록 시 **자동 제거**됩니다.

## 수정한 워크플로는 건너뜁니다 — 병합하려면 incoming과 비교 (#654)

워크플로를 직접 고쳐 쓴 저장소에서 마법사를 다시 돌리면, 고친 파일은 **덮어쓰지 않고 그대로 둡니다**(사용자 보호).
대신 종료 화면에 건너뛴 파일과 새 템플릿과의 차이 줄 수, 비교 명령을 보여줍니다.

```bash
diff -u .github/workflows/<파일> .github/.projectops/incoming/<파일>
# Windows 등 diff가 없으면
git diff --no-index .github/workflows/<파일> .github/.projectops/incoming/<파일>
```

- 새 템플릿 사본은 `.github/.projectops/incoming/`에 저장됩니다. 이 폴더는 자체 `.gitignore`로 추적되지 않으며, 실행할 때마다 최신 템플릿으로 덮어씁니다.
- `.github/workflows/`에는 사본을 만들지 않습니다(그 자리의 파일은 GitHub이 실제 워크플로로 실행하기 때문입니다).
- 필요한 변경만 워크플로에 직접 옮겨 반영하세요. 사본 저장에 실패해도 마법사는 경고만 남기고 정상 종료합니다.
- 건너뛴 파일과 diff 줄 수는 실행 기록(로그, `PROJECTOPS-MIGRATION-GUIDE.md` 체크리스트)에도 남습니다.

## 고친 이슈 템플릿과 라벨 목록은 유지합니다 (#1557)

`full`·`issues` 모드에서 `.github/ISSUE_TEMPLATE/`, `.github/DISCUSSION_TEMPLATE/`, `.github/PULL_REQUEST_TEMPLATE.md`, `.github/config/issue-labels.yml` 에도 같은 규칙을 씁니다.

- 지난번에 설치한 내용(또는 지금까지 배포한 모든 판)과 다른 파일은 그대로 두고, 새 판은 `.github/.projectops/incoming/` 에 저장한 뒤 완료 화면에 비교 명령과 함께 표시합니다.
- 고치지 않은 파일은 전처럼 갱신됩니다.

## 고친 스크립트와 설정도 유지합니다

`.github/scripts/`, `.github/util/`, `.github/config/` 파일도 덮어쓰지 않습니다. 설치 기록이 없는 레포는 템플릿 git 이력에 있는 판과 같은지로 판단하고, 이력을 받지 못하면 고친 파일로 봅니다.

- 그대로 둔 파일(워크플로 포함)마다 빠진 수정의 제목과 이슈 번호를 화면과 실행 기록(`.jsonl`)에 남깁니다. 기준 판은 내 사본과 가장 가까운 배포 버전입니다.
- 설치 뒤와 `--mode doctor` 에서 워크플로가 호출하는 스크립트, 명령, 옵션, import 이름이 설치된 스크립트에 있는지 대조합니다. 스크립트를 실행하지는 않습니다.
- 자동 병합은 하지 않습니다.

### 기여자 가이드라인 — 워크플로우를 리네임/삭제할 때

템플릿에서 워크플로우나 루트 파일, `.github/util/` 안의 파일을 리네임·폐기하면 **반드시 구 이름을 `src/core/migrations/registry.js`에 한 줄 추가**합니다. 이것이 기존 통합 레포의 구 파일을 자동 정리하는 유일한 경로입니다 (레거시 마이그레이션은 전부 이 레지스트리 한 곳에서 관리).

1. 항목 스키마: `id`(kebab-case) · `category`(`"workflow"` | `"root-file"` | `"util-file"` | `"legacy-dir"`) · `tier` · `file`(정확한 파일명·경로, 글롭 금지) · `replacedBy`(없으면 null) · `since` · `reason` · `contentMarker`(선택 — 파일명이 범용적일 때 오탐 방지) · `settingsExtractor`(선택 — 무해화 직전 사용자 커스텀 설정을 version.yml로 이관)
2. **tier 판단 기준**: 실해로 고른다 —
   - `safe`: 신형이 같은 기능을 완전 대체(순수 리네임). 공존 시 이중 트리거가 실해
   - `confirm`: 배포 파이프라인일 수 있음. 오살하면 그 레포의 배포가 끊긴다 → 자동 조치 금지
3. 레지스트리 항목이 **현행 배포 세트와 겹치지 않는지**(살아있는 워크플로우 오살 방지) 직접 확인한다.

---

## 관련 문서

- [Template Integrator EOF 안내](TEMPLATE-INTEGRATOR.md) — 구 스크립트 → npx 플래그 대응표
- [버전 관리](VERSION-CONTROL.md) — version.yml·모노레포 project_paths
- [체인지로그 자동화](CHANGELOG-AUTOMATION.md#릴리스-노트-provider-사다리) — 릴리스 노트 provider 사다리

## 업데이트가 설치하지 않는 워크플로우 (#810)

업데이트는 템플릿에 있는 파일을 전부 다시 깔지 않습니다. 아래 경우에는 건너뛰고 완료 화면에 이유를 보여 줍니다. 되살릴 수 있게 렌더된 사본을 `.github/.projectops/incoming/`에 남깁니다.

| 이유 | 조건 |
|---|---|
| `new-on-update` | 설치 뒤에 생긴 파일. 갱신은 있는 파일만 다루고, `--add-workflows` 나 이번 실행에서 고른 배포·발행·타입·기능의 파일, 은퇴 파일의 대체본만 더한다 (대화형은 물음) |
| `deleted-by-user` | 예전에 마법사가 깔았는데(baseline 기록 있음) 지금 없다 = 직접 지웠다 |
| `excluded` | `version.yml`의 `metadata.template.options.excluded_workflows`에 파일명을 적었다 |
| `no-dev-branch` | `develop`에서만 도는 워크플로우인데 원격에 개발 브랜치가 확실히 없다 (원격을 확인할 수 없으면 설치한다) |

```yaml
options:
  excluded_workflows: ["PROJECT-COMMON-TEMPLATE-UTIL-VERSION-SYNC.yml", "PROJECT-SPRING-NONSTOP-NGINX-CICD.yaml"]
```

- 설치 기록이 없는 파일은 배포한 판 그대로일 때만 갱신하고, 아니면 두고 새 판을 `incoming/` 에 둔다. 고친 적 있는 은퇴 워크플로우도 `--force` 에서는 치우지 않는다.
- `semver_auto` 값이 없고 설치된 워크플로우가 커밋 종류를 보지 않던 저장소는 `false` 를 적어 patch 방식을 유지한다.
- `--force`에서 `example.com` 같은 예시 기본값은 채우지 않고 `__SERVICE_DOMAIN__` 토큰을 남깁니다. 완료 화면의 "미치환" 안내에 나오면 직접 채우세요.
- 템플릿만 바뀐 파일을 갱신할 때 사용자가 고른 env 값(예: `JAVA_VERSION: "17"`)은 유지합니다.
