# fp-master

ファイナンシャル・プランナー試験（FP2級・FP3級）の学習サイト。**FPマスター**（https://fp-master.jp）

`exam-site-shell` テンプレートから派生。共通エンジンの正本は `~/Projects/exam-site-shell`。サイト名・試験名・分野・CSV を差し替え、`python3 tools/build_all.py` で SPA・静的 SEO ページ・配布用バンドルを生成します。

## フォルダ構成

```
exam-site-shell/
├── README.md                 … このファイル
├── site-config.json          … サイト名・試験名・テーマ色・ナビ・公式リンク
├── index.html                … 学習 SPA（過去問・一問一答・用語など）
├── about.html / privacy.html / related-sites.html
├── site-pages.css / site-theme.css
├── data/                     … 問題・用語・試験ガイド CSV（差し替え・[data/README.md](data/README.md)）
├── sites/                    … 本番サイトごとの運用メモ（テンプレ内・コードは置かない）
├── articles/ terms/ q/       … ビルドで生成される SEO / 過去問ページ
├── tools/                    … 生成・検証スクリプト
├── docs/                     … 運用ルール（正本）
├── .cursor/rules/            … Cursor 向けルール
├── .github/workflows/        … GitHub Pages デプロイ例
└── public_site/              … build 出力（Git 管理外・配布用）
```

自動生成（手編集しない）: `exam-site-data-past.js`, `exam-site-data-practice.js`, `exam-site-data-ichimondou.js`, `site-config.js`, `site-theme.css`, `sitemap.xml`, `articles/**`, `terms/g-*.html` など。

## クイックスタート

```bash
python3 tools/build_all.py
python3 -m http.server 8765
```

- トップ（SPA）: http://127.0.0.1:8765/
- 試験ガイド: http://127.0.0.1:8765/articles/
- 用語集: http://127.0.0.1:8765/terms/

## 差し替えポイント

| ファイル | 内容 |
|----------|------|
| `site-config.json` | ブランド名、試験名、ドメイン、分野、ナビ、`theme.accent`、公式リンク |
| `data/past_questions.csv` | 過去問（静的 `q/past/`） |
| `data/practice_questions.csv` | 実践演習（静的 `q/practice/`・任意） |
| `data/ichimon_questions.csv` | 一問一答（静的 `q/ichimon/`・任意） |
| `data/glossary_terms.csv` | 用語（本番 300件以上想定） |
| `data/guide_articles.csv` | 試験ガイド（本番 100本以上想定） |

## 複数サイト（本番）への反映

テンプレを正本にし、本番は `tools/sync_from_template.py --target /path/to/site` で共通部分だけコピーします。  
手順の詳細: **[docs/multi-site-workflow.md](docs/multi-site-workflow.md)**（本番リポジトリは `--target` で明示したローカルパスのみ）。

## 運用ルール

**迷ったら [docs/ORGANIZATION.md](docs/ORGANIZATION.md)**（フォルダの役割・ルールの優先順位）。  
詳細索引は [docs/README.md](docs/README.md)。試験ガイドの新規記事は `python3 tools/scaffold_guide_article.py`（[guide-article-template.md](docs/guide-article-template.md)）が最短です。要約:

- 正本: [docs/seo-article-guidelines.md](docs/seo-article-guidelines.md)
- 問題データ・静的 `q/`: [docs/question-static-pages.md](docs/question-static-pages.md)
- Cursor: [.cursor/rules/](.cursor/rules/)
- リンク切れ禁止（`validate_internal_links.py`）
- 試験ガイド記事の正本は `data/guide_articles.csv`・`fp2/data/guide_articles.csv`（直接編集する）。2026年6月の一括書き換え用 `tools/fp_rewrite_batch*.py` は事実確認前の古い文章を含んでいたため 2026-12-17 に削除した
- 試験制度の誤った表現は `tools/fact_patterns.py` に登録し、CSV検査と記事ページ・問題ページ・用語ページの検査で止める
- 法改正で変わる数値は `data/law_parameters.py` と [docs/law-update-procedure.md](docs/law-update-procedure.md) で管理する
- 運用者向け情報を公開ページに出さない
- 試験ガイド一覧はラベルのみ色分け（カード本体は中立）

## ビルドと検証

**FPマスター（このリポジトリ）では `tools/fp_site_build.py` を使います。** GitHub Actions もこれを実行します。

```bash
python3 tools/fp_site_build.py
```

テンプレ同期で上書きされる共通ファイルへの FP 固有の修正（過去問の資料表示・検証済み解説の表示など）を
`tools/fp_engine_patches/` から再適用し、`tools/build_all.py` を実行したあと、
`tools/check_fp_site_customizations.py` で修正が生成物に反映されているかを検査します。
`build_all.py` だけを実行すると、同期後に修正が消えていても気づけません。

ビルドの最後に `tools/fp_seo_enhance.py` が、SEO・表示速度の仕上げ（アプリの問題データの非同期読み込み、Google Fonts の非ブロッキング化、内部リンクを正規 URL にそろえる、FP3級・FP2級の同じ用語のページを title と相互リンクで区別、アプリのパンくずの修正、`404.html`、サイトマップの lastmod を本文が変わった日にする）を生成物に適用します。公開用（`public_site/`）だけには、さらにアプリ本体の JS を外部ファイル（`app-N.js`）に切り出し、共通 CSS をページの種類ごとに未使用ルールを除いた版（`site-pages-q.css` など）に差し替えます。開発用の `index.html`・`site-pages.css` はそのまま編集してください。lastmod の記録は `data/sitemap_lastmod.json`（ビルド後にコミットしてください）。詳細は [tools/fp_engine_patches/README.md](tools/fp_engine_patches/README.md)。

FP3級 過去問・一問一答の解説の正本は `data/fp3_past_explanations/`、FP2級 過去問（学科）は `data/fp2_past_explanations/`、FP2級 実技（問題文・公式の正解・解説）は `data/fp2_jitsugi/` です（CSV を直接編集しない。FP2級の CSV はビルドのたびに作り直されます）。

法改正（税制改正・年金額の改定など）への対応は [docs/law-update-procedure.md](docs/law-update-procedure.md)。法改正で変わる数値の一覧は `data/law_parameters.py`、検査と使用箇所の一覧は `python3 tools/check_law_parameters.py`（本番ビルドでも毎回検査）。

テンプレ共通の手順:

```bash
python3 tools/build_all.py
```

実行内容: CSV 検証 → 設定反映 → JS/HTML 生成 → SEO 検証 → 内部リンク検証 → `public_site/` 配置。

個別実行:

```bash
python3 tools/validate_csv.py
python3 tools/validate_internal_links.py   # 生成後
python3 tools/audit_article_freshness.py   # 任意
```

## 任意: 表示ストレステスト

長い試験名・多分野でも崩れないか確認する場合:

```bash
python3 tools/stress_config_build.py
```

実行後は `site-config.json` を元に戻し、再ビルドしてください。

## 注意

同梱 CSV・`example.com` リンクはサンプルです。本番公開前に公式 URL・権利・プライバシー・GA4 を必ず確認してください。
