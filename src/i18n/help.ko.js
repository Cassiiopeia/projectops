// --help 본문 (ko). 지원 타입 줄은 help.js 가 만들어 넘긴다
export default function koreanHelp(supportedTypeLines) {
  return `projectops — GitHub 자동화(버전 관리, 릴리스 노트, CI/CD, 이슈 템플릿, agent 스킬)를 설치·업데이트하는 CLI

사용법:
  npx projectops [옵션]

AI agent 나 CI 는 항상 이렇게 실행한다:      npx projectops --mode <모드> --force [플래그]
그리고 먼저 전체 옵션 표를 읽는다:           npx projectops --mode options --json

어떻게 정해지는가 (스크립트를 짜기 전에 읽는다)
  - --mode 가 없거나 --mode interactive: 터미널에서 질문한다. TTY 가 필요하고 없으면 실패한다.
  - 그 밖의 --mode: **아무것도 묻지 않는다.** 모든 값은 넘긴 플래그 → version.yml 에 저장된 값 → 기본값 순으로 정해진다.
    TTY 가 없으면 --force 도 필요하다.
  - --force: 모든 확인(호환성 변경 경고 포함)을 건너뛴다. 직접 고친 파일은 **덮어쓰지 않는다** —
    그 파일은 그대로 두고 새 템플릿 사본을 .github/.projectops/incoming/ 에 남긴다.
  - 같은 명령을 두 번 돌려도 이미 최신인 것은 바꾸지 않는다.

모드  (-m, --mode MODE)
  full        전부: version.yml, 워크플로우, 스크립트, 이슈/PR 템플릿, 설정 안내서 (.coderabbit.yaml 은 --coderabbit 일 때만)
  workflows   .github/workflows 와 그것이 쓰는 스크립트·config·util 만. version.yml 은 deploy 블록·브랜치 키만 갱신한다
  version     version.yml, README 버전 섹션, 버전 스크립트만
  issues      이슈·디스커션 템플릿만
  skills      지원 IDE 의 agent 스킬 설치·갱신
  doctor      통합 상태와 저장소 설정을 읽기 전용으로 진단. 아무것도 쓰지 않는다. 문제를 찾아도 종료 코드는 0
  options     모든 플래그와 version.yml 키를 언제 쓰는지·효과·기본값과 함께 출력 (--json 추가). 아무것도 쓰지 않는다
  interactive 질문하며 진행 (--mode 를 안 주면 기본)

옵션
  -t, --type CSV           프로젝트 타입 csv, 첫 항목이 primary (예: spring,react,python)
${supportedTypeLines}
                           생략: 레포 루트의 파일로 자동 감지 (못 찾으면 basic)
                           (next는 react로 흡수됨 — Next.js 프로젝트는 react 사용)
      --project-version V  초기 버전. version.yml 이 아직 없을 때만 쓰인다 (기존 값은 항상 유지)
      --paths "t=p,..."    타입별 프로젝트 폴더(모노레포). 예: flutter=app,react=client. 폴더는 레포 안에 있어야 한다
      --intent KIND        app | library | both | none | manual. 배포·publish 질문을 어떻게 할지 정한다.
                           생략: --deploy/--publish 에서 추정
      --release-branch NAME
                           배포되는 브랜치. 다른 브랜치면 작업은 기본 브랜치에 올리고 기본 > NAME PR 로 릴리스하며
                           develop 은 없다. 기본 브랜치 이름이면 develop 흐름(develop > 기본 PR).
                           생략: 새 설치는 deploy, 기존 설치는 저장된 구성 유지
      --label-style STYLE  en = 'status: todo' 라벨, ko = 기존 한글 이름. 신규 en, 기존 설치는 ko 유지
      --language LANG      en | ko. 레포에 쓰이는 이슈/PR 템플릿·봇 댓글·version.yml 주석의 언어
                           (CLI 화면 언어는 --lang 이다). 신규 en, 기존 설치는 저장값 유지
      --issue-comment-language LANG  repo | auto | en | ko. 이슈 도우미 댓글 언어 (auto = 이슈에 쓴 언어, 기본 repo)
      --deploy TARGET      앱을 어디에 배포하나, 택1: docker-ssh(SSH + Docker 서버 워크플로우) | vercel | none
                           생략: 서버 스택은 docker-ssh, 모바일 타입은 무시
      --deploy-style STYLE 서버 배포가 컨테이너를 바꾸는 방식: simple(단일 컨테이너) | nginx | traefik(무중단)
                           생략: 새 설치는 simple, 기존 설치는 워크플로우를 그대로 둠
      --template latest    설치기 버전 대신 main 의 템플릿을 받음
      --allow-downgrade    더 높은 판이 깔린 저장소에도 설치
      --publish CSV        게시 대상: nexus,npm,github-packages,crates,github-release. 생략: 없음
      --development-branch NAME   개발 브랜치. 기본 브랜치가 배포될 때만 쓴다. 기본 develop
      --create-development-branch   개발 브랜치가 없으면 기본 브랜치에서 만들고 origin 에 push 한다. 이미 있으면
                           아무것도 하지 않는다. push 가 실패해도 실행은 실패하지 않고 직접 실행할 명령을 요약에 남긴다.
                           이번 실행에서 구성을 고르면 켜짐, 아니면 꺼짐
      --no-create-branch   배포 브랜치나 개발 브랜치를 만들거나 push 하지 않는다 (요약에 명령을 남긴다)
      --deploy-trigger-branch / --deploy-branch   --release-branch / --development-branch 의 옛 이름 (deprecated)
      --secret-backup / --no-secret-backup   GitHub Secret 을 SSH 로 서버에 올린다 (SERVER_* secret 필요). 생략: 제외
      --ai-summary / --no-ai-summary         작업 PR 에 AI 변경 요약 댓글. 추가 설정 없이 동작. 생략: 포함
      --coderabbit / --no-coderabbit         .coderabbit.yaml 설치 (--mode full 에서만). CodeRabbit GitHub 앱이 필요하다.
                                             이미 있으면 덮어쓰고 .bak 으로 백업. 생략: 꺼짐 (version.yml 에 켜짐이 저장돼 있으면 유지).
                                             PR 코드 리뷰 전용이며 릴리스 노트와 무관하다
      --projects-sync / --no-projects-sync   GitHub Projects 보드의 Status 를 이슈 라벨과 맞춘다. secret _GITHUB_PAT_TOKEN 과
                                             변수 PROJECT_URL 이 필요. 생략: 신규는 제외, 이미 설치돼 있으면 유지
      --issue-assignment / --no-issue-assignment   기여자가 'good first issue' / 'help wanted' 이슈에 /assign 으로
                                             담당을 맡는다. 7일간 PR 이 없으면 풀린다. 생략: 신규는 제외, 이미 설치돼 있으면 유지
      --ci-minutes-saver / --no-ci-minutes-saver   비공개 레포: PR 에서만 CI 실행, 문서 전용 변경은 건너뛰기,
                                             iOS CI 빌드와 시크릿 백업은 수동 실행만 허용. 생략: 끔
      --remove-legacy      은퇴한 구세대 워크플로우를 .bak 으로 바꿔 신형과 함께 돌지 않게 한다.
                           생략: 그대로 두고 목록만 안내한다 (옛 배포 워크플로우가 유일한 현역 배포일 수 있다)
      --nexus / --no-nexus, --npm-publish / --no-npm-publish  (deprecated — --publish nexus / --publish npm 사용)
      --force, -y, --yes   모든 확인을 건너뛰고 주지 않은 값은 기본값 사용
      --json               --mode options 와 함께: JSON 출력
      --lang en|ko         CLI 화면 언어 (기본: 시스템 언어, CI/--force 는 en)
  -v, --version            projectops 버전 출력
  -h, --help               도움말

결과는 어디에 남나
  stderr          완료 요약: 유지한 파일, 아직 설치된 은퇴 워크플로우, 설치하지 않은 워크플로우와 이유,
                  채워야 할 자리표시자(__NAME__), 등록할 secret, 다음 할 일
  .github/.projectops/logs/        각 결정의 이유 (.log 사람용, .jsonl 프로그램용)
  .github/.projectops/incoming/    유지했거나 설치하지 않은 파일의 새 템플릿 사본
  종료 코드       0 = 완료, 1 = 잘못된 인자 또는 실패한 실행 (메시지가 어느 쪽인지 알려 준다)

예시
  npx projectops --mode options --json                         # 모든 옵션·값·기본값·효과 (읽기 전용)
  npx projectops --mode doctor                                 # 이 설치를 진단 (읽기 전용)
  npx projectops --mode full --force                           # 전부 설치·업데이트, 스택 자동 감지
  npx projectops --mode full --force --type spring,react       # 스택을 명시
  npx projectops --mode workflows --force                      # 워크플로우·스크립트·config 만 갱신
  npx projectops --mode workflows --force --remove-legacy      # 구세대 워크플로우도 정리
  npx projectops --mode full --force --coderabbit              # CodeRabbit 리뷰 설정도 설치
  npx projectops --mode workflows --type flutter --paths "flutter=app" --force
  GITHUB_TOKEN=ghp_... npx projectops --mode doctor            # 저장소 설정까지 진단
`;
}
