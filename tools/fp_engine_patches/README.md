# FP固有の修正パッチ（テンプレ同期で消えないようにするため）

テンプレ（exam-site-shell）の同期は、テンプレ側の `tools/template_sync_manifest.txt` に載っている
共通ファイルをテンプレ版で上書きします。FPマスターで共通ファイルに加えた修正は、そのままだと
次の同期で消えます（2026-06 の 8d6b2006 で、過去問の資料表示がこれで消えていました）。

そこで、共通ファイルへの修正をこのフォルダにパッチとして保存し、本番ビルド
`python3 tools/fp_site_build.py`（GitHub Actions もこれを実行）が毎回自動で再適用します。

| パッチ | 対象ファイル | 内容 |
|---|---|---|
| 01-build_past_question_pages.patch | tools/build_past_question_pages.py | 過去問ページに資料（表・図）を表示、検証済み解説をそのまま表示、FP2級実技の記述・○×問題の公式の正解を表示、「アプリで演習する」をその問題を直接開くリンク（#past-play-ID）に。問題番号を本番どおりの「学科 問31」表記にし、一覧・前後リンクを本番の順番に並べる。過去問一覧に年度別・学科／実技別・分野別の入口ページへの案内を置く（入口ページ本体は FP 専用の `tools/past_question_seo.py`） |
| 02-build_practice_ichimon_pages.patch | tools/build_practice_ichimon_pages.py | 一問一答・実践演習の検証済み解説をそのまま表示、実践演習の noindex 方針、「アプリで演習する」をその問題を直接開くリンクに |
| 03-q_explanation.patch | tools/q_explanation.py | 検証済み解説の描画処理（記述・○×問題は「ほかの選択肢」なし） |
| 04-csv_to_exam_site_past_js.patch | tools/csv_to_exam_site_past_js.py | アプリ用データに資料（materialsHtml）を出力、記述・○×問題（FP2級実技）の入力式解答データ（input・textAfter）を出力。学科／実技の区別（subject）を出力（従来は問題番号31以上を実技と判定しており、FP2級学科の問31〜60やFP3級の正誤式を誤分類していた）。本番どおりの問題番号（label）を出力し、年度ごとに本番の順番で並べる |
| 05-validate_public_content.patch | tools/validate_public_content.py | 公表問題の伏せ字（×××・△△△）を問題ページで許容 |
| 06-prepare_public_site.patch | tools/prepare_public_site.sh | q-materials.css と FP2級実技の資料画像（assets/q-diagrams/fp2-*.png）を公開フォルダへ配置 |
| 07-validate_csv.patch | tools/validate_csv.py | 記述・○×問題（FP2級実技）の正解を文字列で許容 |
| 08-seo_utils.patch | tools/seo_utils.py | `data/noindex_terms.txt` の用語ページに noindex を付けてサイトマップから外す |
| 09-q_page_seo.patch | tools/q_page_seo.py | 問題ページの title・H1・説明文の先頭を「FP3級 過去問 2025年5月公表 学科 問31（分野）…」にする（試験の正式名で検索結果の表示幅が埋まり、年度・問題番号・分野が切れていたため）。問題番号は `site-config.json` の `pastQuestionNumbering` で内部番号から本番の番号へ変換 |
| 10-q_similar_questions.patch | tools/q_similar_questions.py | 類題カードの問題番号を「学科 問31」表記に。問題文が同じもの（過去問の正誤式と同じ内容の一問一答）は類題に出さない |
| 11-glossary_past_questions.patch | tools/glossary_past_questions.py | 用語ページの「この用語が出た過去問」の問題番号を「学科 問31」表記に |
| 12-site-pages.patch | site-pages.css | スマホで過去問の入口ページの見出し・リード文を表示、過去問一覧の表で分野名・問題番号が隣の列に重なる不具合を修正、年度ページの「この回を通しで解く」ボタン・分野別の問題数の表の見た目 |
| 13-site_config.patch | tools/site_config.py | 有料模試（note）の注記 `paidMockExam.footnote` を `site-config.js` へ渡す（アプリの 05番・結果画面に「有料・別商品」の注記を出すため。docs/paid-mock-exam.md） |
| 14-site_config_grade_theme.patch | tools/site_config.py | 級ごとの色分け。`site-theme.css` の末尾に `tools/fp_grade_theme.css`（FP固有・同期対象外）を追記し、ロゴ・ヘッダー上端の帯・主要ボタン・進捗バー・表の見出しを各級の `theme.accent`（3級: 深緑 #0d5c4a / 2級: 紺 #1a4a7a）で塗る |

## テンプレ同期のあとにやること

```bash
python3 tools/fp_site_build.py
```

- 修正が消えていれば自動で再適用し、ビルドと検査（`tools/check_fp_site_customizations.py`）まで行います。
- `python3 tools/build_all.py` だけを実行すると再適用されません。必ず上のコマンドを使ってください。
- 再適用だけ行う場合は `python3 tools/fp_site_build.py --patch-only`。

## 再適用に失敗したとき

テンプレ側で同じ箇所が書き換わると、パッチが当たらずビルドが止まります（壊れた状態で公開しないため）。

1. 失敗したパッチを開き、`+` の行の内容を対象ファイルへ手で反映します。
2. `python3 tools/check_fp_site_customizations.py` が通ることを確認します（先に `python3 tools/build_all.py`）。
3. パッチを作り直します。テンプレ版の内容を一時ファイルに取り出し、差分を取ります。

```bash
# 例: q_explanation.py のパッチを作り直す（<同期直後のコミット> はテンプレ版が入ったコミット）
git show <同期直後のコミット>:tools/q_explanation.py > /tmp/q_explanation.template.py
diff -u --label a/tools/q_explanation.py --label b/tools/q_explanation.py \
  /tmp/q_explanation.template.py tools/q_explanation.py > tools/fp_engine_patches/03-q_explanation.patch
```

## 共通ファイルに新しく修正を加えたとき

同じ手順で、そのファイルのパッチをこのフォルダに追加してください（ファイル名の番号順に適用されます）。
