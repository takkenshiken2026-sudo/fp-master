# FP固有の修正パッチ（テンプレ同期で消えないようにするため）

テンプレ（exam-site-shell）の同期は、テンプレ側の `tools/template_sync_manifest.txt` に載っている
共通ファイルをテンプレ版で上書きします。FPマスターで共通ファイルに加えた修正は、そのままだと
次の同期で消えます（2026-06 の 8d6b2006 で、過去問の資料表示がこれで消えていました）。

そこで、共通ファイルへの修正をこのフォルダにパッチとして保存し、本番ビルド
`python3 tools/fp_site_build.py`（GitHub Actions もこれを実行）が毎回自動で再適用します。

| パッチ | 対象ファイル | 内容 |
|---|---|---|
| 01-build_past_question_pages.patch | tools/build_past_question_pages.py | 過去問ページに資料（表・図）を表示、検証済み解説をそのまま表示、FP2級実技の記述・○×問題の公式の正解を表示、「アプリで演習する」をその問題を直接開くリンク（#past-play-ID）に |
| 02-build_practice_ichimon_pages.patch | tools/build_practice_ichimon_pages.py | 一問一答・実践演習の検証済み解説をそのまま表示、実践演習の noindex 方針、「アプリで演習する」をその問題を直接開くリンクに |
| 03-q_explanation.patch | tools/q_explanation.py | 検証済み解説の描画処理（記述・○×問題は「ほかの選択肢」なし） |
| 04-csv_to_exam_site_past_js.patch | tools/csv_to_exam_site_past_js.py | アプリ用データに資料（materialsHtml）を出力、記述・○×問題（FP2級実技）の入力式解答データ（input・textAfter）を出力 |
| 05-validate_public_content.patch | tools/validate_public_content.py | 公表問題の伏せ字（×××・△△△）を問題ページで許容 |
| 06-prepare_public_site.patch | tools/prepare_public_site.sh | q-materials.css と FP2級実技の資料画像（assets/q-diagrams/fp2-*.png）を公開フォルダへ配置 |
| 07-validate_csv.patch | tools/validate_csv.py | 記述・○×問題（FP2級実技）の正解を文字列で許容 |
| 08-seo_utils.patch | tools/seo_utils.py | `data/noindex_terms.txt` の用語ページに noindex を付けてサイトマップから外す |
| 09-q_page_seo.patch | tools/q_page_seo.py | 問題ページの title・H1・説明文の先頭を「FP3級 過去問 令和7年度 学科 第1問…」にする（試験の正式名で検索結果の表示幅が埋まり、年度・問題番号・分野が切れていたため） |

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
