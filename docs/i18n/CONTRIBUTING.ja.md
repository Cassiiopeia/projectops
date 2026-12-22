# projectops への貢献

ご協力ありがとうございます。このガイドは意図的に短くしてあります。アイデアからマージされる PR まで、変更を進めるのに必要なことだけをまとめています。
英語の原文は [CONTRIBUTING.md](../../CONTRIBUTING.md) です。2 つの文書に違いがある場合は英語版が基準です。

このプロジェクトは[行動規範](../../CODE_OF_CONDUCT.md)に従います。参加することで、行動規範に同意したものとみなします。

## このプロジェクトについて

projectops は、GitHub Actions のワークフロー、バージョン管理、Issue/PR テンプレート、エージェントスキルをリポジトリに追加する
テンプレート兼インストーラー（`npx projectops`）です。全体の仕組みを知りたい場合は、
[docs/en/npx-wizard.md](../en/npx-wizard.md) と [docs/en/skills.md](../en/skills.md) から読み始めてください。
コードの構成と手順ガイド（プロジェクトタイプ、CLI フラグ、`version.yml` のオプション、ワークフロー、
リリースノートプロバイダー、言語、スキルの追加）は [ARCHITECTURE.md](../../ARCHITECTURE.md) を参照してください。

## 貢献の方法

- **バグ報告や機能要望**: Issue を作成してください。Issue フォームを使い、インストーラーの問題の場合は projectops のバージョン、
  OS、実行ログ（下記参照）を含めてください。
- **質問**: Issue ではなく [Discussions](https://github.com/Cassiiopeia/projectops/discussions) を利用してください。
- **小さな修正**: `good first issue` または `help wanted` ラベルの付いた Issue を探してください。
- **今後の予定**: [ROADMAP.md](../../ROADMAP.md)。
- **作業を始める前に Issue を引き受ける**: `good first issue` または `help wanted` の Issue に `/assign` だけを 1 行でコメントすると、
  ボットがあなたを担当者にします（`/unassign` で返却できます）。これにより 2 人が同じものを直すことを防ぎます。ボットの返信には
  解除時刻（UTC）が書かれます。それまでに Pull Request がリンクされていなければ（7 日間。draft の Pull Request も数えます）、
  担当は解除され、Issue は再び空きになります。5 日目にリマインダーが 1 回届き、その後 2 日以内に担当が解除されることはありません。
  Pull Request は `develop` に向けて作成し、説明に `Fixes #<number>` と書いてください。
  - リンクされた Pull Request がない担当は、このリポジトリで最初の Pull Request がマージされるまでは **1** 件、その後は **2** 件まで持てます。
    上限を超えると、ボットがあなたの担当一覧を表示します。どれかの Pull Request を作成するか、先に `/unassign` してください。
  - `needs triage`、`status: on hold`、`status: feedback` ラベルの Issue はまだ準備ができていないため、引き受けられません。
  - 同じ Issue の担当をボットが 2 回解除した後は、ボットはその Issue をあなたに割り当てなくなります。メンテナーに依頼してください。
  - Pull Request を作成した後、レビュー待ちの間は担当が維持されます。あなたの対応待ち（draft、その後プッシュもコメントもしていない変更要求、
    チェック失敗）の状態で、14 日間コミットもコメントもないと、ボットが `stale` ラベルを付けます。
    その通知から 7 日間動きがなければ、Pull Request を閉じて Issue を解放します。コメントするとラベルはすぐに外れ、
    プッシュした場合は次の日次チェックで外れます。マージされずに閉じられた Pull Request は、次の日次チェックで Issue を解放します。
  - 担当を引き受けずに Pull Request を作成した場合: 空いている `good first issue` または
    `help wanted` の Issue に対して `Fixes #<number>` と書かれていて、上限内であれば、ボットが次の日次チェックでその Issue を割り当てます。
    Issue がすでに引き受けられている、上限を超えている、または以前にその Issue の担当を外されている場合は、Pull Request に `needs issue assignment` ラベルが付き、開いたままになります。
    もう一方の担当が解除されると Issue が割り当てられます。担当がないという理由でボットが Pull Request を閉じることはありません。
- **それより大きな変更**（新しいプロジェクトタイプ、新しいワークフロー、動作の変更）: まず Issue を作成し、コードを書く前に
  メンテナーが方向性を確認するのを待ってください。

## セットアップ

Node.js 20.12 以降、Python 3.12（スクリプトとスキルのテスト用）、Git が必要です。

```bash
git clone https://github.com/<you>/projectops.git
cd projectops
git remote add upstream https://github.com/Cassiiopeia/projectops.git
python3 -m venv .venv
. .venv/bin/activate
python -m pip install pytest pyyaml
```

Homebrew の Python を使う macOS と最近の Linux ディストリビューションでは仮想環境が必要です。そのままの `pip install` は "externally-managed-environment" で止まります（PEP 668）。
Windows では `python3` の代わりに `python` を使い（`python3` は Microsoft Store のスタブである場合があります）、`.venv\Scripts\activate` で有効化してください。
後で新しいターミナルを開いた場合は、チェックの前にもう一度 `activate` の行を実行してください。

このプロジェクトには実行時の npm 依存関係がないため、ほかにインストールするものはありません。

## チェックの実行

```bash
npm test                                                  # guard checks (skill list, options schema)
python3 -m pytest scripts/tests/ .github/scripts/test/ -q # guard checks (skill docs, Korean line budget, workflow permissions)
python3 .github/util/flutter/_shared/check-consistency.py   # only if you touched a Flutter wizard
```

新しいテストはコミットしないでください。このリポジトリは 5 つのガードテストだけを維持しています（`CLAUDE.md` を参照）。変更は実際に実行するか、後で削除する使い捨てのテストで確認してください。

CI は `develop` へのプッシュと PR に対して、これらを Linux で実行します。`main` では、Linux、macOS、Windows で CLI のスモークテストも実行します。
インストーラーは macOS（bash 3.2、BSD ツール）と Windows でも動き続ける必要があるため、`.sh` ファイルで Linux 専用のシェル機能を使わないでください。

試用プロジェクトでインストーラーを試すには:

```bash
mkdir /tmp/try && cd /tmp/try && git init
node /path/to/projectops/src/bin/projectops.js --lang en
```

## 翻訳

新しい言語は、コードではなくファイルを追加することで増やします。[docs/en/translating.md](../en/translating.md) を参照してください。

## フォークから貢献する

次の節で説明するブランチ名とコミット形式は必要ありません。それらはメンテナーの自動化（Issue ヘルパー、バージョン更新）のためのもので、
あなたの Pull Request のためのものではありません。

- ブランチ名は自由です。
- コミットメッセージは [Conventional Commits](https://www.conventionalcommits.org/) の形式で書いてください（`fix: handle an empty version.yml`）。
- PR のタイトルも同じタイプで始めてください（`fix:`、`feat:`、`docs:`）。メンテナーはマージ時に PR を squash し、
  タイトルをプロジェクトの形式に書き換えます。このタイトルが次のバージョンを決めるため、`feat!:` は既存ユーザーの
  設定や CLI 引数が動かなくなる場合にのみ使ってください。

## ブランチとコミット（メンテナー向け）


- `YYYYMMDD_#<issue number>_<short title>` という名前のブランチで作業します（正確な名前は Issue ヘルパーボットが Issue に投稿します）。
- `develop` には完了した作業が集まります。`main` はリリースブランチで、リリース PR によってのみ更新されます。
- PR は `develop` に向けて作成してください。
- コミットメッセージの形式: `<issue title> : <type> : <what changed> <issue URL>`
  - `type` は `feat`、`fix`、`docs`、`chore`、`refactor`、`test` のいずれかです。
  - `feat` は次のリリースをマイナーバージョンに、`feat!` はメジャーバージョンに、それ以外はパッチになります。
    `!` は既存ユーザーの設定や CLI 引数が動かなくなる場合にのみ使ってください。
- `main` に向けて作成されたフォークの PR をマージする場合（メンテナー向け）: ベースを `develop` に変更し、squash マージの前に
  "Files changed" の一覧を確認してください。`main` から切ったブランチは、`main` にしかないリリースコミット（バージョン行、
  プラグインマニフェスト、`package.json`）を squash に持ち込みます。その変更以外のものが表示される場合は、
  貢献者に `develop` へのリベースを依頼してください。

## リリース

- npm の `latest` は `main` にある内容そのものです。`main` にプッシュすると、待機期間や昇格スケジュールなしに、すぐ `latest` として公開されます。`develop` は npm に公開されないため、`latest` にはメンテナーがリリースすると決めたバージョンだけが載ります。どれくらいの頻度でバージョンが出るかは、いつ `main` にプッシュするかというメンテナーの判断によります。
- リリース PR のタイトルは `🚀 Deploy <date>-v<version>` です。PR 一覧で非表示にするには `is:pr -head:develop` で絞り込んでください。
- このプロジェクトは積極的にメンテナンスされています。Pull Request は `.github/CODEOWNERS` に記載されたコードオーナーがレビューします。

## Pull Request

PR を作成する前に:

- [ ] 変更を説明する Issue があり、PR がそれにリンクしている。
- [ ] ローカルでチェックが通り、変更そのものを実行した。新しいテストはコミットしない。
- [ ] ユーザーに表示される文言は英語で、`src/i18n/`（CLI）または英語を優先するドキュメントを経由している。韓国語は `ko` カタログに置く。ワークフローやスクリプトがユーザーのリポジトリに投稿するメッセージは `.github/scripts/i18n/` を経由する（[docs/en/translating.md](../en/translating.md) を参照）。
- [ ] 共有ワークフローを変更した場合は、`.github/workflows/` と `.github/workflows/project-types/common/` の両方のコピーを変更した。
- [ ] ワークフローは `permissions:` を宣言し、新しいワークフローには `workflow_dispatch` と `concurrency` がある。

## コード規約

- **インストーラー（`src/`）**: ES モジュール、標準ライブラリのみ。プロンプトは `src/ui/`、メッセージは `src/i18n/` を経由します。
- **コメント**（すべてのコード）: 周囲のファイルのスタイルに合わせて、コードが今何をするか、またはその理由を書きます。Issue や PR の
  番号、コードの変更履歴、AI ツールとのチャットのメモは書きません。それらはコミットメッセージか
  PR に書いてください。CI はコメント内の新しい Issue 番号を拒否します（`docs/architecture/rules/no-issue-ref-comment.rule`）。
- **スクリプトとスキル（Python）**: まず標準ライブラリを使います。スキルの CLI は JSON を出力し、入力は引数か
  環境変数から受け取ります。heredoc や一時ファイルからは受け取りません。
- **新規または名前を変更したスキル**: `scripts/skill-catalog.json` のエントリを 1 つ追加または変更し、
  `node scripts/build_skill_catalog.mjs` を実行します。ルーティング表とすべてのスキル数が書き換えられます。残りの
  チェックリストは `ARCHITECTURE.md`（"How to add a skill"）にあります。
- **ワークフロー**: 出荷済みのワークフローは、`src/core/migrations/registry.js` に登録せずに名前を変更したり削除したりしないでください。
  登録しないと、既存のインストールに古いファイルが残ります。
- このリポジトリ内でのみ意味を持つファイルは、`src/core/exclusions.js` と `.github/scripts/template_initializer.py` の
  両方でユーザーのインストール対象から除外する必要があります。

## AI を利用した貢献

AI ツールの利用は歓迎します。ただし、提出する内容の責任はあなたにあります。

- PR を作成する前にすべての行を読んで理解し、テストは自分で実行してください。
- 変更の大部分をエージェントが書いた場合は、PR の説明にそう書いてください。
- PR は焦点を絞ってください。事前の Issue がない大規模な自動生成リファクタリングは閉じられます。
- 次のような自動作成 PR はレビューなしで閉じられます: Issue が `/assign` で引き受けられていない、Issue が求めていない
  ファイルを変更している、説明に実行していないチェックを実行したと書いている。これはメンテナーのルールです。
  担当ボット自体は、担当のない Pull Request にラベルを付けるだけで、それを理由に閉じることはありません。

## インストーラーの問題の報告

`full` と `workflows` の実行は、毎回 `.github/.projectops/logs/` にログを書き込みます（git の追跡対象外）。
非公開にすべき情報を取り除いてから、`.log` ファイルを Issue に添付してください。

## セキュリティ

脆弱性については公開 Issue を作成しないでください。[SECURITY.md](../../SECURITY.md) を参照してください。

## ライセンス

貢献することで、あなたの貢献が [MIT License](../../LICENSE) の下でライセンスされることに同意したものとみなします。
