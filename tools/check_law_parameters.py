#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
法改正で変わる数値（data/law_parameters.py）について、
  1. 改正前の値を現行の値として書いている記述が残っていないか（stale）を検査し、
  2. 各数値がどの解説・問題・用語で使われているか（改正時に見直す箇所）の一覧を書き出す。

  python3 tools/check_law_parameters.py            # 検査＋ docs/audit/law-parameters-report.md を更新
  python3 tools/check_law_parameters.py --check    # 検査のみ（レポートは書かない。fp_site_build の検査用）
  python3 tools/check_law_parameters.py --strict   # 見直し期限（review_by）切れも失敗扱い

年1回の見直し手順は docs/law-update-procedure.md。
"""

from __future__ import annotations

import csv
import datetime as dt
import importlib.util
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
PARAMS_PATH = ROOT / "data" / "law_parameters.py"
REPORT = ROOT / "docs" / "audit" / "law-parameters-report.md"
CONTEXT = 40  # stale の前後で「改正前の説明」の語を探す文字数

# 正本（解説の元データ）
SOURCE_GLOBS = [
    "data/fp3_past_explanations/*.py",
    "data/fp2_past_explanations/*.py",
    "data/fp2_jitsugi/*.py",
    "data/fp3_practice_explanations/*.py",
    "tools/review_fp3_practice.py",
    "tools/review_fp2_practice.py",
]
# サイトに出る CSV（過去問は出題年の法令で出題されるため、解説の列だけを見る）
CSV_FILES = {
    "data/practice_questions.csv": None,
    "fp2/data/practice_questions.csv": None,
    "data/ichimon_questions.csv": None,
    "data/glossary_terms.csv": None,
    "fp2/data/glossary_terms.csv": None,
    "data/numbers.csv": None,
    "data/mistakes.csv": None,
    "data/comparisons.csv": None,
    "data/guide_articles.csv": None,
    "fp2/data/guide_articles.csv": None,
    "data/past_questions.csv": ("explanation", "explanation_correct", "explanation_choices", "explanation_point"),
    "fp2/data/past_questions.csv": ("explanation", "explanation_correct", "explanation_choices", "explanation_point"),
}
ROW_ID_KEYS = ("question_no", "id", "slug", "term", "title")


def load_params() -> tuple[list[dict], tuple[str, ...], str]:
    spec = importlib.util.spec_from_file_location("law_parameters", PARAMS_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.PARAMS, tuple(mod.COMMON_HISTORY), mod.LAW_BASE_DATE


def iter_texts():
    """(場所, 文字列) を順に返す。"""
    for pattern in SOURCE_GLOBS:
        for path in sorted(ROOT.glob(pattern)):
            for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
                yield f"{path.relative_to(ROOT)}:{no}", line
    for rel, cols in CSV_FILES.items():
        path = ROOT / rel
        if not path.is_file():
            continue
        with path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                rid = next((row[k] for k in ROW_ID_KEYS if row.get(k)), "?")
                if "exam_year" in row and row.get("exam_year"):
                    rid = f"{row['exam_year']}-{rid}"
                for col, val in row.items():
                    if isinstance(val, list):  # 列数が多い行（カンマ入りの値）
                        val = ",".join(v for v in val if v)
                    if not val or (cols and col not in cols):
                        continue
                    yield f"{rel} [{rid}] {col}", val


def find_stale(params, common_history):
    hits = []
    texts = list(iter_texts())
    for p in params:
        history = tuple(common_history) + tuple(p.get("history") or ())
        for pat in p.get("stale") or []:
            rx = re.compile(pat)
            for where, text in texts:
                for m in rx.finditer(text):
                    window = text[max(0, m.start() - CONTEXT): m.end() + CONTEXT]
                    if any(h in window for h in history):
                        continue
                    hits.append((p["id"], where, text[max(0, m.start() - 20): m.end() + 20]))
    return hits, texts


def usage(params, texts):
    out = {}
    for p in params:
        locs = []
        rxs = [re.compile(k) for k in p.get("keywords") or []]
        for where, text in texts:
            if any(rx.search(text) for rx in rxs):
                locs.append(where)
        out[p["id"]] = locs
    return out


def write_report(params, base_date, stale, used, overdue) -> None:
    today = dt.date.today().isoformat()
    lines = [
        "# 法改正で変わる数値の使用箇所（自動生成）",
        "",
        f"生成日：{today}　法令基準日：{base_date}　生成元：`tools/check_law_parameters.py`（一覧の正本は `data/law_parameters.py`）",
        "",
        "改正があったら、該当する項目の「使用箇所」の解説・問題を見直す。手順は `docs/law-update-procedure.md`。",
        "",
        "## 一覧",
        "",
        "| 項目 | 現行の値 | 適用 | 見直し期限 | 使用箇所 |",
        "|---|---|---|---|---|",
    ]
    for p in params:
        flag = "（期限切れ）" if p["id"] in overdue else ""
        lines.append(
            f"| {p['name']} | {p['current']} | {p['since']} | {p['review_by']}{flag} | {len(used[p['id']])} |"
        )
    lines += ["", "## 改正前の値が現行の値として残っている記述", ""]
    if stale:
        for pid, where, snip in stale:
            lines.append(f"- `{pid}` {where}：…{snip}…")
    else:
        lines.append("なし")
    lines += ["", "## 使用箇所（改正時に見直す解説・問題）", ""]
    for p in params:
        locs = used[p["id"]]
        lines.append(f"### {p['name']}（{len(locs)} 件）")
        lines.append("")
        lines.append(f"根拠：{p['source']}　改正前：{p['previous']}")
        lines.append("")
        # ファイル・CSV ごとにまとめる
        groups: dict[str, list[str]] = {}
        for w in locs:
            key = w.split(":")[0].split(" [")[0]
            groups.setdefault(key, []).append(w[len(key):].strip(": ") or w)
        for key, items in sorted(groups.items()):
            shown = "、".join(i.split("] ")[0].lstrip("[") if "] " in i else i for i in items[:30])
            more = f" ほか{len(items) - 30}件" if len(items) > 30 else ""
            lines.append(f"- `{key}`（{len(items)}）：{shown}{more}")
        lines.append("")
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> int:
    params, common_history, base_date = load_params()
    stale, texts = find_stale(params, common_history)
    used = usage(params, texts)
    today = dt.date.today().isoformat()
    overdue = {p["id"] for p in params if p["review_by"] < today}
    if "--check" not in sys.argv[1:]:
        write_report(params, base_date, stale, used, overdue)
        print(f"書き込み: {REPORT.relative_to(ROOT)}")
    for pid, where, snip in stale:
        print(f"NG 改正前の値: [{pid}] {where}：…{snip}…")
    for p in params:
        if p["id"] in overdue:
            print(f"要見直し（期限 {p['review_by']} 切れ）: {p['name']}（data/law_parameters.py）")
    print(f"法改正の数値の検査: 改正前の値 {len(stale)} 件・見直し期限切れ {len(overdue)} 項目（全 {len(params)} 項目）")
    if stale or ("--strict" in sys.argv[1:] and overdue):
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
