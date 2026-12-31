#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FPマスター固有の修正が、ビルド生成物（q/・アプリ用JS・public_site/）に反映されているか検査する。

  python3 tools/check_fp_site_customizations.py

tools/fp_site_build.py の最後に実行される。1つでも欠けていれば終了コード1でビルドを止める
（テンプレ同期で共通ファイルが上書きされ、修正が消えた状態で公開されるのを防ぐ）。

検査内容:
  1. 資料（表・図）… diagram_id がある過去問の静的ページ・アプリ用データに資料が含まれる
  2. 検証済み解説 … 過去問・一問一答の静的ページに、書いた解説がそのまま表示されている
  3. CSV と解説の正本（data/fp3_past_explanations/）が一致している
  4. アプリの解説の改行保持 CSS、public_site/ への q-materials.css の配置
  5. 級ごとの色分け（site-theme.css）と FP2級専用のファビコン・OGP 画像
  6. アクセス解析（GA4）の測定IDが FP3級・FP2級とも入っている
  7. FP固有のファイルでカード・枠に色の帯（縦線・横線）を付けていない（CLAUDE.md）
  8. 結果画面で「お疲れさま」・励まし・今日の目標（一問一答も）・バッジを非表示にしている
  9. バッジ獲得・レベルアップの自動のお知らせ（小窓）を止める処理がアプリに入っている
"""

from __future__ import annotations

import csv
import html
import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PAST_CSV = ROOT / "data" / "past_questions.csv"
ICHIMON_CSV = ROOT / "data" / "ichimon_questions.csv"
PAST_JS = ROOT / "exam-site-data-past.js"
PUBLIC = ROOT / "public_site"


def _rows(path: Path) -> list[dict]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def _snippet(text: str) -> str:
    """ページ内に現れるはずの、解説冒頭の一部（HTML エスケープ後）。"""
    first = re.split(r"[\n]", text.strip())[0]
    return html.escape(first[:24])


_FOLDED_EXP_RE = re.compile(
    r'class="q-exp-summary"[^>]*>(.*?)</p>.*?<details class="q-exp-more".*?</summary>'
    r'(?:<section class="q-exp-section" aria-labelledby="q-exp-correct-h"><h3[^>]*>[^<]*</h3><p>(.*?)</p>)?',
    re.S,
)


def _exp_shown(page: str, correct: str) -> bool:
    """検証済み解説の冒頭がページにあるか。解説を「一文＋折りたたみ」にしたページ（fp_seo_enhance.py）は、
    一文の説明と「正解の理由」の残りをつないだ本文で確かめる。"""
    snip = _snippet(correct)
    if snip in page:
        return True
    m = _FOLDED_EXP_RE.search(page)
    if not m:
        return False
    summary = html.unescape(re.sub(r"<[^>]+>", "", m.group(1) or "")).replace("\n", "")
    rest = html.unescape(re.sub(r"<[^>]+>", "", m.group(2) or "")).replace("\n", "")
    # 「本問は『…』を選びます。」の前置きは、一文の説明のあと詳しい解説の先頭に回している
    intro = re.match(r"本問は「[^」]*」を選びます。", rest)
    joined = intro.group(0) + summary + rest[intro.end():] if intro else summary + rest
    return html.unescape(snip).replace("\n", "") in joined


def _has_materials(diagram_id: str) -> bool:
    """図表 JSON に表示する中身があるか（公表問題に資料がない問は sections が空）。"""
    path = ROOT / "data" / "question_diagrams" / f"{diagram_id}.json"
    if not path.is_file():
        return True  # JSON が無いのは異常なので検査対象にする
    data = json.loads(path.read_text(encoding="utf-8"))
    return bool(data.get("sections")) if data.get("type") == "fp_materials" else True


def _check_index_policy(site_dir: Path, errors: list[str]) -> None:
    policy_path = site_dir / "data" / "practice_index_policy.json"
    if not policy_path.is_file():
        return
    label = "FP2級 " if site_dir.name == "fp2" else ""
    noindex = set(json.loads(policy_path.read_text(encoding="utf-8")).get("noindex", []))
    bad = []
    for q in noindex:
        page = site_dir / f"q/practice/p{int(q):03d}/index.html"
        if page.is_file() and "noindex" not in page.read_text(encoding="utf-8")[:4000]:
            bad.append(q)
    if bad:
        errors.append(f"{label}実践演習: noindex 方針の {len(bad)} ページに noindex が付いていません（例：第{sorted(bad)[0]}問）")
    sm = (site_dir / "sitemap.xml").read_text(encoding="utf-8") if (site_dir / "sitemap.xml").is_file() else ""
    leaked = [q for q in noindex if f"q/practice/p{int(q):03d}/" in sm]
    if leaked:
        errors.append(f"{label}実践演習: noindex の {len(leaked)} ページがサイトマップに含まれています")


def main() -> int:
    errors: list[str] = []

    # --- 1. 資料 ---
    past = _rows(PAST_CSV)
    js = PAST_JS.read_text(encoding="utf-8")
    js_by_id: dict[int, dict] = {}
    m = re.search(r"const CSV_IMPORTED_QUESTIONS = \[\n(.*?)\n\];", js, re.S)
    if m:
        for line in m.group(1).splitlines():
            line = line.strip().rstrip(",")
            if line.startswith("{"):
                o = json.loads(line)
                js_by_id[o["id"]] = o
    if not js_by_id:
        errors.append("exam-site-data-past.js から問題データを読み取れません")
    for r in past:
        year, qno = int(r["exam_year"]), int(r["question_no"])
        page = ROOT / f"q/past/y{year}/q{qno:02d}/index.html"
        text = page.read_text(encoding="utf-8") if page.is_file() else ""
        label = f"{year}年 第{qno}問"
        if not text:
            errors.append(f"{label}: 静的ページがありません（{page.relative_to(ROOT)}）")
            continue
        if r.get("diagram_id") and _has_materials(r["diagram_id"]):
            if 'class="q-materials"' not in text:
                errors.append(f"{label}: 静的ページに資料（表・図）が表示されていません")
            if "q-materials.css" not in text:
                errors.append(f"{label}: 静的ページが q-materials.css を読み込んでいません")
            if js_by_id and not js_by_id.get(year * 100 + qno, {}).get("materialsHtml"):
                errors.append(f"{label}: アプリ用データに資料（materialsHtml）がありません")
        # --- 2. 検証済み解説（過去問） ---
        if r.get("explanation_correct") and r.get("explanation_point"):
            if "覚え方・注意点" not in text or not _exp_shown(text, r["explanation_correct"]):
                errors.append(f"{label}: 検証済みの解説がそのまま表示されていません")

    # FP2級 過去問（data/fp2_past_explanations/ → 取り込み時に fp2/data/past_questions.csv へ反映）
    fp2_csv = ROOT / "fp2" / "data" / "past_questions.csv"
    n_fp2 = 0
    for r in _rows(fp2_csv) if fp2_csv.is_file() else []:
        if not (r.get("explanation_correct") and r.get("explanation_point")):
            continue
        n_fp2 += 1
        year, qno = int(r["exam_year"]), int(r["question_no"])
        page = ROOT / f"fp2/q/past/y{year}/q{qno:02d}/index.html"
        text = page.read_text(encoding="utf-8") if page.is_file() else ""
        if not text:
            errors.append(f"FP2級 {year}年 第{qno}問: 静的ページがありません")
        elif "覚え方・注意点" not in text or not _exp_shown(text, r["explanation_correct"]):
            errors.append(f"FP2級 {year}年 第{qno}問: 検証済みの解説がそのまま表示されていません")
    # FP2級 実技（data/fp2_jitsugi/ → 問61〜100）：公式の正解・資料の画像が表示されているか
    n_jitsugi = 0
    for r in _rows(fp2_csv) if fp2_csv.is_file() else []:
        year, qno = int(r["exam_year"]), int(r["question_no"])
        jitsugi = qno > 60
        n_jitsugi += jitsugi
        label = f"FP2級{'実技' if jitsugi else ''} {year}年 第{qno}問"
        page = ROOT / f"fp2/q/past/y{year}/q{qno:02d}/index.html"
        text = page.read_text(encoding="utf-8") if page.is_file() else ""
        if not text:
            continue  # ページなしは上のループで報告済み
        if not jitsugi:
            pass
        elif "正解未収録" in r.get("tags", "") or "正解・解説は解答資料の公表後" in text:
            errors.append(f"{label}: 正解が未収録のままです（data/fp2_jitsugi/ を確認）")
        elif html.escape(r["correct"]) not in text:
            errors.append(f"{label}: 公式の正解が問題ページに表示されていません")
        did = r.get("diagram_id", "")
        if did:
            spec = json.loads((ROOT / "data" / "question_diagrams" / f"{did}.json").read_text(encoding="utf-8"))
            for sec in spec.get("sections", []):
                if sec.get("type") == "fp_table":
                    # 表で作り直した資料（画像なし）：表の見出しが問題ページに出ていること
                    if html.escape(str(sec.get("title") or "")) not in text:
                        errors.append(f"{label}: 資料の表が問題ページに表示されていません")
                    continue
                src = sec.get("src", "")
                if not (ROOT / src).is_file():
                    errors.append(f"{label}: 資料の画像 {src} がありません（tools/extract_fp2_jitsugi_figures.py）")
                elif PUBLIC.is_dir() and not (PUBLIC / src).is_file():
                    errors.append(f"{label}: 資料の画像 {src} が public_site に配置されていません（patch 06）")
                elif src not in text:
                    errors.append(f"{label}: 資料の画像が問題ページに表示されていません")
    # 記述・○×（FP2級実技）はアプリで入力して解答する（exam-site-data-past.js の "input"）
    n_input_rows = sum(1 for r in (_rows(fp2_csv) if fp2_csv.is_file() else []) if r.get("type") in ("open", "truefalse"))
    fp2_js = ROOT / "fp2" / "exam-site-data-past.js"
    n_input_js = fp2_js.read_text(encoding="utf-8").count('"input": {') if fp2_js.is_file() else 0
    if n_input_rows and n_input_js != n_input_rows:
        errors.append(f"FP2級実技: 記述・○×問題 {n_input_rows} 問のうち、アプリの入力式データは {n_input_js} 問です（patch 04）")
    if "function submitInputAnswer(" not in (ROOT / "index.html").read_text(encoding="utf-8"):
        errors.append("index.html: 記述・○×問題の入力式解答（submitInputAnswer）がありません")
    r_j = subprocess.run([sys.executable, "tools/fp2_jitsugi.py", "--check"], cwd=ROOT,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r_j.returncode != 0:
        errors.append("FP2級実技: CSV が正本と一致しません（tools/fp2_jitsugi.py --check）:\n" + r_j.stdout.strip())

    if (ROOT / "data" / "fp2_past_explanations").is_dir() and n_fp2 == 0:
        errors.append("FP2級: 検証済み解説が fp2/data/past_questions.csv に反映されていません（tools/import_fp2_past_questions.py）")

    for r in _rows(ICHIMON_CSV):
        if not (r.get("explanation_correct") and r.get("explanation_opposite") and r.get("explanation_point")):
            continue
        y, mm, n = r["id"].split("-")
        page = ROOT / f"q/ichimon/y{y}/i{mm}-{n}/index.html"
        text = page.read_text(encoding="utf-8") if page.is_file() else ""
        if not text:
            errors.append(f"一問一答 {r['id']}: 静的ページがありません")
        elif "間違えやすいポイント" not in text or not _exp_shown(text, r["explanation_correct"]):
            errors.append(f"一問一答 {r['id']}: 検証済みの解説がそのまま表示されていません")

    # FP3級 実践演習（tools/review_fp3_practice.py が生成・検証。要約が空の行＝検証済み）
    prac_csv = ROOT / "data" / "practice_questions.csv"
    n_prac = 0
    # 実技の＜資料＞がアプリ用データ（exam-site-data-practice.js）に入っているか
    prac_js = ROOT / "exam-site-data-practice.js"
    prac_js_text = prac_js.read_text(encoding="utf-8") if prac_js.is_file() else ""
    pm = re.search(r"const PRACTICE_QUESTIONS = (\{.*\});", prac_js_text, re.S)
    prac_by_num: dict[int, dict] = {}
    if pm:
        for lv in json.loads(pm.group(1)).values():
            for o in lv:
                prac_by_num[int(o["num"])] = o
    for r in _rows(prac_csv) if prac_csv.is_file() else []:
        did = (r.get("diagram_id") or "").strip()
        if did and _has_materials(did):
            page = ROOT / f"q/practice/p{int(r['question_no']):03d}/index.html"
            text = page.read_text(encoding="utf-8") if page.is_file() else ""
            if 'class="q-materials"' not in text:
                errors.append(f"実践演習 第{r['question_no']}問: 静的ページに資料（表・図）が表示されていません")
            if not prac_by_num.get(int(r["question_no"]), {}).get("materialsHtml"):
                errors.append(f"実践演習 第{r['question_no']}問: アプリ用データに資料（materialsHtml）がありません")
    for r in _rows(prac_csv) if prac_csv.is_file() else []:
        if r.get("explanation_summary") or not (r.get("explanation_correct") and r.get("explanation_point")):
            continue
        n_prac += 1
        page = ROOT / f"q/practice/p{int(r['question_no']):03d}/index.html"
        text = page.read_text(encoding="utf-8") if page.is_file() else ""
        if not text:
            errors.append(f"実践演習 第{r['question_no']}問: 静的ページがありません")
        elif "覚え方・注意点" not in text or not _exp_shown(text, r["explanation_correct"]):
            errors.append(f"実践演習 第{r['question_no']}問: 検証済みの解説がそのまま表示されていません")
    r2 = subprocess.run([sys.executable, "tools/review_fp3_practice.py", "--check"], cwd=ROOT,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r2.returncode != 0:
        tail = "\n".join(r2.stdout.strip().splitlines()[-8:])
        errors.append("実践演習: 正解の検証または解説の一致確認に失敗しました（tools/review_fp3_practice.py）:\n" + tail)

    # FP2級 実践演習（tools/review_fp2_practice.py が生成・検証）
    fp2_prac = ROOT / "fp2" / "data" / "practice_questions.csv"
    n_fp2_prac = 0
    for r in _rows(fp2_prac) if fp2_prac.is_file() else []:
        if r.get("explanation_summary") or not (r.get("explanation_correct") and r.get("explanation_point")):
            continue
        n_fp2_prac += 1
        page = ROOT / f"fp2/q/practice/p{int(r['question_no']):03d}/index.html"
        text = page.read_text(encoding="utf-8") if page.is_file() else ""
        if not text:
            errors.append(f"FP2級 実践演習 第{r['question_no']}問: 静的ページがありません")
        elif "覚え方・注意点" not in text or not _exp_shown(text, r["explanation_correct"]):
            errors.append(f"FP2級 実践演習 第{r['question_no']}問: 検証済みの解説がそのまま表示されていません")
    r3 = subprocess.run([sys.executable, "tools/review_fp2_practice.py", "--check"], cwd=ROOT,
                        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    if r3.returncode != 0:
        tail = "\n".join(r3.stdout.strip().splitlines()[-8:])
        errors.append("FP2級 実践演習: 正解の検証または解説の一致確認に失敗しました（tools/review_fp2_practice.py）:\n" + tail)

    # 実践演習の index 方針（*/practice_index_policy.json）がページとサイトマップに反映されているか
    for site_dir in (ROOT, ROOT / "fp2"):
        _check_index_policy(site_dir, errors)

    # FP2級のサイトマップ：URL に /fp2 が付いていること、robots.txt から参照されていること
    fp2_sm = (ROOT / "fp2" / "sitemap.xml")
    if fp2_sm.is_file():
        locs = re.findall(r"<loc>([^<]+)</loc>", fp2_sm.read_text(encoding="utf-8"))
        wrong = [u for u in locs if "/fp2/" not in u]
        if wrong:
            errors.append(f"FP2級 サイトマップ: /fp2 の付いていない URL が {len(wrong)} 件あります（例：{wrong[0]}。build_fp2_site.py の --base-url を確認）")
        for robots in (ROOT / "robots.txt", ROOT / "public_site" / "robots.txt"):
            if robots.is_file() and "/fp2/sitemap.xml" not in robots.read_text(encoding="utf-8"):
                errors.append(f"{robots.relative_to(ROOT)} に FP2級のサイトマップ（/fp2/sitemap.xml）がありません")

    # 「アプリで演習する」がその問題を直接開くリンク（#past-play-<問題ID>）になっているか
    for sample in (ROOT / "q/past/y2025/q01/index.html", ROOT / "fp2/q/past/y2025/q61/index.html",
                   ROOT / "q/practice/p001/index.html"):
        if sample.is_file() and "#past-play-" not in sample.read_text(encoding="utf-8"):
            errors.append(f"{sample.relative_to(ROOT)}: 「アプリで演習する」が問題を直接開くリンクになっていません（patch 01・02）")
    idx_text = (ROOT / "index.html").read_text(encoding="utf-8")
    if "function playQuestionById(" not in idx_text or "window.__appDeepLinked" not in idx_text:
        errors.append("index.html: 問題を直接開くリンク（#past-play-）の処理がありません")
    if "window.renderSrsBanner=renderSrsBanner" not in idx_text:
        errors.append("index.html: 復習画面の renderSrsBanner が公開されていません（復習タブでエラーになります）")
    # 初めての訪問者（検索からの訪問・クローラー）には応援レターを画面に重ねて表示しない（SEO：全画面ポップアップ・LCP）
    if "isReturningVisitor && !window.__appDeepLinked" not in idx_text:
        errors.append("index.html: 初回訪問で応援レターのポップアップを出さない処理（isReturningVisitor）がありません")
    # 問題ページの title は「FP3級 過去問 …」で始める（patch 09）
    sample_q = ROOT / "q/past/y2025/q01/index.html"
    if sample_q.is_file() and "<title>FP3級 過去問 " not in sample_q.read_text(encoding="utf-8")[:6000]:
        errors.append("q/past/y2025/q01: title が「FP3級 過去問 …」で始まっていません（patch 09・tools/q_page_seo.py）")

    # 法改正で変わる数値（data/law_parameters.py）：改正前の値が現行の値として残っていないか
    r_law = subprocess.run([sys.executable, "tools/check_law_parameters.py", "--check"], cwd=ROOT,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    for line in r_law.stdout.splitlines():
        if line.startswith("要見直し"):
            print("  注意: " + line + "（docs/law-update-procedure.md）")
    if r_law.returncode != 0:
        tail = "\n".join(l for l in r_law.stdout.splitlines() if l.startswith("NG"))[:2000]
        errors.append("法改正: 改正前の値が現行の値として残っています（tools/check_law_parameters.py）:\n" + tail)

    # 試験制度・資格についての誤った表現が、生成済みの記事ページ（共通の注記を含む）に出ていないか
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from tools.fact_patterns import scan_html_files

    # 公開する全ページ（記事・過去問・一問一答・用語・トップなど）を検査する
    skip_dirs = {"public_site", "node_modules", ".git", "docs", "reports", "tools"}
    site_pages = sorted(
        p for p in ROOT.rglob("*.html")
        if not (set(p.relative_to(ROOT).parts) & skip_dirs)
    )
    for page, hit, why in scan_html_files(site_pages)[:20]:
        errors.append(f"{page.relative_to(ROOT)}: 誤った表現「{hit}」が表示されています。正しくは：{why}（tools/fact_patterns.py）")

    # data/noindex_terms.txt の用語ページが noindex になり、サイトマップから外れているか（patch 08）
    nl_path = ROOT / "data" / "noindex_terms.txt"
    if nl_path.is_file():
        sm_root = (ROOT / "sitemap.xml").read_text(encoding="utf-8") if (ROOT / "sitemap.xml").is_file() else ""
        for line in nl_path.read_text(encoding="utf-8").splitlines():
            name = line.strip()
            if not name or name.startswith("#"):
                continue
            page = ROOT / "terms" / name
            if page.is_file() and "noindex" not in page.read_text(encoding="utf-8")[:4000]:
                errors.append(f"terms/{name}: noindex が付いていません（patch 08・data/noindex_terms.txt）")
            if f"/terms/{name}" in sm_root:
                errors.append(f"terms/{name}: noindex の用語ページがサイトマップに含まれています")

    # 記事本文の文字化け（語ごとに「—」で区切られた文）が残っていないか
    for gpath in (ROOT / "data" / "guide_articles.csv", ROOT / "fp2" / "data" / "guide_articles.csv"):
        for g in _rows(gpath) if gpath.is_file() else []:
            for col, val in g.items():
                if isinstance(val, str) and len(re.findall(r"—[^—\s]{1,3}—", val)) >= 8:
                    errors.append(f"{gpath.relative_to(ROOT)} [{g.get('slug')}] {col}: 語ごとに「—」で区切られた文があります（読めない文章）")

    # --- 3. CSV と解説の正本の一致 ---
    r = subprocess.run(
        [sys.executable, "tools/apply_fp3_reviewed_explanations.py", "--check"],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    if r.returncode != 0:
        errors.append("CSV の解説が正本（data/fp3_past_explanations/）と一致しません:\n" + r.stdout.strip())

    # --- 4. アプリの CSS・配置 ---
    index = (ROOT / "index.html").read_text(encoding="utf-8")
    if not re.search(r"\.exp-text\{[^}]*white-space:pre-line", index):
        errors.append("index.html: 過去問解説（.exp-text）の改行保持 CSS がありません")
    if "#page-quiz .q-pdf-figure img{" not in index:
        errors.append("index.html: 資料画像（.q-pdf-figure img）を画面幅に収める CSS がありません")
    if ".q-pdf-figure img" not in (ROOT / "q-materials.css").read_text(encoding="utf-8"):
        errors.append("q-materials.css: 資料画像（.q-pdf-figure img）の CSS がありません")
    if not re.search(r"\.ichi-result-exp\{[^}]*white-space:pre-line", index):
        errors.append("index.html: 一問一答解説（.ichi-result-exp）の改行保持 CSS がありません")
    # アクセス解析（GA4）の測定ID。FP2級は 2026-06〜12 の間、空のため /fp2/ が計測されていなかった
    for cfg_rel in ("site-config.json", "fp2/site-config.json"):
        mid = str(json.loads((ROOT / cfg_rel).read_text(encoding="utf-8")).get("ga4MeasurementId") or "").strip()
        if not re.fullmatch(r"G-[A-Za-z0-9]+", mid):
            errors.append(f"{cfg_rel}: アクセス解析の測定ID（ga4MeasurementId）が空か不正です")
        else:
            js_rel = Path(cfg_rel).parent / "site-analytics.js"
            if mid not in (ROOT / js_rel).read_text(encoding="utf-8"):
                errors.append(f"{js_rel}: 測定ID {mid} が入っていません（tools/apply_site_config.py を確認）")
    # カード・枠の色の帯（縦線・横線）の禁止（CLAUDE.md）。FP固有のファイルで新しく足していないか
    stripe_re = re.compile(
        r"border-(?:left|right|top|bottom)\s*:\s*[2-9]px\s+solid|inset\s+-?[2-9]px\s+0\s+0|inset\s+0\s+-?[2-9]px\s+0"
    )
    for rel in ("tools/fp_grade_theme.css", "tools/fp_seo_enhance.py"):
        for i, line in enumerate((ROOT / rel).read_text(encoding="utf-8").splitlines(), 1):
            if stripe_re.search(line):
                errors.append(f"{rel}:{i}: カード・枠に色の帯（縦線・横線）を付けています（CLAUDE.md の禁止事項）")
    # 過去問・実践演習の結果画面をシンプルにする（お疲れさま・励まし・今日の目標・バッジを出さない）
    for rel in ("site-theme.css", "fp2/site-theme.css"):
        if "#score-badges-earned,\n#ichi-score-goal {" not in (ROOT / rel).read_text(encoding="utf-8"):
            errors.append(f"{rel}: 結果画面の「お疲れさま」・今日の目標などを非表示にする CSS がありません（tools/fp_grade_theme.css）")
    # バッジ獲得・レベルアップの自動のお知らせ（小窓）を止める処理（tools/fp_site_build.py が挿入）
    for rel in ("index.html", "fp2/index.html"):
        if "<!-- FP_NO_AUTO_POPUPS -->" not in (ROOT / rel).read_text(encoding="utf-8"):
            errors.append(f"{rel}: バッジ・レベルアップの自動のお知らせを止める処理がありません（tools/fp_site_build.py）")
    # 級ごとの色分け（tools/fp_grade_theme.css → 各 site-theme.css）とファビコン・OGP 画像
    grade_marker = "== 級ごとの色分け（FPマスター固有） =="
    theme_files = [Path("site-theme.css"), Path("fp2/site-theme.css")]
    if PUBLIC.is_dir():
        theme_files += [Path("public_site/site-theme.css"), Path("public_site/fp2/site-theme.css")]
    for rel in theme_files:
        p = ROOT / rel
        if p.is_file() and grade_marker not in p.read_text(encoding="utf-8"):
            errors.append(f"{rel}: 級ごとの色分けの CSS がありません（tools/fp_engine_patches/14-site_config_grade_theme.patch を確認）")
    for name in ("assets/brand/og-image.png", "assets/brand/favicon-32.png", "favicon.ico"):
        a, b = ROOT / name, ROOT / "fp2" / name
        if a.is_file() and b.is_file() and a.read_bytes() == b.read_bytes():
            errors.append(f"fp2/{name}: FP3級と同じ画像です（FP2級専用の画像を tools/build_fp2_site.py の手順で作り直してください）")
    if PUBLIC.is_dir():
        if not (PUBLIC / "q-materials.css").is_file():
            errors.append("public_site/q-materials.css がありません（tools/prepare_public_site.sh の配置対象を確認）")
        if not (PUBLIC / "fp2" / "q-materials.css").is_file():
            errors.append("public_site/fp2/q-materials.css がありません（tools/build_fp2_site.py の SHELL_FILES を確認）")
        if not (PUBLIC / "fp2" / "index.html").is_file():
            errors.append("public_site/fp2/index.html がありません（FP2級サイトがビルドされていません）")
    else:
        errors.append("public_site/ がありません（tools/build_all.py が完走していません）")

    if errors:
        print(f"FP固有の修正の検査: NG（{len(errors)} 件）", file=sys.stderr)
        kinds: dict[str, int] = {}
        for e in errors:
            k = e.split(": ", 1)[-1].splitlines()[0]
            kinds[k] = kinds.get(k, 0) + 1
        print("  内訳:", file=sys.stderr)
        for k, n in sorted(kinds.items(), key=lambda kv: -kv[1]):
            print(f"    {n:4d} 件  {k}", file=sys.stderr)
        print("  例:", file=sys.stderr)
        for e in errors[:10]:
            print(f"    - {e}", file=sys.stderr)
        print(
            "対処: python3 tools/fp_site_build.py を実行すると修正を再適用してビルドし直します。"
            "再適用できない場合は tools/fp_engine_patches/README.md を参照してください。",
            file=sys.stderr,
        )
        return 1
    print(f"FP固有の修正の検査: OK（FP3級過去問 {len(past)} 問・一問一答・FP2級過去問 {n_fp2} 問（うち実技 {n_jitsugi} 問）・実践演習 FP3級{n_prac}問／FP2級{n_fp2_prac}問・資料・CSS・配置）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
