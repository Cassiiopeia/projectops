# projectops 번역하기

projectops는 **여러분의** 저장소에 몇 가지 문구를 씁니다. 이슈와 PR 템플릿, 봇 댓글,
릴리스 노트 안내, `CHANGELOG.md` 머리말, 워크플로우 커밋 메시지입니다. 원본 언어는 영어입니다.
다른 언어는 파일을 추가하고 목록에 한 줄을 더하면(아래 3단계) 추가됩니다.

저장소의 언어는 `version.yml`의 `options.language`입니다.

```yaml
metadata:
  template:
    options:
      language: en   # en | ko | ...
```

- 새로 설치하면 `en`이 됩니다. 이 키가 없는 기존 설치본은 `ko`를 유지하므로, 이미 쓰고 있는 저장소의 문구는
  업데이트해도 바뀌지 않습니다.
- `npx projectops --language <code>`로 바꿉니다.
- 어떤 언어에 없는 문구는 **영어로 대체됩니다**. 번역이 일부만 있어도 워크플로우가 깨지지 않으므로,
  문구를 몇 개씩 나눠 기여해도 됩니다.

## 언어 추가하기

언어 코드(`ja`, `zh-CN`, `de`, ...)를 정합니다. 할 일은 세 가지입니다.

1. **메시지 카탈로그.** `.github/scripts/i18n/en.json`을 `.github/scripts/i18n/<code>.json`으로 복사하고
   값을 번역합니다. 아직 번역하지 않은 키는 지워도 됩니다.
2. **템플릿 오버레이.** 한국어 오버레이 폴더 `.github/i18n/ko/`를 `.github/i18n/<code>/`로 복사하고
   이슈와 PR 템플릿을 번역합니다. 구조(섹션, `labels`, `assignees`, 제목 예시의 `[Tag]`)는 똑같이 유지합니다.
   테스트가 영어 템플릿과 구조를 비교합니다.
3. **언어 목록에 한 줄.** `src/core/repo-language.js`의 `REPO_LANGUAGES`에 코드를 추가합니다.
   목록은 파일과 일치해야 하며, 다르면 테스트가 실패합니다. `version.yml` 파서, `--language` 검증,
   `npx projectops --mode options`가 모두 이 목록을 읽으므로 그 밖에는 코드를 넣을 곳이 없습니다.
   `version.yml`에 쓰는 주석은 `src/core/version-yml.js`의 `COMMENTS`에 해당 언어 블록(과 머리말)을
   추가하기 전까지 영어로 대체됩니다. 선택 사항이며, 없어도 아무것도 깨지지 않습니다.

검사를 실행합니다.

```bash
npm test
```

## 메시지 규칙

- 키는 `area.event.part` 모양입니다(예: `qa_bot.comment.created`). 키는 모든 언어에서 똑같이 둡니다.
- 자리표시자는 `{name}` 형식만 씁니다. 영어 문구의 자리표시자는 번역문에 모두 있어야 하고, 새로 추가하면
  안 됩니다. 자리표시자 이름은 번역하지 않습니다.
- 다음 문자열은 카탈로그에 넣지 않습니다. 다른 저장소에 이미 설치된 구버전 워크플로우가 정규식으로 읽기
  때문에 번역하지 않습니다. 원본은 `.github/scripts/i18n/contracts.py`에 있습니다:
  `### 브랜치`, `Guide by ProjectOps`, `Guide by SUH-LAB`, `Summary by CodeRabbit`.
- 메시지에 `[skip ci]`를 쓰지 않습니다. 워크플로우가 덧붙입니다.
- 마크다운 구조(제목, 표, 코드 블록)는 영어와 똑같이 유지합니다.

## 아직 번역되지 않은 것

Actions 탭의 로그 줄, util 마법사(HTML), 스킬은 아직 한국어 또는 영어로만 되어 있습니다.
이슈 #769에서 관리합니다.

문서 사이트에는 모든 가이드가 영어(`docs/en/`, 사이트 루트에서 제공)와 한국어(`docs/*.md`, `/ko/` 아래에서
제공)로 있습니다. 새 가이드는 같은 slug로 두 파일이 모두 있어야 언어 전환이 같은 페이지로 이동합니다.
데모 GIF도 같은 규칙(`name.gif`는 영어, `name.ko.gif`는 한국어)을 따르며 `docs/recording/`의 스크립트로
녹화합니다.

## README 번역

`docs/i18n/README.{ko,ja,zh-CN}.md`는 `README.md`를 손으로 따라갑니다. 각 파일의 첫 줄에는 맞춰 둔
`README.md` 커밋을 적습니다: `<!-- translated-from: README.md@<commit> -->`. `README.md`를 고친 뒤에는
`python3 scripts/check_readme_translations.py`를 실행합니다. 번역이 아직 따라가지 못한 `README.md` 커밋을
보여 줍니다(버전 줄만 바꾸는 릴리스 봇 커밋은 무시합니다. `--strict`는 뒤처진 번역이 있으면 1로 종료합니다).
CI에서는 실행하지 않습니다. 변경을 번역에 반영한 뒤에는 표식을 가장 최신 `README.md` 커밋으로 바꿉니다
(`git log -1 --format=%h -- README.md`).
