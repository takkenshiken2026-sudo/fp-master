#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""data/past_questions.csv と data/practice_questions.csv（任意）→ exam-site-data-past.js（CSV_IMPORTED_*）。"""

from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from tools.correct_answer_format import collect_choice_texts, is_valid_correct, parse_correct_js_index
from tools.past_question_subject import is_pending_past_answer
from tools.site_config import category_to_field_map, extended_correct_answers, resolve_site_root

ROOT = resolve_site_root()

DATA_CSV = ROOT / "data" / "past_questions.csv"
PRACTICE_CSV = ROOT / "data" / "practice_questions.csv"
OUT_JS = ROOT / "exam-site-data-past.js"
OUT_PRACTICE_JS = ROOT / "exam-site-data-practice.js"

# 実践演習プール（index.html の isCsvPracticePoolQuestion / applyCsvImportedQuestions と対応）
PRACTICE_POOL_YEAR = "orig"
PRACTICE_ID_BASE = 900_000

LABELS = [("ア", "statement_a"), ("イ", "statement_b"), ("ウ", "statement_c"), ("エ", "statement_d")]

# site-config.json の fields[].aliases / name に対応
CATEGORY_TO_FIELD: dict[str, str] = category_to_field_map()


def norm(s: str | None) -> str:
    return (s or "").strip()


def build_plain_text(row: dict) -> str:
    parts: list[str] = []
    stem = norm(row.get("stem"))
    preamble = norm(row.get("preamble"))
    if stem:
        parts.append(stem)
    if preamble:
        parts.append(preamble)
    for lab, key in LABELS:
        t = norm(row.get(key))
        if t:
            parts.append(f"{lab}　{t}")
    return "\n\n".join(parts) if parts else "（問題文なし）"


def parse_correct(raw: str, *, max_choice: int) -> int | None:
    return parse_correct_js_index(
        raw, extended=extended_correct_answers(), max_choice=max_choice
    )


def past_subject(row: dict) -> str:
    """学科・実技の区分（アプリは q.subject を優先し、無いと問番号 31 以上を実技とみなす）。"""
    label = f"{norm(row.get('exam_wareki'))};{norm(row.get('tags'))}"
    return "jitsugi" if "実技" in label else "gakka"


def row_to_obj(row: dict, line_no: int) -> dict | None:
    if norm(row.get("is_invalidated", "")).upper() == "TRUE":
        return None
    if is_pending_past_answer(row):
        return None
    year = int(row["exam_year"])
    qno = int(row["question_no"])
    cat = norm(row.get("category"))
    field = CATEGORY_TO_FIELD.get(cat)
    if not field:
        raise ValueError(f"line {line_no}: 未対応の category={cat!r}")

    qtype = norm(row.get("type"))
    opts = collect_choice_texts(row)
    if qtype in ("open", "truefalse"):
        min_choices = 0
    else:
        min_choices = 2 if extended_correct_answers() else 4
    if len(opts) < min_choices:
        raise ValueError(f"line {line_no}: 選択肢欠け year={year} no={qno}")
    max_choice = len(opts) or 4

    inv = norm(row.get("is_invalidated", "")).upper() == "TRUE"
    cor_raw = norm(row.get("correct"))
    if qtype in ("open", "truefalse"):
        # 記述式・○×式（FP2級実技）：アプリは入力欄で解答し、正誤を判定する（q.input）
        return input_row_to_obj(row, line_no, year, qno, field, qtype, cor_raw)
    cor = parse_correct(cor_raw, max_choice=max_choice)
    if cor is None and not inv:
        if extended_correct_answers() and is_valid_correct(cor_raw, max_choice=max_choice):
            return None
        raise ValueError(f"line {line_no}: 正答なし year={year} no={qno}")

    text = build_plain_text(row)
    exp = norm(row.get("explanation")) or "（解説は未入力です。）"

    qid = year * 100 + qno
    obj: dict = {
        "id": qid,
        "year": year,
        "num": qno,
        "field": field,
        "text": text,
        "opts": opts,
        "ans": 0 if cor is None else cor,
        "exp": exp,
        "subject": past_subject(row),
    }
    # 問題資料（表・親族関係図・土地図）。アプリ側は q.materialsHtml を問題文の下に表示する。
    from tools.build_past_question_pages import build_materials_html

    materials_html = build_materials_html(row)
    if materials_html:
        obj["materialsHtml"] = materials_html
    return obj


INPUT_PART_RE = re.compile(r"（([ア-エ])）\s*([^（]+)")


def parse_input_answer(qtype: str, answer: str, line_no: int) -> dict:
    """公式の正解の文字列を、アプリの入力欄と判定用の形に分解する。

    ○×式：「（ア）○　（イ）×」→ {"kind": "tf", "items": [{"label": "ア", "answer": "○"}, ...]}
    記述式：「879,240円」「（ア）7.87　（イ）5.29」
        → {"kind": "open", "parts": [{"label": "ア", "answer": "7.87", "unit": ""}, ...]}
    """
    import unicodedata

    parts = INPUT_PART_RE.findall(answer)
    if qtype == "truefalse":
        items = [{"label": lab, "answer": val.strip()} for lab, val in parts]
        if not items or any(i["answer"] not in ("○", "×") for i in items):
            raise ValueError(f"line {line_no}: ○×の正解を読み取れません: {answer!r}")
        return {"kind": "tf", "items": items}
    raw_parts = parts or [("", answer)]
    out = []
    for lab, val in raw_parts:
        val = val.strip()
        m = re.match(r"^([0-9０-９,，.．]+)\s*(.*)$", val)
        if not m:
            raise ValueError(f"line {line_no}: 記述式の正解を読み取れません: {answer!r}")
        num = unicodedata.normalize("NFKC", m.group(1)).replace(",", "")
        out.append({"label": lab, "answer": num, "unit": m.group(2).strip()})
    return {"kind": "open", "parts": out}


def input_row_to_obj(row: dict, line_no: int, year: int, qno: int, field: str, qtype: str, answer: str) -> dict:
    from tools.build_past_question_pages import build_materials_html, materials_after_stem

    if not answer:
        raise ValueError(f"line {line_no}: 正答なし year={year} no={qno}")
    after = materials_after_stem(row)
    text = norm(row.get("stem")) if after else build_plain_text(row)
    obj: dict = {
        "id": year * 100 + qno,
        "year": year,
        "num": qno,
        "field": field,
        "text": text,
        # opts・ans は既存の集計（u.answers[id].ans === q.ans）と互換にするための形式上の値。
        # 正解なら 0、不正解なら -1 を記録する。opts[0] は公式の正解（一覧などで表示される）。
        "opts": [answer],
        "ans": 0,
        "exp": norm(row.get("explanation")) or "（解説は未入力です。）",
        "input": parse_input_answer(qtype, answer, line_no),
        "subject": past_subject(row),
    }
    if after:
        rest = build_plain_text({**row, "stem": ""})
        if rest and rest != "（問題文なし）":
            obj["textAfter"] = rest
    materials_html = build_materials_html(row)
    if materials_html:
        obj["materialsHtml"] = materials_html
    return obj


def level_from_tags(tags: str) -> int:
    m = re.search(r"level(\d)", norm(tags))
    if m:
        lv = int(m.group(1))
        if lv in (1, 2, 3):
            return lv
    return 1


def practice_row_to_obj(row: dict, line_no: int) -> dict | None:
    """実践演習 CSV（exam_year なし）。year は常に PRACTICE_POOL_YEAR。"""
    if norm(row.get("is_invalidated", "")).upper() == "TRUE":
        return None
    qno = int(row["question_no"])
    cat = norm(row.get("category"))
    field = CATEGORY_TO_FIELD.get(cat)
    if not field:
        raise ValueError(f"practice_questions.csv line {line_no}: 未対応の category={cat!r}")

    opts = collect_choice_texts(row)
    min_choices = 2 if extended_correct_answers() else 4
    if len(opts) < min_choices:
        raise ValueError(f"practice_questions.csv line {line_no}: 選択肢欠け no={qno}")
    max_choice = len(opts)

    cor_raw = norm(row.get("correct"))
    cor = parse_correct(cor_raw, max_choice=max_choice)
    if cor is None:
        if extended_correct_answers() and is_valid_correct(cor_raw, max_choice=max_choice):
            return None
        raise ValueError(f"practice_questions.csv line {line_no}: 正答なし no={qno}")

    text = build_plain_text(row)
    exp = norm(row.get("explanation")) or "（解説は未入力です。）"
    qid = PRACTICE_ID_BASE + qno
    obj = {
        "id": qid,
        "year": PRACTICE_POOL_YEAR,
        "num": qno,
        "field": field,
        "text": text,
        "opts": opts,
        "ans": 0 if cor is None else cor,
        "exp": exp,
        "level": level_from_tags(row.get("tags", "")),
        "publicPath": f"q/practice/p{qno:03d}/index.html",
    }
    # 実技の「下記＜資料＞」（表・親族関係図・土地図）。過去問と同じくアプリは q.materialsHtml を表示する。
    from tools.build_past_question_pages import build_materials_html

    materials_html = build_materials_html(row)
    if materials_html:
        obj["materialsHtml"] = materials_html
    return obj


def load_practice_questions() -> list[dict]:
    if not PRACTICE_CSV.is_file():
        return []
    with PRACTICE_CSV.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    out: list[dict] = []
    for i, row in enumerate(rows, start=2):
        o = practice_row_to_obj(row, i)
        if o is None:
            continue
        out.append(o)
    return out


def write_practice_js(practice_objs: list[dict]) -> None:
    """index.html の実践演習 UI 用データを出力する。"""
    by_level: dict[int, list[dict]] = {1: [], 2: [], 3: []}
    for obj in practice_objs:
        q = dict(obj)
        lv = int(q.pop("level", 1))
        if lv not in by_level:
            lv = 1
        by_level[lv].append(q)
    lines = [
        "/* AUTO-GENERATED by tools/csv_to_exam_site_past_js.py — data/practice_questions.csv を編集し再生成 */",
        f"const CSV_IMPORTED_PRACTICE_QUESTION_COUNT = {len(practice_objs)};",
        "const PRACTICE_QUESTIONS = " + json.dumps(by_level, ensure_ascii=False, indent=2) + ";",
    ]
    payload = "\n".join(lines) + "\n"
    OUT_PRACTICE_JS.write_text(payload, encoding="utf-8")


def main() -> int:
    if not DATA_CSV.is_file():
        print(f"入力がありません: {DATA_CSV}", file=sys.stderr)
        return 1
    with DATA_CSV.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    from tools.q_page_seo import past_official_number, past_question_label, past_sort_key, past_year_only

    objs: list[dict] = []
    year_labels: dict[int, str] = {}
    sort_keys: dict[int, tuple] = {}
    numbered = False
    for i, row in enumerate(rows, start=2):
        o = row_to_obj(row, i)
        if o is None:
            continue
        objs.append(o)
        y = o["year"]
        wl = norm(row.get("exam_wareki"))
        if past_official_number(o["num"], wl) is not None:
            # 本番どおりの問題番号（site-config.json の pastQuestionNumbering）。アプリは q.label を年度の横に表示する
            numbered = True
            o["label"] = past_question_label(o["num"], wl)
            year_labels.setdefault(y, past_year_only(wl) or f"{y}年")
        if y not in year_labels:
            year_labels[y] = f"{y}年"
        sort_keys[id(o)] = (y, past_sort_key(o["num"], wl), i)
    if numbered:
        # 年度ごとに本番の順番（学科 問1〜 → 実技 問1〜）に並べる。アプリの「順番どおり」はこの並び
        objs.sort(key=lambda o: sort_keys[id(o)])

    practice_objs = load_practice_questions()
    write_practice_js(practice_objs)
    practice_years = [PRACTICE_POOL_YEAR] if practice_objs else []

    lines = [
        "// AUTO-GENERATED by tools/csv_to_exam_site_past_js.py — "
        "data/past_questions.csv を編集し再生成（実践演習は exam-site-data-practice.js）",
        f"const CSV_IMPORTED_PAST_YEAR_COUNT = {len(year_labels)};",
        "const CSV_IMPORTED_YEAR_LABELS = " + json.dumps(year_labels, ensure_ascii=False) + ";",
        "const CSV_IMPORTED_PRACTICE_POOL_YEARS = " + json.dumps(practice_years, ensure_ascii=False) + ";",
        "const CSV_IMPORTED_QUESTIONS = [",
    ]
    for o in objs:
        lines.append("  " + json.dumps(o, ensure_ascii=False) + ",")
    lines.append("];")
    lines.append("")
    lines.append("if (typeof applyCsvImportedQuestions === 'function') {")
    lines.append("  applyCsvImportedQuestions();")
    lines.append("}")
    lines.append("")

    payload = "\n".join(lines)
    OUT_JS.write_text(payload, encoding="utf-8")
    print(
        f"Wrote {OUT_JS} (過去問 {len(objs)} 問, 実践演習 {len(practice_objs)} 問, 年度ラベル {len(year_labels)})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
