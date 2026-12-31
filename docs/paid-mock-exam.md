# 有料模試（note）導線 — 共通ルール

サイト内の無料演習とは別に、note で販売する有料予想模試へ誘導する UI の設置ルール。**正本はこのドキュメント**。

## いつ使うか

- note に有料 PDF 模試（予想模試）を用意したサイトだけ `site-config.json` に `paidMockExam` を追加する
- 未設定・`url` 空のサイトでは UI は一切出さない（テンプレート側はコード込み・表示オフ）

## 設置位置（固定）

| 場所 | 内容 |
|------|------|
| **問題を解く**（`quiz-start`） | モード一覧 **05番**。04=弱点集中の直後 |
| **結果画面**（`page-score`） | 正答率・今日の目標の**直下**（問題別結果・ボタン群より上）。スマホでも最初の画面に入る位置。CTA ストリップ |
| **一問一答の結果画面** | 同上（今日の目標の直下・ボタン群より上。`ichi-score-paid-mock-wrap`） |

FPマスターでは「問題を解く」の講座広告（`coursePromo`・オンスク.JP）を外し、05番の有料模試に一本化した（2026-12）。

### FPマスター固有：過去問の静的ページ

検索から来る人の多くは過去問の個別ページ・入口ページに着地し、アプリまで進まない。そこで FPマスターでは
`tools/fp_seo_enhance.py`（`add_paid_mock_promos`・テンプレ同期の対象外）が、同じ `paidMockExam` の設定で次のページにも案内を入れる。

| ページ | 位置 |
|--------|------|
| 過去問の個別ページ（`q/past/y*/q*/`・FP2級は `fp2/q/past/…`） | 解説の直後（「この問題に出てくる用語」「類似の問題」より前） |
| 年度別ページ（`q/past/y*/`） | 「この回を通しで解く」の直後 |
| 過去問一覧・学科／実技別・分野別 | 「年度・区分・分野から選ぶ」の直前 |
| 試験ガイドの個別記事（`articles/*/`・`fp2/articles/*/`） | 「よくある質問」の直前（本文を読み終えた位置）。合格後の進路を扱う `after-pass-*` には入れない（`add_paid_mock_article_promos`） |
| 用語ページ（`terms/g-*.html`・`fp2/terms/g-*.html`） | 「よくある質問」の直前。noindex の用語ページには入れない（同上） |

ページ種類別 CSS の未使用ルール削除に影響されないよう、見た目は style 属性で持たせている（色は `#c0392b`）。
`url` を空にしてビルドすると案内は消える。`fp_seo_enhance.py --check` が、設定ありで案内がない・設定なしで案内が残っている・リンクに `target`/`rel` がない場合にビルドを止める。

番号・レイアウト・CSS クラス名はサイト間で揃える。文言だけ `site-config.json` で差し替え。

## カラー（固定）

有料模試バナーは **サイトの `theme.accent` を使わない**。販売導線として全サイト共通の赤系トークンを使う。

```css
--paid-mock-accent: #c0392b;
--paid-mock-accent-text: #ffffff;
--paid-mock-accent-soft: color-mix(in srgb, #c0392b 11%, #ffffff);
--paid-mock-accent-border: color-mix(in srgb, #c0392b 26%, #ffffff);
--paid-mock-accent-shadow: color-mix(in srgb, #c0392b 12%, transparent);
```

タグ・CTA 枠・「詳細 ↗」は `--paid-mock-accent*` のみ。乙4（`theme.accent` が赤）でも同じ変数を使う。

### FPマスター固有：目立たせ方（2026-12）

無料モードと同じ白いカードで埋もれていたため、色は同じ赤のまま次のように強調している。

- 05番カード：薄い赤の地・番号「05」を赤・右端の矢印を赤い丸に（スマホでも「有料 ¥980」を1行に保つ）
- 結果画面の案内：「詳細 ↗」を赤地に白文字のボタンに
- 過去問・記事・用語ページの案内（`tools/fp_seo_enhance.py` の `paid_mock_html`）：「詳細 ↗」を赤地に白文字のボタンに
- カードの左端・上端の色の帯（縦線・横線）は使わない（`CLAUDE.md` の禁止事項）

FPマスターでは過去問・実践演習の結果画面から「お疲れさまでした」・励ましのコメント・今日の目標・バッジ獲得の表示を外している（2026-12-31・運営者の指示）。結果画面の案内は正答率の直下に来る。

アプリ側の CSS の正本は `tools/fp_grade_theme.css` の「有料模試の案内を目立たせる」（`site-theme.css` の末尾へ追記される）。

## `site-config.json` スキーマ

```json
"paidMockExam": {
  "url": "https://note.com/shikaku_master/n/xxxxxxxxxxxx",
  "modeTitle": "予想模試（PDF・3回分）",
  "modePurpose": "本番形式で実力確認したい",
  "priceLabel": "¥590",
  "scoreMeta": "PDF・3回",
  "scoreLead": "本番形式の予想模試",
  "footnote": "（任意。未設定なら注記は出さない）"
}
```

| キー | 必須 | 用途 |
|------|------|------|
| `url` | ○ | note 記事 URL。空なら非表示 |
| `modeTitle` | ○ | 05番カード見出し・結果 CTA タイトル |
| `modePurpose` | ○ | 05番カードの一行説明（目的） |
| `priceLabel` | 推奨 | 例: `¥590`（タグ・メタに表示）。**空なら価格を表示しない**（推測の既定値は出さない） |
| `scoreMeta` | 推奨 | 結果 CTA のサブ行（例: `PDF・3回` / `35問×2`）。空なら表示しない |
| `scoreLead` | 推奨 | 結果 CTA リード文の `<strong>` 内（例: `本番同形式の35問`） |
| `footnote` | 任意 | 05番下・結果 CTA 下・過去問ページの案内の下の注記。未設定なら出さない（2026-12 に運営判断で削除。有料であることは「有料」の表示と価格で示す） |

`site-config.js` は `python3 tools/site_config.py`（または `build_all` 内）で JSON から再生成する。

## 実装の所在

| ファイル | 内容 |
|----------|------|
| `index.html`（テンプレ） | CSS（`--paid-mock-*`）、`#score-paid-mock-wrap`、`getPaidMockExamConfig` / `injectPaidMockExamCard` / `renderScorePaidMockPromo`、`gotoPage`・`showScore` フック |
| `site-config.json` | サイト別文言・URL・回数 |

テンプレ修正後は対象サイトへ `sync_from_template.py --target ~/Projects/<site>` → `paidMockExam` を追記 → デプロイ。

## 新規サイトへの追加手順

1. テンプレから `index.html` を同期（未同期サイトは乙4 / メンタルを参照してマージ可）
2. `site-config.json` に `paidMockExam` を追加（上記スキーマ）
3. `python3 tools/site_config.py` で `site-config.js` を更新
4. ローカルで「問題を解く」05番・結果画面 CTA を確認
5. 本番反映
   - **管業・乙4**: `bash tools/sync_gh_pages_branch.sh`（対象 repo 内）
   - **その他**: `main` push → GitHub Actions

note URL だけ差し替える場合（FPマスター：級ごとに指定。url の行だけ書き換える）:

```bash
python3 tools/set_paid_mock_exam_url.py fp3 'https://note.com/shikaku_master/n/xxxxxxxxxxxx'
python3 tools/set_paid_mock_exam_url.py fp2 'https://note.com/shikaku_master/n/yyyyyyyyyyyy'
python3 tools/fp_site_build.py
```

（`site-config.json`・`fp2/site-config.json` の `paidMockExam` ブロックが前提）

FPマスターでは `tools/site_config.py`（テンプレ共通）が `footnote` を `site-config.js` へ渡すよう修正しており、
`tools/fp_engine_patches/13-site_config.patch` で同期後も再適用される。

## 文言の例

| サイト | modeTitle | scoreMeta | scoreLead |
|--------|-----------|-----------|-----------|
| 宅建 | 予想模試（PDF・2回分） | `50問×2` | 本番同形式の50問 |
| 乙4 | 予想模試（PDF・2回分） | `35問×2` | 本番同形式の35問 |
| メンタル二種 | 予想模試（PDF・3回分） | `PDF・3回` | 本番形式の予想模試 |

回数・問題数は **note 商品の実態**に合わせる。価格変更時は `priceLabel`（`footnote` を設定している場合はそれも）を更新。

## やってはいけないこと

- サイト `--accent`（グレー/黒テーマ）を有料模試バナーに流用する
- 05番以外の位置に置く・無料モードと同じ見た目にする
- `target="_blank"` / `rel="noopener noreferrer"` を省略する
- 他サイトの `paidMockExam` をコピペしたまま URL だけ変える（回数・文言の確認を怠る）

## 参照実装

- 宅建: `~/Projects/takken-master`（`paidMockExam.url` 設定後に 05番・結果 CTA が表示）
- 乙4: `~/Projects/kikenbutsu-master`
- メンタル二種: `~/Projects/mentalhealth-master`
