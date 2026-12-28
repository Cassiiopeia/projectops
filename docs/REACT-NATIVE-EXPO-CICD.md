# React Native Expo CI/CD

> Expo 앱의 CI, 테스트 빌드, 스토어 배포를 GitHub Actions만으로 처리합니다 (EAS 없음)

---

## 개요

`--type react-native-expo`로 설치합니다 (마법사가 `app.json`과 `expo` 의존성을 보고 자동 감지하기도 합니다).
모노레포라면 앱 폴더를 넘깁니다: `--paths "react-native-expo=mobile"`.

설치되는 워크플로 6개:

| 워크플로 | 실행 시점 | 하는 일 |
|---|---|---|
| `PROJECT-REACT-NATIVE-EXPO-CI` | `develop` PR·push | 설치, `tsc --noEmit`, ESLint, Jest (프로젝트에 있는 것만) |
| `PROJECT-REACT-NATIVE-EXPO-ANDROID-TEST-APK` | 수동, 또는 `@projectops app build` / `apk build` 댓글 | `expo prebuild` > 서명된 APK를 실행 결과물로 |
| `PROJECT-REACT-NATIVE-EXPO-IOS-TESTFLIGHT` | `main` push(릴리스), 수동, `@projectops app build` / `ios build` 댓글(테스트) | `expo prebuild` > 서명된 IPA > TestFlight (릴리스 빌드는 App Store 심사까지 가능, 아래 참고) |
| `PROJECT-REACT-NATIVE-EXPO-ANDROID-PLAYSTORE-CICD` | `main` push, 수동 | 서명된 AAB > Play 스토어 내부 테스트 > 비공개 테스트 |
| `PROJECT-REACT-NATIVE-EXPO-PROJECTOPS-APP-BUILD-TRIGGER` | 이슈·PR 댓글 | 댓글의 브랜치로 테스트 APK·TestFlight 빌드 시작 |
| `PROJECT-REACT-NATIVE-EXPO-IOS-STORE-QUEUE` | 예약(보통 몇 시간 간격, 비공개 레포는 3시간 예약), 수동 | 앞선 심사가 끝나면 대기열의 가장 최신 iOS 빌드를 App Store 심사에 제출 (빌드 없음, 대기열이 비면 몇 초 만에 끝남) |
| `PROJECT-REACT-NATIVE-EXPO-IOS-RERUN` | iOS 워크플로 종료 시 | macOS 러너를 받지 못해 취소된 작업을 다시 실행하고 사유를 남김 (`IOS_RUNNER_MAX_ATTEMPTS`, `IOS_FALLBACK_RUNNER`·`IOS_FALLBACK_XCODE`) |

**`.github/config/store-deploy.json`**: Android 워크플로는 `android.promote_closed_testing`(비공개 테스트 승급)과 `wait_for_review` 를 읽습니다. 이 파이프라인은 비공개 테스트까지라 프로덕션 설정(`deploy_mode`, `production_rollout`, `release_after_approval`)은 적용하지 않고 경고로 알립니다.

`version.yml`에 `deploy_trigger_branch`가 있으면 스토어 워크플로 2개는 `main` 대신 그 브랜치에서 돕니다.

## 빌드 방식

- **EAS 없음.** `npx expo prebuild`가 러너에서 `android/`·`ios/`를 만듭니다. GitHub Actions 시간만 씁니다.
  네이티브 폴더를 커밋해 두었다면(prebuild 미사용) 그대로 빌드합니다.
- **버전.** `version.yml`이 원본입니다. `version`은 `expo.version`으로, `version_code`는 Play 스토어 릴리스의
  `expo.android.versionCode`로 들어갑니다. 릴리스 워크플로도 `app.json`을 같이 맞춥니다.
  테스트 빌드와 iOS 빌드는 시간 기반 빌드 번호(`build_number.py`)를 써서 겹치지 않습니다.
- **Android 서명**은 Gradle `-Pandroid.injected.signing.*` 속성으로 넣어 생성된 프로젝트를 고치지 않습니다.
  테스트 APK는 키 저장소가 없으면 디버그 키로 서명합니다.
- **iOS 서명.** 팀 ID를 프로비저닝 프로파일에서 읽어 prebuild 전에 `ios.appleTeamId`에 넣습니다.
  `ExportOptions.plist`와 Fastfile은 러너에서 만들고(`expo_app.py ios-signing`, Fastfile은 Flutter TestFlight 마법사 템플릿 그대로 — 두 스택의 원본이 하나입니다),
  아카이브·번호 확인·업로드·재시도는 Flutter 워크플로와 같은 `ios_release.py`가 처리합니다.
- **App Store 배포 방식 (#1631).** Flutter iOS 워크플로와 같은 이름이며 **릴리스 빌드(main push, 또는 `mode: release` 수동 실행)에만** 적용됩니다.
  `store_only`(기본, TestFlight까지) / `store_prepare`(App Store Connect 버전 준비, 제출은 사람이) / `store_submit`(심사 제출).
  수동 실행 입력 `deploy_mode`(고르지 않으면 `default`), `.github/config/store-deploy.json`(`"ios": {"deploy_mode": ...}`), 레포 변수 `IOS_DEPLOY_MODE` 순으로 정합니다.
  push는 설정 파일에 `ios.auto_submit_on_push`가 없으면 `store_only`로 낮춥니다(#816). 테스트 빌드(댓글, `mode: test`)는 항상 TestFlight까지만 갑니다.
  `STORE_RELEASE_MODE`(`auto`/`manual`, 승인 뒤 출시 주체)는 [Flutter 안내](./FLUTTER-CICD-OVERVIEW.md#출시-방식-store_release_mode)와 같습니다.
  심사 중인 이전 버전은 [`store.review_policy`](./FLUTTER-CICD-OVERVIEW.md#심사-중인-버전-storereview_policy) 규칙을 따릅니다(#1644): 심사 시작 전이면 취소하고 새 버전 제출,
  심사 중이거나 첫 출시면 건드리지 않고 대기열에 둔 뒤 `PROJECT-REACT-NATIVE-EXPO-IOS-STORE-QUEUE`(보통 몇 시간 간격)가 심사가 끝나면 가장 최신 빌드를 제출합니다.
  수동 실행 입력 `store_review`로 그 실행만 바꿀 수 있습니다. Android는 `hold`만 적용하며 내부 테스트까지만 올립니다.
  스토어 '새로운 기능' 문구는 해당 버전의 CHANGELOG입니다(수동 실행 입력 `whats_new_override`로 그 실행만 바꿉니다).
- **패키지·번들 ID**는 해석된 앱 설정(`npx expo config`, `app.config.js`도 지원)에서 읽습니다.

## GitHub Secrets

Flutter 워크플로와 이름이 같아서 스택을 바꿔도 설정을 그대로 씁니다.

| Secret | 쓰는 곳 | 필수 |
|---|---|---|
| `RELEASE_KEYSTORE_BASE64` | Play 스토어, 테스트 APK | Play 스토어: 필수. 테스트 APK: 선택(디버그 키) |
| `RELEASE_KEYSTORE_PASSWORD`, `RELEASE_KEY_ALIAS`, `RELEASE_KEY_PASSWORD` | Play 스토어, 테스트 APK | 키 저장소와 함께 |
| `GOOGLE_PLAY_SERVICE_ACCOUNT_JSON_BASE64` | Play 스토어 | 필수 |
| `APPLE_CERTIFICATE_BASE64`, `APPLE_CERTIFICATE_PASSWORD` | TestFlight | 필수 |
| `APPLE_PROVISIONING_PROFILE_BASE64` | TestFlight | 필수 (번들 ID의 App Store 프로파일) |
| `APP_STORE_CONNECT_API_KEY_ID`, `APP_STORE_CONNECT_ISSUER_ID`, `APP_STORE_CONNECT_API_KEY_BASE64` | TestFlight | 필수 |
| `IOS_BUNDLE_ID` | TestFlight | 선택 (`expo.ios.bundleIdentifier` 대신 사용) |
| `ENV_FILE` | 모든 빌드 | 선택 (앱 `.env`로 기록) |
| `GOOGLE_SERVICES_JSON`, `GOOGLE_SERVICE_INFO_PLIST` | Android·iOS 빌드 | 선택 (Firebase) |
| `FIREBASE_SERVICE_ACCOUNT_JSON_BASE64` | 테스트 APK | 선택 (Firebase App Distribution 업로드, 레포 변수 `FIREBASE_APP_ID`와 함께) |

선택 레포 변수: `NODE_VERSION`, `JAVA_VERSION`, `XCODE_VERSION`, `IOS_RUNNER`(기본 `xcode-27` = iOS 27 SDK, Xcode 26은 `macos-26`),
`IOS_DEPLOY_MODE`(기본 `store_only`), `STORE_RELEASE_MODE`(기본 `auto`),
`ANDROID_PROMOTE_TO_CLOSED_TESTING`(기본 `true`), `ANDROID_CLOSED_TESTING_TRACK`(기본 `alpha`),
`ANDROID_RELEASE_STATUS`(`completed` 또는 `draft`), `ANDROID_PACKAGE_NAME`, 테스트 APK 업로드용 `FIREBASE_APP_ID`·`FIREBASE_TESTER_GROUP`(기본 `testers`). 테스터 노트는 Flutter 테스트 빌드와 같은 형식입니다([테스터 노트](./FLUTTER-TEST-BUILD-TRIGGER.md#테스터-노트-firebase-testflight)).

## 처음 설정

1. **Play Console:** 앱을 만들고 AAB를 한 번 손으로 올립니다 (패키지가 묶이기 전에는 API로 올릴 수 없습니다).
   앱이 아직 초안이면 Play가 draft 릴리스만 받기 때문에, 업로드가 경고와 함께 draft로 다시 시도합니다
   (`ANDROID_RELEASE_STATUS=draft`로 두면 첫 시도를 건너뜁니다).
2. **App Store Connect:** 번들 ID의 앱 레코드, App Store 프로비저닝 프로파일, API 키를 만듭니다.
3. 위 Secret을 등록합니다 (예: `/pro-github secrets set`).
4. 이슈 댓글로 한 번 빌드해 봅니다: `@projectops app build <브랜치>`.

## 출시 게이트

`version.yml` 의 `metadata.template.options.release_gate.workflow` 는 여기서도 동작합니다. Play 스토어 워크플로와 TestFlight 워크플로의
출시 빌드가 지정한 재사용 워크플로를 먼저 호출하고, 실패하면 멈춥니다. 테스트 빌드(댓글, 수동 `mode: test`)는 게이트를 거치지 않습니다.
설정 방법, 긴급 우회(`RELEASE_GATE_BYPASS_REASON`), 경고는 [Flutter CI/CD 전체 가이드](FLUTTER-CICD-OVERVIEW.md#스토어-업로드-전-출시-게이트-release_gateworkflow)에 있습니다.

## 업로드 전 실행 확인

Play 업로드 전에 릴리스 AAB를 에뮬레이터에서 실행해 보고, 앱이 죽으면 업로드하지 않습니다. 판정 기준과 끄는 법은 [스토어 업로드 전 실행 확인](./FLUTTER-CICD-OVERVIEW.md#스토어-업로드-전-실행-확인-android_smoke_test)과 같습니다.

## 참고

- `expo lint`는 쓰지 않습니다. 일부 SDK에서 ESLint 9를 거부합니다. ESLint 설정이 있으면 CI가 `npx eslint .`를 돌립니다.
- 4개 ABI 네이티브 빌드는 호스팅 러너에서 오래 걸립니다. Play 스토어 작업은 90분까지 허용하고,
  테스트 APK는 `arm64-v8a`만 빌드합니다 (워크플로 env의 `ANDROID_ARCHITECTURES`).
- Expo 없는 `react-native`(bare)는 아직 앱 워크플로가 없고 버전 동기화만 설치됩니다.

스토어에 잘못된 설정이 나가지 않게 하는 확인(`public.env`, `store-guard.json`)은 [Flutter CI/CD 개요](FLUTTER-CICD-OVERVIEW.md#스토어에-잘못된-설정이-나가지-않게)와 같다.
