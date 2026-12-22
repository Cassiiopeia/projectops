# projectops에 기여하기

도움을 주셔서 감사합니다. 이 문서는 아이디어에서 병합된 PR까지 필요한 것만 담았습니다.
영문 원본은 [CONTRIBUTING.md](../../CONTRIBUTING.md)입니다. 두 문서가 다르면 영문이 기준입니다.

## 이 프로젝트는

projectops는 저장소에 GitHub Actions 워크플로우, 버전 관리, 이슈/PR 템플릿, 에이전트 스킬을 설치하는
템플릿이자 설치기(`npx projectops`)입니다. 구조는 [docs/NPX-WIZARD.md](../NPX-WIZARD.md)와
[docs/SKILLS.md](../SKILLS.md)에서 시작하세요.

## 기여 방법

- **버그, 기능 요청**: 이슈를 열어 주세요. 이슈 폼을 쓰고, 설치기 문제는 projectops 버전, OS, 실행 로그를 함께 적어 주세요.
- **질문**: 이슈 대신 [Discussions](https://github.com/Cassiiopeia/projectops/discussions)를 써 주세요.
- **작은 수정**: `good first issue`, `help wanted` 라벨이 붙은 이슈를 찾아보세요.
- **작업 전에 이슈 맡기**: `good first issue`·`help wanted` 이슈에 `/assign` 한 줄 댓글을 남기면 봇이 담당자로 지정합니다(`/unassign`으로 내려놓기). 같은 일을 두 사람이 고치는 것을 막기 위해서입니다. 봇 답글에 해제 시각(UTC)이 적힙니다. 그때까지(7일, draft PR도 인정) 연결된 PR이 없으면 지정이 풀리고 다른 사람이 맡을 수 있으며, 5일째에 한 번 알림이 오며, 알림 뒤 2일이 지나기 전에는 풀리지 않습니다. 이 저장소에서 PR이 처음 병합되기 전에는 PR 없는 담당을 1개, 그 뒤로는 2개까지 맡을 수 있습니다. `needs triage`·`status: on hold`·`status: feedback` 라벨 이슈는 맡을 수 없고, 같은 이슈에서 봇이 두 번 해제한 뒤에는 메인테이너에게 요청해 주세요. PR이 열린 뒤에는 리뷰를 기다리는 동안 담당이 유지됩니다. PR이 작성자를 기다리는데(draft, 그 뒤로 푸시나 댓글이 없는 변경 요청, 실패한 검사) 14일 동안 커밋도 댓글도 없으면 봇이 `stale` 라벨을 붙이고, 그 알림 뒤 7일 동안 움직임이 없으면 PR을 닫고 이슈를 풉니다. 댓글을 달면 바로, 푸시하면 다음 일일 점검에서 라벨이 빠집니다. 병합 없이 닫힌 PR은 다음 일일 점검에서 이슈를 풉니다. 맡지 않고 PR부터 열었다면, 비어 있는 `good first issue`·`help wanted` 이슈에 `Fixes #<번호>`가 있고 한도 안이면 다음 일일 점검에서 봇이 그 이슈를 맡겨 줍니다. 이미 다른 사람이 맡았거나, 한도를 넘었거나, 전에 그 이슈에서 담당이 해제된 적이 있으면 PR에 `needs issue assignment` 라벨이 붙고 열린 채로 기다리다가, 그 담당이 풀리면 이슈를 받습니다. 봇은 담당이 없다는 이유로 PR을 닫지 않습니다. PR은 `develop`을 대상으로 열고 본문에 `Fixes #<번호>`를 적어 주세요.
- **큰 변경**(새 프로젝트 타입, 새 워크플로우, 동작 변경): 코드를 쓰기 전에 이슈를 열고 메인테이너의 방향 확인을 기다려 주세요.

## 개발 환경

Node.js 20.12 이상, Python 3.12(스크립트와 스킬 테스트용), Git이 필요합니다.

```bash
git clone https://github.com/<본인>/projectops.git
cd projectops
git remote add upstream https://github.com/Cassiiopeia/projectops.git
python3 -m pip install pytest pyyaml
```

Windows에서는 `python3` 대신 `python`을 쓰세요. `python3`가 Microsoft Store 스텁일 수 있습니다.

## 테스트

```bash
npm test
python3 -m pytest scripts/tests/ .github/scripts/test/ -q
python3 .github/util/flutter/_shared/check-consistency.py   # Flutter 마법사를 고쳤을 때만
```

CI는 Linux, macOS, Windows에서 같은 명령을 돌립니다. 설치기는 macOS(bash 3.2, BSD 도구)와 Windows에서도 동작해야 하므로
`.sh` 파일에 Linux 전용 문법을 쓰지 마세요.

## 번역

새 언어는 코드가 아니라 파일을 더해서 추가합니다. [docs/TRANSLATING.md](../TRANSLATING.md)를 보세요.

## 포크에서 기여한다면

다음 절의 브랜치 이름과 커밋 형식은 지키지 않아도 됩니다. 이 규칙은 메인테이너의 자동화(이슈 헬퍼, 버전 승격)를 위한
것이지 여러분의 PR을 위한 것이 아닙니다.

- 브랜치 이름은 자유입니다.
- 커밋 메시지는 [Conventional Commits](https://www.conventionalcommits.org/ko/) 형식으로 써 주세요 (`fix: 빈 version.yml 처리`).
- PR 제목도 같은 타입으로 시작해 주세요 (`fix:`, `feat:`, `docs:`). 메인테이너가 squash로 머지하면서 제목을 이 프로젝트
  형식으로 바꿉니다. 이 제목이 다음 버전을 정하므로, `feat!:`는 기존 사용자의 설정이나 CLI 인자가 더 이상 동작하지 않을 때만 씁니다.

## 브랜치와 커밋 (메인테이너)


- 브랜치 이름은 `YYYYMMDD_#<이슈번호>_<짧은 제목>`입니다. 이슈 헬퍼 봇이 이슈에 정확한 이름을 댓글로 알려 줍니다.
- `develop`에 완료된 작업이 모이고, `main`은 릴리스 PR로만 갱신됩니다. PR은 `develop`으로 열어 주세요.
- 커밋 메시지: `<이슈 제목> : <type> : <변경 내용> <이슈 URL>`
  - `type`은 `feat`, `fix`, `docs`, `chore`, `refactor`, `test` 중 하나입니다.
  - `feat`는 다음 릴리스를 minor, `feat!`는 major, 나머지는 patch로 올립니다. `!`는 기존 사용자의 설정이나 CLI 인자가 더 이상 동작하지 않을 때만 붙입니다.

- `main`을 대상으로 열린 포크 PR을 머지할 때(메인테이너): 대상 브랜치를 `develop`으로 바꾼 뒤, squash 머지 전에 "Files changed" 목록을 확인합니다. `main`에서 딴 브랜치는 `main`에만 있는 릴리스 커밋(버전 줄, 플러그인 매니페스트, `package.json`)을 squash에 함께 싣습니다. 기여 내용 말고 다른 파일이 보이면 기여자에게 `develop` 기준으로 rebase를 부탁합니다.

## 릴리스

- 릴리스는 `develop`에 완료된 작업이 모이는 대로 나갑니다. 하루에 여러 번 나가는 날도 많습니다. 업데이트를 덜 받고 싶은 사용자를 위한 안정 채널은 [#796](https://github.com/Cassiiopeia/projectops/issues/796)에서 다룹니다.
- 릴리스 PR의 제목은 `🚀 Deploy <날짜>-v<버전>`입니다. PR 목록에서 숨기려면 `is:pr -head:develop`로 거르세요.
- 이 프로젝트는 활발히 유지보수됩니다. PR은 `.github/CODEOWNERS`에 적힌 코드 오너가 리뷰합니다.

## PR 체크리스트

- [ ] 변경을 설명하는 이슈가 있고 PR이 연결돼 있다
- [ ] 로컬에서 검사가 통과하고 변경을 직접 실행해 봤다. 새 테스트는 커밋하지 않는다
- [ ] 사용자에게 보이는 문구는 영문으로 쓰고 `src/i18n/`을 거친다. 한국어는 `ko` 카탈로그에 둔다. 워크플로우와 스크립트가 사용자 레포에 게시하는 문구는 `.github/scripts/i18n/`을 거친다 ([docs/TRANSLATING.md](../TRANSLATING.md) 참고)
- [ ] 공통 워크플로우를 고쳤다면 `.github/workflows/`와 `.github/workflows/project-types/common/` 두 사본을 모두 고쳤다
- [ ] 워크플로우에 `permissions:`가 있고, 새 워크플로우에는 `workflow_dispatch`와 `concurrency`가 있다

## 코드 규칙

- **설치기(`src/`)**: ES 모듈, 표준 라이브러리만 씁니다. 프롬프트는 `src/ui/`, 메시지는 `src/i18n/`을 거칩니다.
  주석은 무엇을 하는지가 아니라 왜 그런지를 적습니다.
- **스크립트와 스킬(Python)**: 표준 라이브러리를 먼저 씁니다. 스킬 CLI는 JSON을 출력하고, 입력은 인자나
  환경 변수로 받습니다. heredoc이나 임시 파일로 받지 않습니다.
- **워크플로우**: 이미 배포된 워크플로우의 이름을 바꾸거나 지울 때는 `src/core/migrations/registry.js`에 등록합니다.
  등록하지 않으면 기존 설치본에 옛 파일이 계속 남습니다.
- 이 저장소에서만 의미가 있는 파일은 `src/core/exclusions.js`와 `.github/scripts/template_initializer.py` 두 곳 모두에서
  사용자 설치 대상에서 빼야 합니다.

## AI 도구를 쓴 기여

AI 도구를 환영합니다. 제출하는 내용의 책임은 제출자에게 있습니다. 모든 줄을 읽고 이해한 뒤 직접 테스트를 돌려 주세요.
에이전트가 변경의 상당 부분을 썼다면 PR 설명에 밝혀 주세요. 사전 이슈 없이 올라온 대규모 자동 생성 리팩터링은 닫힐 수 있습니다.
이슈를 `/assign`으로 맡지 않았거나, 이슈가 요구하지 않은 파일을 고쳤거나, 하지 않은 검증을 했다고 적은 자동 생성 PR은 리뷰 없이 닫습니다. 이것은 메인테이너의 규칙이고, 봇은 담당 없는 PR에 라벨만 붙이며 그 이유로 닫지 않습니다.

## 설치기 문제 신고

`full`과 `workflows` 실행은 매번 `.github/.projectops/logs/`에 로그를 남깁니다(git이 추적하지 않음).
개인 정보를 지운 뒤 `.log` 파일을 이슈에 첨부해 주세요.

## 보안, 라이선스

취약점은 공개 이슈로 올리지 마세요. [SECURITY.md](../../SECURITY.md)를 보세요.
기여한 내용은 [MIT 라이선스](../../LICENSE)로 배포되는 데 동의한 것으로 봅니다.
