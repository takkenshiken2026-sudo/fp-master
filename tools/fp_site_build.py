#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FPマスター（fp-master）の本番ビルドの入口。GitHub Actions もこれを実行する。

  python3 tools/fp_site_build.py              # 修正の再適用 → 全体ビルド → 検査
  python3 tools/fp_site_build.py --patch-only # 修正の再適用だけ（テンプレ同期の直後など）

テンプレ（exam-site-shell）の同期は、テンプレ側の同期リストに載っている共通ファイルを
テンプレ版で上書きする。2026-06 の同期（8d6b2006）では、過去問の資料（表・図）の表示処理が
これで消え、実技の問題が解けない状態で公開されていた。

再発防止のため、このスクリプトは毎回のビルド前に次を行う。
  1. tools/fp_engine_patches/*.patch（FP固有の修正）を共通ファイルへ再適用する
     - 適用済みなら何もしない
     - そのまま当たらない場合は 3-way マージを試す
     - それでも当たらない場合はビルドを止める（壊れた状態で公開しない）
  2. アプリの解説の改行保持（index.html の CSS）と、バッジ・レベルアップの自動のお知らせを止める処理を確認し、消えていれば戻す
  3. 図表 JSON と検証済み解説を、正本（tools/fp3_* ・ data/fp3_past_explanations/）から再生成する
  4. tools/build_all.py を実行する
  5. tools/fp_seo_enhance.py で SEO・表示速度の仕上げを生成物に適用する
  6. tools/check_fp_site_customizations.py・fp_seo_enhance.py --check で生成物を検査する

このファイル・tools/fp_engine_patches/・tools/check_fp_site_customizations.py は
FPマスター固有で、テンプレの同期リストに含まれないため同期で上書きされない。
"""

from __future__ import annotations

import argparse
import re
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATCH_DIR = ROOT / "tools" / "fp_engine_patches"
INDEX_HTML = ROOT / "index.html"

# アプリ（SPA）で解説の改行を保持する CSS。index.html はテンプレの部分同期で
# 書き換わる可能性があるため、毎回確認する。
SPA_CSS_FIXES = [
    # (修正前の記述にだけ一致するパターン, 置換後)
    (re.compile(r"(\.exp-text\{color:var\(--text\);margin-bottom:10px)\}"), r"\1;white-space:pre-line}"),
    (re.compile(r"(\.ichi-result-exp\{[^}]*?)white-space:normal\}"), r"\1white-space:pre-line}"),
    # FP2級実技の資料画像（pdf_figure）を画面幅に収める
    (
        re.compile(r"(#page-quiz \.q-fp-table-wrap\{margin:\.85rem 0\})(?!\n#page-quiz \.q-pdf-figure)"),
        r"\1\n#page-quiz .q-pdf-figure{margin:.85rem 0}\n#page-quiz .q-pdf-figure img{display:block;max-width:100%;height:auto;background:#fff}",
    ),
]


# アプリ（SPA）でバッジ獲得・レベルアップの自動のお知らせ（小窓）を出さない（運営者の指示 2026-12-31）。
# バッジ・レベル自体は付与し、「記録・分析」のバッジ一覧から開いてシェアすることはできる。
# アプリ本体は問題データの読み込み後に実行される（app:scripts-ready）ため、その後で関数を差し替える。
# index.html はテンプレの同期で書き換わる可能性があるため、毎回確認して入れる。
SPA_NO_POPUPS_MARKER = "<!-- FP_NO_AUTO_POPUPS -->"
SPA_NO_POPUPS_SCRIPT = SPA_NO_POPUPS_MARKER + """
<script>
/* FPマスター固有（tools/fp_site_build.py が挿入）: バッジ獲得・レベルアップの自動のお知らせを出さない */
(function(){
  function off(){
    window.openLevelUpShare=function(){};
    window.tryOpenNextBadgeEarnPopup=function(){ try{ _badgeEarnQueue.length=0; }catch(_e){} };
  }
  if(window.__appScriptsPending) document.addEventListener('app:scripts-ready', off); else off();
})();
</script>
"""


def run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    print("+", " ".join(cmd), flush=True)
    return subprocess.run(cmd, cwd=ROOT, check=check)


def _git_apply(args: list[str], patch: Path) -> bool:
    r = subprocess.run(
        ["git", "apply", *args, str(patch)],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    return r.returncode == 0


def reapply_engine_patches() -> None:
    patches = sorted(PATCH_DIR.glob("*.patch"))
    if not patches:
        raise SystemExit(f"error: パッチがありません: {PATCH_DIR}")
    failed: list[str] = []
    for patch in patches:
        if _git_apply(["--reverse", "--check"], patch):
            print(f"  適用済み: {patch.name}")
            continue
        if _git_apply(["--check"], patch) and _git_apply([], patch):
            print(f"  再適用しました: {patch.name}")
            continue
        if _git_apply(["--3way"], patch):
            print(f"  3-way で再適用しました（内容を確認してください）: {patch.name}")
            continue
        failed.append(patch.name)
    if failed:
        print(
            "\nerror: 次の修正を共通ファイルへ再適用できませんでした（テンプレ側で同じ箇所が変更された可能性）:\n  "
            + "\n  ".join(failed)
            + "\n対処: パッチの「+」行の内容を対象ファイルへ手で反映し、パッチを作り直してください。"
            "手順は tools/fp_engine_patches/README.md の「再適用に失敗したとき」。",
            file=sys.stderr,
        )
        raise SystemExit(1)


def ensure_spa_css() -> None:
    text = INDEX_HTML.read_text(encoding="utf-8")
    new = text
    for pattern, repl in SPA_CSS_FIXES:
        new, n = pattern.subn(repl, new, count=1)
        if n:
            print(f"  index.html の CSS を戻しました: {pattern.pattern}")
    if SPA_NO_POPUPS_MARKER not in new and "</body>" in new:
        head, _, tail = new.rpartition("</body>")
        new = head + SPA_NO_POPUPS_SCRIPT + "</body>" + tail
        print("  index.html にバッジ・レベルアップの自動のお知らせを止める処理を入れました")
    if new != text:
        INDEX_HTML.write_text(new, encoding="utf-8")


def add_fp2_sitemap_to_robots() -> None:
    """robots.txt に FP2級のサイトマップを追記する。

    robots.txt は共通ツール（site_config.py）がルートのサイトマップ1行だけで書き出すため、
    /fp2/sitemap.xml が検索エンジンに伝わらない。公開用（public_site）にも同じ行を足す。
    """
    cfg = json.loads((ROOT / "fp2" / "site-config.json").read_text(encoding="utf-8"))
    origin = str(cfg.get("siteOrigin") or "").rstrip("/")
    base = "/" + str(cfg.get("basePath") or "fp2").strip("/")
    line = f"Sitemap: {origin}{base}/sitemap.xml"
    if not (ROOT / "fp2" / "sitemap.xml").is_file():
        return
    for robots in (ROOT / "robots.txt", ROOT / "public_site" / "robots.txt"):
        if not robots.is_file():
            continue
        text = robots.read_text(encoding="utf-8")
        if line not in text:
            robots.write_text(text.rstrip("\n") + "\n" + line + "\n", encoding="utf-8")
            print(f"robots.txt に追記: {robots.relative_to(ROOT)} ← {line}")


def main() -> int:
    ap = argparse.ArgumentParser(description="FPマスターの本番ビルド（修正の再適用つき）")
    ap.add_argument("--patch-only", action="store_true", help="修正の再適用だけ行い、ビルドしない")
    args = ap.parse_args()
    py = sys.executable

    print("== 1. FP固有の修正を共通ファイルへ再適用")
    reapply_engine_patches()
    print("== 2. アプリの CSS を確認")
    ensure_spa_css()
    if args.patch_only:
        return 0

    print("== 3. 図表・検証済み解説を正本から再生成")
    run([py, "tools/build_fp3_question_diagrams.py"])
    run([py, "tools/build_fp3_gakka_family_trees.py"])
    run([py, "tools/apply_fp3_reviewed_explanations.py"])
    run([py, "tools/review_fp3_practice.py", "--write"])
    run([py, "tools/select_fp3_practice_index.py", "--write"])
    run([py, "tools/review_fp2_practice.py", "--write"])
    run([py, "tools/select_fp3_practice_index.py", "--site", "fp2", "--write"])

    print("== 4. 全体ビルド")
    run([py, "tools/build_all.py"])
    add_fp2_sitemap_to_robots()

    print("== 5. SEO・表示速度の仕上げ（データの非同期読み込み・フォント・内部リンク・404・lastmod）")
    run([py, "tools/fp_seo_enhance.py"])

    print("== 6. FP固有の修正が生成物に反映されているか検査")
    run([py, "tools/check_fp_site_customizations.py"])
    run([py, "tools/fp_seo_enhance.py", "--check"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
