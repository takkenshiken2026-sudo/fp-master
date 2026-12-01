#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FP3級 過去問・一問一答の検証済み解説を CSV に反映する。

  python3 tools/apply_fp3_reviewed_explanations.py
  python3 tools/apply_fp3_reviewed_explanations.py --check   # CSV が正本と一致するか確認のみ

正本:
  data/fp3_past_explanations/y2024.py 〜 y2026.py   … 過去問（三答択）
  data/fp3_past_explanations/ichimon_y2024.py 〜     … 一問一答（正誤式）

各ファイルの EXPL 辞書から次の列を書き込む。
  過去問   : explanation（アプリ表示用の全文）/ explanation_correct /
             explanation_choices / explanation_point
  一問一答 : explanation / explanation_correct / explanation_opposite /
             explanation_point

正解（correct / answer）列は変更しない。解説の正解番号と CSV の正解が
食い違う場合はエラーで止める。
"""

from __future__ import annotations

import csv
import importlib.util
import re
import sys

sys.dont_write_bytecode = True  # data/ 配下に __pycache__ を作らない
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT / "data" / "fp3_past_explanations"
PAST_CSV = ROOT / "data" / "past_questions.csv"
ICHIMON_CSV = ROOT / "data" / "ichimon_questions.csv"


def _load(path: Path) -> dict:
    spec = importlib.util.spec_from_file_location(path.stem, path)
    mod = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    spec.loader.exec_module(mod)
    return mod.EXPL


def _check_text(where: str, text: str) -> None:
    if ";" in text:
        raise ValueError(f"{where}: 半角セミコロンは選択肢区切りと衝突するため使用不可")
    if not text.strip():
        raise ValueError(f"{where}: 空の解説")


def compose_past_explanation(correct: int, d: dict) -> str:
    parts = [f"正解は{correct}です。", "【正解の理由】\n" + d["c"].strip()]
    wrong = [f"（{n}）{t.strip()}" for n, t in sorted(d["w"].items())]
    if wrong:
        parts.append("【ほかの選択肢】\n" + "\n".join(wrong))
    parts.append("【覚え方・注意点】\n" + d["p"].strip())
    return "\n\n".join(parts)


def compose_ichimon_explanation(answer: str, d: dict) -> str:
    return "\n\n".join(
        [
            f"正解は{answer}です。",
            "【正解の理由】\n" + d["c"].strip(),
            "【間違えやすいポイント】\n" + d["o"].strip(),
            "【覚え方・注意点】\n" + d["p"].strip(),
        ]
    )


def _read(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


def _write(path: Path, cols: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def _diff_ids(before: list[dict], after: list[dict], key) -> list[str]:
    return [key(a) for b, a in zip(before, after) if b != a]


def merge_past_explanations(rows: list[dict], src_dir: Path, *, label: str = "") -> int:
    """src_dir/y20XX.py の EXPL を past_questions の行（exam_year・question_no で照合）へ反映する。

    FP3級（data/fp3_past_explanations/）と FP2級（data/fp2_past_explanations/）で共用。
    正解（correct）は変更せず、解説の構成が正解と矛盾する場合はエラーにする。
    """
    by_key = {(r["exam_year"], r["question_no"]): r for r in rows}
    n = 0
    for path in sorted(src_dir.glob("y20*.py")):
        year = re.search(r"y(\d{4})", path.stem).group(1)
        for qno, d in _load(path).items():
            tag = f"{label}{year}-{qno}"
            row = by_key.get((year, str(qno)))
            if row is None:
                raise KeyError(f"{tag}: past_questions.csv に該当行がありません")
            if not str(row.get("correct") or "").strip():
                raise ValueError(f"{tag}: 正解が未収録の問には解説を入れられません")
            correct = int(row["correct"])
            if correct in d["w"]:
                raise ValueError(f"{tag}: 正解肢 {correct} に「ほかの選択肢」の解説が入っています")
            n_opts = sum(1 for i in range(1, 5) if row.get(f"choice_{i}"))
            expected = {i for i in range(1, n_opts + 1) if i != correct}
            if set(d["w"]) != expected:
                raise ValueError(f"{tag}: 誤答肢の解説が不足/過剰 {sorted(d['w'])} != {sorted(expected)}")
            for key in ("c", "p"):
                _check_text(f"{tag}.{key}", d[key])
            for k, t in d["w"].items():
                _check_text(f"{tag}.w{k}", t)
            row["explanation"] = compose_past_explanation(correct, d)
            row["explanation_summary"] = ""
            row["explanation_correct"] = d["c"].strip()
            row["explanation_choices"] = ";".join(f"{k}:{t.strip()}" for k, t in sorted(d["w"].items()))
            row["explanation_point"] = d["p"].strip()
            n += 1
    return n


def apply_past(*, check: bool = False) -> tuple[int, list[str]]:
    cols, rows = _read(PAST_CSV)
    before = [dict(r) for r in rows]
    n = merge_past_explanations(rows, SRC_DIR)
    changed = _diff_ids(before, rows, lambda r: f"{r['exam_year']}年 第{r['question_no']}問")
    if not check:
        _write(PAST_CSV, cols, rows)
    return n, changed


def apply_ichimon(*, check: bool = False) -> tuple[int, list[str]]:
    cols, rows = _read(ICHIMON_CSV)
    before = [dict(r) for r in rows]
    by_id = {r["id"]: r for r in rows}
    n = 0
    for path in sorted(SRC_DIR.glob("ichimon_y20*.py")):
        year = re.search(r"y(\d{4})", path.stem).group(1)
        for qno, d in _load(path).items():
            rid = f"{year}-05-{int(qno):02d}"
            row = by_id.get(rid)
            if row is None:
                raise KeyError(f"{rid}: ichimon_questions.csv に該当行がありません")
            if d.get("a") and d["a"] != row["answer"]:
                raise ValueError(f"{rid}: 解説の正解 {d['a']} と CSV の正解 {row['answer']} が不一致")
            for key in ("c", "o", "p"):
                _check_text(f"{rid}.{key}", d[key])
            row["explanation"] = compose_ichimon_explanation(row["answer"], d)
            row["explanation_summary"] = ""
            row["explanation_correct"] = d["c"].strip()
            row["explanation_opposite"] = d["o"].strip()
            row["explanation_point"] = d["p"].strip()
            n += 1
    changed = _diff_ids(before, rows, lambda r: f"一問一答 {r['id']}")
    if not check:
        _write(ICHIMON_CSV, cols, rows)
    return n, changed


def main() -> int:
    check = "--check" in sys.argv[1:]
    n_past, ch_past = apply_past(check=check)
    n_ichi, ch_ichi = apply_ichimon(check=check)
    if check:
        changed = ch_past + ch_ichi
        if changed:
            print("CSV が正本と異なります（python3 tools/apply_fp3_reviewed_explanations.py で反映）: " + "、".join(changed[:20]))
            return 1
        print(f"一致: 過去問 {n_past} 問・一問一答 {n_ichi} 問")
        return 0
    print(f"past_questions.csv: {n_past} 問を反映（うち変更 {len(ch_past)} 問）")
    print(f"ichimon_questions.csv: {n_ichi} 問を反映（うち変更 {len(ch_ichi)} 問）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
