# 홈 폴더 구조

projectops 스킬은 레포 바깥, 홈의 한 폴더(`~/.projectops`, 또는 `PROJECTOPS_HOME`을 정했다면 그 경로)에 파일을 둡니다.
이 폴더는 네 부분과 맨 위의 `secrets/`로 나뉩니다. 잃어도 되는 파일은 OS 임시 폴더에 둡니다.

```text
~/.projectops/
  config/          사용자 설정: config.json, 그 백업
  secrets/         비밀 파일 (폴더 0700, 파일 0600)
  work/<skill>/    기능이 계속 동작하는 데 필요한 파일
  log/<skill>/     실행 기록. 스킬마다 30일, 최대 200MB까지 보관
  bin/             고정 진입점 (projectops_cli.py, launch_cli.py)

<OS 임시>/projectops-<uid>/<skill>/   임시 파일 (Windows: %TEMP%\projectops\<skill>\)
```

## 파일은 어디에 두나요?

파일마다 한 가지만 묻습니다. **이 파일이 없어지면 기능이 깨지거나 사용자 데이터를 잃는가?**

| 답 | 위치 | 예 |
|---|---|---|
| 사용자가 쓰거나 고른 것 (설정) | `config/` | `config.json` |
| 비밀 값 | `secrets/` | 서명 키, 토큰 파일 |
| 그렇다. 기능이 깨지거나 데이터를 잃는다 | `work/<skill>/` | 기기 장부, 브라우저 로그인, 하네스 폴더, 채택한 이미지, worktree 복사 기억, 백업, 가상환경 |
| 아니다. 무엇이 있었는지의 기록이다 | `log/<skill>/` | 마지막 진단, 실행 이력 |
| 아니다. 아무것도 깨지지 않는다 | OS 임시 | 이슈 본문 초안, 릴리스 노트 초안, 프롬프트 파일, 일회성 캡처, 이미지 후보 |

OS는 임시 폴더를 자기 주기로 지웁니다. 다음 실행이 다시 읽어야 하는 파일은 두지 마세요.

## 경로는 경로 모듈로만 만듭니다

스크립트에 `~/.projectops/...`나 `Path.home() / ".projectops"`를 직접 쓰지 않습니다. 런타임별 모듈을 씁니다.

| 런타임 | 모듈 | 함수 |
|---|---|---|
| Python | `scripts/common/projectops_paths.py` | `config_dir()`, `config_file()`, `secrets_dir()`, `work_dir(skill)`, `log_dir(skill)`, `prepare_log_dir(skill)`, `temp_dir(skill)`, `bin_dir()` |
| JavaScript | `src/core/projectops-paths.js` | `configDir()`, `configFile()`, `workDir(skill)`, `logDir(skill)`, `tempDir(skill)`, `binDir()` |

- `skill`은 `pro-`를 뺀 스킬 폴더 이름입니다(`launch`, `image`, `usage-guard`). 소문자·숫자·대시만 씁니다.
- 함수는 폴더를 만들지 않습니다. 쓰기 직전에 만듭니다.
- `scripts/common`을 import할 수 없는 스킬 CLI(extras 플러그인, `pro-image`)는 Python 모듈의 생성 사본을 씁니다.
  `scripts/sync_extras.py`에 사본을 등록하고 `python3 scripts/sync_extras.py`를 실행합니다. 사본은 직접 고치지 않습니다.
- 모듈 밖에서 경로를 만들면 아키텍처 규칙 `no-hand-built-projectops-home`이 CI에서 실패합니다.

## 로그 보관 기간

로그는 `prepare_log_dir(skill)`이 돌려준 폴더에만 씁니다. 이 함수는 `log/<skill>/`을 만들고, 30일이 지난 파일을 지운 뒤,
폴더가 200MB 이하가 될 때까지 오래된 파일부터 지웁니다(`LOG_KEEP_DAYS`, `LOG_MAX_BYTES_PER_SKILL`). 쓸 때마다 돌기 때문에
`pro-disk-cleanup` 없이도 `log/`가 커지지 않습니다. 지울 수 없는 파일은 남고, 정리가 실패해도 쓰기는 멈추지 않습니다.
지금 `log/`에 쓰는 스킬은 `pro-brain`(`doctor` 마지막 실행 기록)뿐이며, 새로 로그를 쓰는 스킬도 같은 함수를 부릅니다.

## 제자리에 두는 폴더

| 폴더 | 결정 |
|---|---|
| `secrets/` | 맨 위에 두고 `config/`로 옮기지 않습니다. 권한이 중요하고, 다른 레포와 개인 스크립트가 이 경로를 가리킵니다. `secrets_dir()`이 이 경로를 돌려줍니다 |
| `tools/` | 임시 폴더입니다. 손으로 설치한 스킬의 로컬 사본(지금은 `tools/pro-usage-guard/`)이 있으며, 그 스킬이 들어간 extras 플러그인 릴리스를 설치하면 사본을 지웁니다. 스킬은 여기에 쓰지 않습니다 |
| `venv-whisper/`와 기존 가상환경 | 옮기면 안의 스크립트가 깨지므로 그대로 둡니다. 새 가상환경은 `work/<skill>/`에 만듭니다 |

## 예전 폴더가 옮겨 간 곳

업데이트 후 첫 스킬 실행이 예전 폴더를 옮깁니다. 같은 디스크면 이름만 바꾸고(즉시, 권한 유지), 디스크가 다르면
복사 > 파일 수·크기 확인 > 원본 삭제 순서입니다. `config.json`은 열지 않고 `secrets/`의 권한도 바꾸지 않습니다.
pro-launch 브라우저가 실행 중인 폴더는 다음 실행으로 미룹니다. 꺼진 브라우저가 남긴 잠금은 세지 않습니다. 이 컴퓨터에서 이동을 멈추려면 projectops 홈에 `.layout-migration.hold` 파일을 만들고, 지우면 다시 옮깁니다. 옮기기 전까지 스킬은 예전 위치를 계속 읽습니다.

새 구조는 4.128.0에 들어갑니다. **예전 위치 읽기는 한 마이너 버전 뒤인 4.129.0에서 없앱니다**: `work_dir` / `log_dir`의
예전 폴더 대체 읽기와 `pro-changelog-deploy`의 릴리스 노트 예전 `tmp/` 찾기입니다. 옮기는 동작은 남기므로 4.128.0을 건너뛴
컴퓨터도 첫 실행에서 폴더가 옮겨집니다.

| 예전 | 새 위치 |
|---|---|
| `launch/` | `work/launch/` |
| `agent-test/` | `work/agent-test/` |
| `image/` | `work/image/` (새 후보는 OS 임시) |
| `presentation/` | `work/presentation/` |
| `ui-design/` | `work/ui-design/` |
| `remote-link/` | `work/remote-link/` |
| `gbrain/` | `work/gbrain/` |
| `worktree/` | `work/worktree/` |
| `backups/`, `backup/`, `worktree-backups/` | `work/backups/`, `work/backups/backup/`, `work/backups/worktree-backups/` |
| `pro-brain/doctor/` | `log/pro-brain/doctor/` |
| `pro-brain/` (쓰기 기록) | `work/pro-brain/` |
| `tmp/`, `cache/` | OS 임시 (`legacy-tmp/`, `legacy-cache/`) |
| `config/`, `bin/` | 그대로 |
| `secrets/`, `tools/`, `venv-whisper/` | 그대로 ("제자리에 두는 폴더" 참고) |

무언가를 옮긴 실행마다 `~/.projectops/MIGRATED.md`에 표를 덧붙입니다. 새 위치에 같은 파일이 이미 있으면 예전 파일은
제자리에 남고 그 파일에 적힙니다.

## 정리

`pro-disk-cleanup`도 같은 구역을 봅니다. `log/`와 OS 임시 폴더는 지워도 되는 단계, `work/`는 스킬 폴더별로 판단하는 단계,
`config/`는 지우지 않는 단계입니다.
