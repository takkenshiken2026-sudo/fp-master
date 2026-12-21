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

あわせて、学科の正誤式（一問一答 CSV の公表問題 {年}-05-01〜30）を過去問 CSV の
問51〜80 として書き出す（sync_truefalse_past）。正誤式も本番の公表問題なので、
過去問として年度ごとに「学科60問＋実技20問」をそろえて検索に載せるため。
公式の問番号（学科 問1〜30）への読み替えは site-config.json の pastQuestionNumbering。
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
    return n, changed, rows


# 正誤式（学科 問1〜30）を置く過去問 CSV の問番号の起点（問51〜80）。既存の問1〜50 の URL は変えない。
TRUEFALSE_QNO_OFFSET = 50
TRUEFALSE_WAREKI_SUFFIX = "（学科・正誤式）"
# 本番の解答は「正しい・適切なものは①、誤り・不適切なものは②」。選択肢の番号をそれに合わせる。
TRUEFALSE_CHOICES = {"○": (1, "○（正しい・適切）"), "×": (2, "×（誤り・不適切）")}


def truefalse_past_row(irow: dict, cols: list[str]) -> dict:
    """一問一答（正誤式）の行 → 過去問 CSV の行（2択の single）。"""
    m = re.match(r"^(\d{4})-05-(\d{2})$", irow["id"])
    if not m:
        raise ValueError(f"{irow['id']}: 正誤式の id の形式が想定外です")
    year, no = m.group(1), int(m.group(2))
    answer = irow["answer"].strip()
    if answer not in TRUEFALSE_CHOICES:
        raise ValueError(f"{irow['id']}: 正解が ○／× ではありません: {answer!r}")
    correct, _ = TRUEFALSE_CHOICES[answer]
    wrong_no = 2 if correct == 1 else 1
    published = re.sub(r"分$", "", irow.get("source", "").strip()) or f"{year}年5月公表"
    d = {"c": irow["explanation_correct"], "w": {wrong_no: irow["explanation_opposite"]}, "p": irow["explanation_point"]}
    for key in ("c", "p"):
        _check_text(f"{irow['id']}.{key}", d[key])
    _check_text(f"{irow['id']}.w", d["w"][wrong_no])
    row = {c: "" for c in cols}
    row.update(
        {
            "exam_year": year,
            "exam_wareki": f"{published}{TRUEFALSE_WAREKI_SUFFIX}",
            "question_no": str(TRUEFALSE_QNO_OFFSET + no),
            "type": "single",
            "category": irow["category"],
            "tags": "FP3級;学科;正誤式",
            "stem": irow["question"],
            "choice_1": TRUEFALSE_CHOICES["○"][1],
            "choice_2": TRUEFALSE_CHOICES["×"][1],
            "correct": str(correct),
            "is_exempt": "FALSE",
            "is_invalidated": "FALSE",
            "note": irow.get("note", ""),
            # アプリの解説は一問一答と同じ構成（正解の理由・間違えやすいポイント・覚え方）。
            # 静的ページの「ほかの選択肢」欄は fp_seo_enhance.py が「間違えやすいポイント」に直す。
            "explanation": compose_ichimon_explanation(answer, d | {"o": d["w"][wrong_no]}).replace(
                f"正解は{answer}です。", f"正解は{correct}（{answer}）です。", 1
            ),
            "explanation_correct": d["c"].strip(),
            "explanation_choices": f"{wrong_no}:{d['w'][wrong_no].strip()}",
            "explanation_point": d["p"].strip(),
        }
    )
    return row


def sync_truefalse_past(ichimon_rows: list[dict], *, check: bool = False) -> tuple[int, list[str]]:
    cols, rows = _read(PAST_CSV)
    before = {(r["exam_year"], r["question_no"]): r for r in rows}
    kept = [r for r in rows if TRUEFALSE_WAREKI_SUFFIX not in r.get("exam_wareki", "")]
    new_rows = [truefalse_past_row(r, cols) for r in ichimon_rows if re.match(r"^\d{4}-05-\d{2}$", r["id"])]
    clash = {(r["exam_year"], r["question_no"]) for r in kept} & {(r["exam_year"], r["question_no"]) for r in new_rows}
    if clash:
        raise ValueError(f"正誤式の問番号が既存の過去問と重なります: {sorted(clash)[:5]}")
    merged = sorted(kept + new_rows, key=lambda r: (int(r["exam_year"]), int(r["question_no"])))
    changed = [
        f"{r['exam_year']}年 正誤式 問{int(r['question_no']) - TRUEFALSE_QNO_OFFSET}"
        for r in new_rows
        if before.get((r["exam_year"], r["question_no"])) != r
    ]
    if len(merged) != len(rows):
        changed.append(f"過去問 CSV の行数 {len(rows)} → {len(merged)}")
    if not check:
        _write(PAST_CSV, cols, merged)
    return len(new_rows), changed


def main() -> int:
    check = "--check" in sys.argv[1:]
    n_past, ch_past = apply_past(check=check)
    n_ichi, ch_ichi, ichimon_rows = apply_ichimon(check=check)
    n_tf, ch_tf = sync_truefalse_past(ichimon_rows, check=check)
    if check:
        changed = ch_past + ch_ichi + ch_tf
        if changed:
            print("CSV が正本と異なります（python3 tools/apply_fp3_reviewed_explanations.py で反映）: " + "、".join(changed[:20]))
            return 1
        print(f"一致: 過去問 {n_past} 問・一問一答 {n_ichi} 問・過去問（正誤式）{n_tf} 問")
        return 0
    print(f"past_questions.csv: {n_past} 問を反映（うち変更 {len(ch_past)} 問）")
    print(f"ichimon_questions.csv: {n_ichi} 問を反映（うち変更 {len(ch_ichi)} 問）")
    print(f"past_questions.csv: 正誤式 {n_tf} 問を過去問（問{TRUEFALSE_QNO_OFFSET + 1}〜）として反映（うち変更 {len(ch_tf)} 件）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
