# FPマスター（fp-master）作業ルール

運用ルールの全体は `README.md`・`docs/ORGANIZATION.md`。ここには必ず守る禁止事項を置く。

## デザインの禁止事項（運営者の指示・2026-12-31）

- **カード・枠・ボックス・ヘッダーに、色の帯（縦線・横線）を付けない。**
  - 例：`border-left: 4px solid 色`、`border-top: 3px solid 色`、`box-shadow: inset 4px 0 0 色` のような、片側だけの太い色線
  - 理由：AI で作ったような見た目になるため
  - 目立たせたいときは、地の色・枠線（四辺同じ太さの1px）・ボタン・文字の色で行う
  - 共通ファイル（`index.html`・`seo-editorial.css` など）にある既存の色の帯は `tools/fp_grade_theme.css` の末尾で打ち消している。新しく見つけたらそこへ足す
  - 例外：引用（`blockquote`）の左線は引用であることを示す一般的な表記のため残す

## ビルド

- 本番ビルドは `python3 tools/fp_site_build.py`（共通ファイルへの FP 固有の修正を再適用してから全体をビルドし、検査する）
- 生成物（`site-theme.css`・`articles/**`・`q/**` など）を直接編集しない。正本（`data/*.csv`・`tools/*`）を直す
