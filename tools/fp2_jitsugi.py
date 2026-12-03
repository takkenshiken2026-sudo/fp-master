#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FP2級 実技（資産設計提案業務）の正本（data/fp2_jitsugi/y20XX.py）を past_questions.csv の行へ反映する。

  python3 tools/fp2_jitsugi.py --check   # CSV が正本と一致しているか確認（不一致なら終了コード1）

取り込み（tools/import_fp2_past_questions.py）から apply_jitsugi() が呼ばれる。
問題 PDF からの自動抽出では表が崩れ、○×の記述に設問文が混ざるなどして読めなかったため、
問題文・選択肢・記述・公式の正解・解説をすべて正本で管理する。資料（表・図）は
tools/extract_fp2_jitsugi_figures.py で PDF から切り出した画像を表示する。
"""

from __future__ import annotations

import csv
import importlib.util
import sys
from pathlib import Path

sys.dont_write_bytecode = True  # data/fp2_jitsugi/ に __pycache__ を作らない
ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "data" / "fp2_jitsugi"
PAST_CSV = ROOT / "fp2" / "data" / "past_questions.csv"
QUESTION_OFFSET = 60  # 実技の問1 → past_questions.csv の問61
STATEMENT_KEYS = ("statement_a", "statement_b", "statement_c", "statement_d")


def category_for(qno: int) -> str:
    """実技の分野。公表問題は問番の範囲で分野が決まっている（取り込み元 JSON の分野はずれていた）。"""
    if qno <= 2:
        return "ライフプランニングと資金計画"
    if qno <= 7:
        return "金融資産運用"
    if qno <= 12:
        return "不動産"
    if qno <= 17:
        return "リスク管理"
    if qno <= 22:
        return "タックスプランニング"
    if qno <= 27:
        return "相続・事業承継"
    return "ライフプランニングと資金計画"


def diagram_id(year: int, qno: int) -> str:
    return f"fp2-jitsugi-{year}05-q{qno:03d}"


def load_year(year: int) -> dict[int, dict]:
    path = SRC_DIR / f"y{year}.py"
    spec = importlib.util.spec_from_file_location(f"fp2_jitsugi_y{year}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.Q


def years() -> list[int]:
    return sorted(int(p.stem[1:]) for p in SRC_DIR.glob("y20*.py"))


def question_type(d: dict) -> str:
    if d.get("choices"):
        return "single"
    if d.get("stmts"):
        return "truefalse"
    return "open"


def _check(where: str, text: str) -> str:
    text = (text or "").strip()
    if not text:
        raise ValueError(f"{where}: 空です")
    if ";" in text:
        raise ValueError(f"{where}: 半角セミコロンは区切り文字と衝突するため使用不可")
    return text


def compose_explanation(answer: str, d: dict) -> str:
    parts = [f"正解は{answer}です。", "【正解の理由】\n" + d["c"].strip()]
    wrong = [f"（{n}）{t.strip()}" for n, t in sorted((d.get("w") or {}).items())]
    if wrong:
        parts.append("【ほかの選択肢】\n" + "\n".join(wrong))
    parts.append("【覚え方・注意点】\n" + d["p"].strip())
    return "\n\n".join(parts)


def row_fields(year: int, qno: int, d: dict) -> dict[str, str]:
    tag = f"FP2級実技 {year}-問{qno}"
    typ = question_type(d)
    fields: dict[str, str] = {
        "type": typ,
        "category": d.get("category") or category_for(qno),
        "stem": _check(f"{tag}.stem", d["stem"]),
        "preamble": (d.get("body") or "").strip(),
        "diagram_id": diagram_id(year, qno) if d.get("fig") else "",
        "is_invalidated": "FALSE",
        "explanation_summary": "",
        "explanation_correct": _check(f"{tag}.c", d["c"]),
        "explanation_point": _check(f"{tag}.p", d["p"]),
    }
    for i in range(1, 9):
        fields[f"choice_{i}"] = ""
    for key in STATEMENT_KEYS:
        fields[key] = ""
    w = d.get("w") or {}
    if typ == "single":
        choices = d["choices"]
        if len(choices) != 4:
            raise ValueError(f"{tag}: 選択肢は4つ必要です")
        correct = int(d["answer"])
        expected = {i for i in range(1, 5) if i != correct}
        if set(w) != expected:
            raise ValueError(f"{tag}: 誤答肢の解説が不足/過剰 {sorted(w)} != {sorted(expected)}")
        for i, ch in enumerate(choices, start=1):
            fields[f"choice_{i}"] = _check(f"{tag}.choice_{i}", ch)
        fields["correct"] = str(correct)
        fields["tags"] = "FP2級;実技;四答択"
        fields["explanation_choices"] = ";".join(
            f"{k}:{_check(f'{tag}.w{k}', t)}" for k, t in sorted(w.items())
        )
        fields["explanation"] = compose_explanation(str(correct), d)
    else:
        if w:
            raise ValueError(f"{tag}: 記述・○×の問に「ほかの選択肢」は入れられません")
        answer = _check(f"{tag}.answer", str(d["answer"]))
        fields["correct"] = answer
        fields["explanation_choices"] = ""
        fields["explanation"] = compose_explanation(answer, d)
        if typ == "truefalse":
            stmts = d["stmts"]
            if not 2 <= len(stmts) <= 4:
                raise ValueError(f"{tag}: ○×の記述は2〜4個です")
            for key, text in zip(STATEMENT_KEYS, stmts):
                fields[key] = _check(f"{tag}.{key}", text)
            fields["tags"] = "FP2級;実技;○×"
        else:
            fields["tags"] = "FP2級;実技;記述"
    return fields


def apply_jitsugi(rows: list[dict]) -> int:
    """past_questions.csv の実技行（問61〜100）を正本で上書きする。反映した問数を返す。"""
    by_key = {(str(r.get("exam_year")), str(r.get("question_no"))): r for r in rows}
    n = 0
    for year in years():
        for qno, d in sorted(load_year(year).items()):
            row = by_key.get((str(year), str(qno + QUESTION_OFFSET)))
            if row is None:
                raise KeyError(f"FP2級実技 {year}-問{qno}: past_questions.csv に問{qno + QUESTION_OFFSET}の行がありません")
            row.update(row_fields(year, qno, d))
            n += 1
    return n


def check() -> list[str]:
    with PAST_CSV.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    expected = [dict(r) for r in rows]
    apply_jitsugi(expected)
    diffs = []
    for before, after in zip(rows, expected):
        for k, v in after.items():
            if (before.get(k) or "") != (v or ""):
                diffs.append(f"{before['exam_year']}-問{before['question_no']}: {k}")
                break
    return diffs


def main() -> int:
    if "--check" in sys.argv[1:]:
        diffs = check()
        if diffs:
            print("FP2級実技: CSV が正本（data/fp2_jitsugi/）と一致しません:")
            for d in diffs[:20]:
                print("  -", d)
            return 1
        print("FP2級実技: CSV は正本と一致しています")
        return 0
    print(__doc__)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
