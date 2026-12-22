# projectops 설치 안내

설치는 끝났습니다. 커밋해서 push 하면 릴리스 자동화가 동작합니다. 아래는 선택이거나 그 기능을 쓸 때만 필요합니다.

## 1. 커밋, push, deploy 브랜치 만들기

```bash
git add .
git commit -m "chore: set up projectops"
git push -u origin main
git fetch origin main
git push origin origin/main:refs/heads/deploy
```

작업은 `main` 에서 합니다. 릴리스할 때는 `main` → `deploy` PR 을 만듭니다. 버전 확정, 릴리스 노트 작성, 자동 머지까지 이어집니다.

- 브랜치 이름은 `version.yml` 을 따릅니다. 설치 화면에 다른 이름이 나왔다면 그 이름을 씁니다.
- `deploy` 는 `main` 에 워크플로가 올라간 뒤에 만듭니다. 릴리스 PR 은 받는 브랜치의 워크플로 파일로 실행됩니다.
- 개발 브랜치를 따로 쓰기로 했다면 그 브랜치에서 작업하고 `main` 으로 PR 을 보냅니다.

## 2. 배포용 Secret

설치 화면에 워크플로가 필요로 하는 Secret 이 나옵니다. **Settings > Secrets and variables > Actions** 에 등록합니다. 등록 전에는 그 워크플로가 실패합니다. 화면에 `__NAME__` 값이 나왔다면 `.github/workflows/` 에서 직접 채웁니다.

## 3. AI 릴리스 노트 (선택)

릴리스 노트는 키 없이도 커밋 메시지로 만들어지며 무료입니다. 문장을 다듬고 싶으면 Secret 하나를 등록합니다.

| 서비스 | Secret 이름 | 무료 |
|---|---|---|
| [Google Gemini](https://aistudio.google.com/apikey) | `GEMINI_API_KEY` | 가능 |
| Groq | `GROQ_API_KEY` | 가능 |
| Mistral | `MISTRAL_API_KEY` | 가능 |
| OpenAI | `OPENAI_API_KEY` | 불가 |
| Anthropic | `ANTHROPIC_API_KEY` | 불가 |

키가 틀리거나 한도를 넘어도 릴리스는 멈추지 않고 커밋 요약으로 만듭니다.

## 4. GitHub 토큰 (선택)

없어도 릴리스는 동작합니다. 브랜치 보호 규칙 때문에 자동 머지가 막히거나 후속 워크플로가 안 돌 때 등록합니다.

1. GitHub > Settings > Developer settings > Personal access tokens (classic) > Generate new token, 권한 `repo` 와 `workflow`
2. 저장소 Secret `_GITHUB_PAT_TOKEN` 으로 등록

## 5. 라벨 만들기 (권장)

**Actions** 탭 > **PROJECT-SYNC-GITHUB-LABELS** > **Run workflow** 를 한 번 실행합니다. 실행하지 않으면 상태 라벨이 레포에 없어 라벨 기반 자동화가 조용히 무시됩니다.

## 6. CodeRabbit (골랐을 때만)

[coderabbit.ai](https://coderabbit.ai) 에 GitHub 로 로그인해 이 저장소를 켭니다. 공개 저장소는 무료(시간당 3회), 비공개는 유료입니다.

<!-- projectops:setup-wizards -->
## 스토어·배포 설정 마법사

스토어 배포 워크플로는 아래 마법사가 만드는 Secret 과 파일이 있어야 동작합니다. 브라우저로 열어 단계대로 진행합니다.

<!-- generated: project-types:setup-wizards -->
- **iOS TestFlight wizard**: [`.github/util/flutter/testflight-wizard/testflight-wizard.html`](.github/util/flutter/testflight-wizard/testflight-wizard.html) · [guide](https://cassiiopeia.github.io/projectops/ko/flutter-testflight-wizard) <!-- type:flutter -->
- **Android Play Store wizard**: [`.github/util/flutter/playstore-wizard/playstore-wizard.html`](.github/util/flutter/playstore-wizard/playstore-wizard.html) · [guide](https://cassiiopeia.github.io/projectops/ko/flutter-playstore-wizard) <!-- type:flutter -->
- **Firebase App Distribution wizard**: [`.github/util/flutter/firebase-wizard/firebase-wizard.html`](.github/util/flutter/firebase-wizard/firebase-wizard.html) · [guide](https://cassiiopeia.github.io/projectops/ko/flutter-firebase-wizard) <!-- type:flutter -->
- **Kakao and Google sign-in wizard**: [`.github/util/flutter/oauth-wizard/oauth-wizard.html`](.github/util/flutter/oauth-wizard/oauth-wizard.html) · [guide](https://cassiiopeia.github.io/projectops/ko/flutter-oauth-wizard) <!-- type:flutter -->
<!-- /generated -->

빠진 것은 에이전트에게 "스토어 배포 준비됐는지 확인해줘"라고 하면 `pro-github` 의 `secrets check` 가 알려 줍니다. Secret 값은 읽지 않습니다.
<!-- /projectops:setup-wizards -->

## 설치 확인

```bash
npx projectops --mode doctor
```

저장소 설정까지 보려면 `GITHUB_TOKEN` 을 함께 넘깁니다. 옵션 변경과 업데이트는 `npx projectops` 를 다시 실행합니다.

## 에이전트 스킬 (선택)

`npx projectops --mode skills` 로 Claude Code, Cursor, Codex, Gemini CLI, Copilot, PI, omp 에 설치합니다.

## 문제 해결

- **워크플로가 안 돕니다**: 실행 대상 브랜치에 워크플로 파일이 있는지 확인합니다.
- **`Permission denied to github-actions[bot]`**: `repo`, `workflow` 권한의 classic 토큰인지와 조직 토큰 정책을 확인합니다. 조직 저장소는 "Allow GitHub Actions to create and approve pull requests" 와 "Allow auto-merge" 도 켭니다.
- **버전 파일이 서로 다릅니다**: `.github/scripts/version_manager.sh sync`

[문서](https://cassiiopeia.github.io/projectops/ko/) · [문제 신고](https://github.com/Cassiiopeia/projectops/issues/new/choose)
