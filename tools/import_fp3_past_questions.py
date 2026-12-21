#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FP3級 学科・実技 JSON → fp-master の data/*.csv へ取り込む。

  python3 tools/import_fp3_past_questions.py
  python3 tools/import_fp3_past_questions.py --gakka /path/to/fp3_gakka_past_questions_all.json \\
      --jitsugi /path/to/fp3_jitsugi_past_questions_all.json

過去問 CSV の番号体系（年度ごと）:
  問1〜30  … 学科・三答択（元データ問31〜60）
  問31〜50 … 実技・三答択（元データ問1〜20）

一問一答 CSV:
  学科・正誤式（元データ問1〜30）→ id {year}-05-{seq:02d}
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.fp3_family_trees import source_id_to_diagram_id
from tools.fp_table_parser import normalize_jp_linebreaks
from tools.past_question_text import clean_past_row_fields

DEFAULT_GAKKA = Path.home() / "Desktop/FP3級学科過去問データ/fp3_gakka_past_questions_all.json"
DEFAULT_JITSUGI = Path.home() / "Desktop/FP3級実技過去問データ/fp3_jitsugi_past_questions_all.json"

PAST_CSV = ROOT / "data" / "past_questions.csv"
ICHIMON_CSV = ROOT / "data" / "ichimon_questions.csv"
SOURCE_DIR = ROOT / "data" / "source" / "fp3"
DIAGRAM_MANIFEST = SOURCE_DIR / "diagram_manifest.json"

PAST_COLUMNS = [
    "exam_year",
    "exam_wareki",
    "question_no",
    "type",
    "category",
    "tags",
    "stem",
    "preamble",
    "statement_a",
    "statement_b",
    "statement_c",
    "statement_d",
    "choice_1",
    "choice_2",
    "choice_3",
    "choice_4",
    "correct",
    "is_exempt",
    "is_invalidated",
    "note",
    "explanation",
    "explanation_summary",
    "explanation_correct",
    "explanation_choices",
    "explanation_point",
    "related_links",
    "diagram_id",
]

ICHIMON_COLUMNS = [
    "id",
    "question",
    "answer",
    "explanation",
    "explanation_summary",
    "explanation_correct",
    "explanation_opposite",
    "explanation_point",
    "category",
    "tags",
    "source",
    "note",
]

# 年度の表示。CBT の公表問題は毎年5月に公表される1回分なので「2025年5月公表」と表示する（日本FP協会の表記）。
# site-config.json の pastQuestionNumbering は後ろの（学科・正誤式）（学科・三答択）（実技）で公式の問番号へ読み替える。
WAREKI = {2024: "2024年5月公表", 2025: "2025年5月公表", 2026: "2026年5月公表"}


def norm(s: object) -> str:
    return str(s or "").strip()


def parse_year_from_id(qid: str) -> int:
    m = re.search(r"_(\d{4})\d{2}_", qid)
    if not m:
        raise ValueError(f"year を id から解釈できません: {qid!r}")
    return int(m.group(1))


def split_stem_preamble(prompt: str, materials_text: str) -> tuple[str, str]:
    """設問文と資料（表・図表テキスト）を分離。図表は preamble に載せる。"""
    from tools.fp_table_parser import split_question_and_materials

    prompt = norm(prompt)
    materials = norm(materials_text)
    stem, tail = split_question_and_materials(prompt)
    if tail:
        return stem, tail
    if materials and materials != prompt:
        lead = prompt
        if materials.startswith(prompt[: min(80, len(prompt))]):
            lead = prompt.split("\n\n")[0] if "\n\n" in prompt else ""
        return lead or prompt.split("＜")[0].strip(), materials
    idx = prompt.find("＜")
    if idx > 0 and "が下記のとおり" not in prompt[: idx + 20]:
        return prompt[:idx].strip(), prompt[idx:].strip()
    idx = prompt.find("経過年数")
    if idx > 0:
        return prompt[:idx].strip(), prompt[idx:].strip()
    return prompt, ""


def diagram_note(diagram: dict | None, qid: str) -> str:
    if not diagram:
        return ""
    kind = norm(diagram.get("kind"))
    dtype = norm(diagram.get("type"))
    status = norm(diagram.get("status"))
    parts = [f"source_id={qid}"]
    if dtype:
        parts.append(f"diagram_type={dtype}")
    if kind:
        parts.append(f"diagram_kind={kind}")
    if status:
        parts.append(f"diagram_status={status}")
    if dtype == "needs_svg":
        parts.append("html_reproduction=planned")
    return "; ".join(parts)


def iter_questions(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out: list[dict] = []
    for qset in data.get("questionSets") or []:
        for q in qset.get("questions") or []:
            out.append(q)
    return out


def gakka_to_ichimon_row(q: dict) -> dict:
    year = parse_year_from_id(q["id"])
    qno = int(q["questionNo"])
    if qno > 30:
        raise ValueError(f"一問一答対象外の問番: {q['id']}")
    published = norm(q.get("published"))
    return {
        "id": f"{year}-05-{qno:02d}",
        # PDF由来の行の途中の改行（「毎\n年」など）を結合する。残すとページの説明文・抜粋に空白が入る
        "question": normalize_jp_linebreaks(norm(q.get("prompt"))),
        "answer": norm(q.get("answer")),
        "explanation": norm(q.get("explanation")),
        "explanation_summary": "",
        "explanation_correct": "",
        "explanation_opposite": "",
        "explanation_point": "",
        "category": norm(q.get("category")),
        "tags": "FP3級;学科;正誤式",
        "source": published or f"FP3級学科 {year}",
        "note": q["id"],
    }


def mc_to_past_row(
    q: dict,
    *,
    exam_kind: str,
    question_no: int,
    wareki_suffix: str,
) -> dict:
    year = parse_year_from_id(q["id"])
    choices = q.get("choices") or []
    stem, preamble = split_stem_preamble(norm(q.get("prompt")), norm(q.get("materialsText")))
    diagram = q.get("diagram") or {}
    diagram_id = ""
    if diagram.get("type") in {"html_table", "needs_svg"}:
        diagram_id = source_id_to_diagram_id(q["id"])
        from tools.fp_table_parser import (
            preamble_is_materials,
            strip_embedded_materials_from_stem,
        )

        stem = strip_embedded_materials_from_stem(stem)
        if preamble:
            if preamble_is_materials(preamble):
                # 「なお、下記＜資料＞の…」のように文中にも「＜」が現れるため、
                # 行頭の「＜資料」見出しで切る（文中で切ると解答条件が消える）。
                m_mat = re.search(r"(?:^|\n)\s*＜", preamble)
                idx = m_mat.start() if m_mat else -1
                if idx > 0:
                    stem = norm(stem) + "\n\n" + preamble[:idx].strip()
            else:
                stem = norm(stem) + "\n\n" + preamble
            preamble = ""
    row = {col: "" for col in PAST_COLUMNS}
    row.update(
        {
            "exam_year": str(year),
            "exam_wareki": f"{WAREKI.get(year, str(year) + '年')}{wareki_suffix}",
            "question_no": str(question_no),
            "type": "single",
            "category": norm(q.get("category")),
            "tags": f"FP3級;{exam_kind};三答択",
            "stem": stem,
            "preamble": preamble,
            "correct": norm(q.get("answer")),
            "is_exempt": "FALSE",
            "is_invalidated": "FALSE",
            "note": diagram_note(diagram, q["id"]),
            "diagram_id": diagram_id,
            "explanation": norm(q.get("explanation")),
        }
    )
    for i, ch in enumerate(choices[:4], start=1):
        row[f"choice_{i}"] = norm(ch.get("text"))
    # FP2級の取り込みと同じく、PDF由来の行の途中の改行を結合する（tools/past_question_text.py）
    return clean_past_row_fields(row)


def build_diagram_manifest(jitsugi: list[dict]) -> list[dict]:
    manifest: list[dict] = []
    for q in jitsugi:
        diagram = q.get("diagram")
        if not diagram:
            continue
        manifest.append(
            {
                "questionId": q["id"],
                "type": diagram.get("type"),
                "kind": diagram.get("kind"),
                "status": diagram.get("status"),
                "htmlReproduction": "planned",
            }
        )
    return manifest


# 既存 CSV で人手により検証・修正した列。再取り込みで JSON の値に戻さない。
# （問題文は資料混入の除去・解答条件の復元、解説は正誤検証済みの書き直し、
#   diagram_id は学科の親族関係図など JSON に無い図表を含む）
PAST_REVIEWED_FIELDS = (
    "stem",
    "preamble",
    "explanation",
    "explanation_summary",
    "explanation_correct",
    "explanation_choices",
    "explanation_point",
    "related_links",
    "diagram_id",
)
ICHIMON_REVIEWED_FIELDS = (
    "question",
    "explanation",
    "explanation_summary",
    "explanation_correct",
    "explanation_opposite",
    "explanation_point",
)


def keep_reviewed_fields(path: Path, rows: list[dict], key_cols: tuple[str, ...], fields: tuple[str, ...]) -> None:
    """既存 CSV に値がある列は既存値を優先する（正解 correct / answer は JSON の値のまま）。"""
    if not path.is_file():
        return
    with path.open(encoding="utf-8-sig", newline="") as f:
        existing = {tuple(r.get(k, "") for k in key_cols): r for r in csv.DictReader(f)}
    for row in rows:
        old = existing.get(tuple(row.get(k, "") for k in key_cols))
        if not old:
            continue
        for col in fields:
            if norm(old.get(col)):
                row[col] = old[col]


def write_csv(path: Path, columns: list[str], rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, lineterminator="\n", extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def main() -> int:
    parser = argparse.ArgumentParser(description="FP3級 JSON → past/ichimon CSV")
    parser.add_argument("--gakka", type=Path, default=DEFAULT_GAKKA)
    parser.add_argument("--jitsugi", type=Path, default=DEFAULT_JITSUGI)
    parser.add_argument("--no-copy-source", action="store_true")
    parser.add_argument(
        "--overwrite-reviewed",
        action="store_true",
        help="既存 CSV の問題文・解説・図表IDを JSON の値で上書きする（通常は指定しない）",
    )
    args = parser.parse_args()

    if not args.gakka.is_file():
        print(f"ERROR: 学科 JSON が見つかりません: {args.gakka}", file=sys.stderr)
        return 1
    if not args.jitsugi.is_file():
        print(f"ERROR: 実技 JSON が見つかりません: {args.jitsugi}", file=sys.stderr)
        return 1

    gakka = iter_questions(args.gakka)
    jitsugi = iter_questions(args.jitsugi)

    ichimon_rows: list[dict] = []
    past_rows: list[dict] = []

    for q in gakka:
        qtype = norm(q.get("questionType"))
        if qtype == "true_false":
            ichimon_rows.append(gakka_to_ichimon_row(q))
        elif qtype == "multiple_choice_3":
            src_no = int(q["questionNo"])
            past_rows.append(
                mc_to_past_row(
                    q,
                    exam_kind="学科",
                    question_no=src_no - 30,
                    wareki_suffix="（学科・三答択）",
                )
            )
        else:
            raise ValueError(f"未対応の学科 questionType: {qtype!r} ({q['id']})")

    for q in jitsugi:
        if norm(q.get("questionType")) != "multiple_choice_3":
            raise ValueError(f"未対応の実技 questionType: {q.get('questionType')!r}")
        src_no = int(q["questionNo"])
        past_rows.append(
            mc_to_past_row(
                q,
                exam_kind="実技",
                question_no=src_no + 30,
                wareki_suffix="（実技）",
            )
        )

    ichimon_rows.sort(key=lambda r: r["id"])
    past_rows.sort(key=lambda r: (int(r["exam_year"]), int(r["question_no"])))

    if not args.overwrite_reviewed:
        keep_reviewed_fields(PAST_CSV, past_rows, ("exam_year", "question_no"), PAST_REVIEWED_FIELDS)
        keep_reviewed_fields(ICHIMON_CSV, ichimon_rows, ("id",), ICHIMON_REVIEWED_FIELDS)

    write_csv(ICHIMON_CSV, ICHIMON_COLUMNS, ichimon_rows)
    write_csv(PAST_CSV, PAST_COLUMNS, past_rows)

    if not args.no_copy_source:
        SOURCE_DIR.mkdir(parents=True, exist_ok=True)
        shutil.copy2(args.gakka, SOURCE_DIR / "fp3_gakka_past_questions_all.json")
        shutil.copy2(args.jitsugi, SOURCE_DIR / "fp3_jitsugi_past_questions_all.json")
        manifest = build_diagram_manifest(jitsugi)
        DIAGRAM_MANIFEST.write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    print(f"ichimon_questions.csv: {len(ichimon_rows)} 行")
    print(f"past_questions.csv: {len(past_rows)} 行（学科三答択 {len([q for q in gakka if q.get('questionType')=='multiple_choice_3'])} + 実技 {len(jitsugi)}）")
    print(f"source: {SOURCE_DIR}")
    print("次: python3 tools/build_all.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
