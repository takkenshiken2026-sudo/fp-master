# -*- coding: utf-8 -*-
"""過去問・実践演習・一問一答の一覧／各問ページ向け SEO 文言（site-config.json の seoCopy）。"""

from __future__ import annotations

import html
import re

from tools.build_past_question_pages import meta_description
from tools.site_config import CONFIG, brand_name, exam_name

MODE_LABEL: dict[str, str] = {
    "past": "過去問",
    "practice": "実践演習",
    "ichimon": "一問一答",
}


def seo_copy() -> dict[str, str]:
    raw = CONFIG.get("seoCopy") if isinstance(CONFIG.get("seoCopy"), dict) else {}
    return {
        "mockExam": str(raw.get("mockExam") or "模試・模擬試験"),
        "studyModes": str(raw.get("studyModes") or "過去問・実践演習・一問一答"),
    }


def study_modes_note_html() -> str:
    """一覧・各問ページ本文に置く短い学習導線（表示＋検索キーワードの自然な含有）。"""
    c = seo_copy()
    text = (
        f"{exam_name()}の{c['studyModes']}と{c['mockExam']}対策を、このサイトでまとめて学習できます。"
        "タブから他の演習モードへ移動できます。"
    )
    return f'<p class="q-study-modes-note">{html.escape(text)}</p>'


def index_lead(mode: str) -> str:
    ex = exam_name()
    c = seo_copy()
    if mode == "past":
        return (
            f"{ex}の過去問を年度別・分野別にまとめています。"
            f"{c['mockExam']}前の出題傾向の確認や、{c['studyModes']}の中心コンテンツとして使えます。"
            "検索と絞り込みで目的の問題を探し、解説ページで正誤と解説を確認できます。"
        )
    if mode == "practice":
        return (
            f"{ex}の実践演習を分野別にまとめています。"
            f"{c['mockExam']}に近い形式で力を測る演習として、{c['studyModes']}と組み合わせて学習できます。"
            "各問題の解説ページで正誤を確認し、アプリで演習できます。"
        )
    return (
        f"{ex}の一問一答を年度・分野別にまとめています。"
        f"{c['mockExam']}前の知識確認や、{c['studyModes']}の隙間学習に使えます。"
        "検索と絞り込みのあと、解説ページからアプリ演習へ進めます。"
    )


def index_meta_description(mode: str, *, count: int) -> str:
    ex = exam_name()
    c = seo_copy()
    if mode == "past":
        base = (
            f"{ex}の過去問{count}問を年度・分野別に掲載。"
            f"{c['mockExam']}対策・{c['studyModes']}の学習に対応。"
            "検索・絞り込みのあと解説ページへ。"
        )
    elif mode == "practice":
        base = (
            f"{ex}の実践演習{count}問を分野別に掲載。"
            f"{c['mockExam']}前の演習として{c['studyModes']}と併用可能。"
            "検索・絞り込みと解説ページに対応。"
        )
    else:
        base = (
            f"{ex}の一問一答{count}問を年度・分野別に掲載。"
            f"{c['mockExam']}・本番前の{c['studyModes']}学習に対応。"
            "検索・絞り込みと解説に対応。"
        )
    return meta_description(base, 155)


_ICHIMON_META_SUFFIX_RE = re.compile(
    r"(は正しい|は誤り|は誤っている|は正しくない|は間違い)[。．]?\s*$"
)


def ichimon_meta_snippet(statement: str, *, answer: str = "") -> str:
    """一問一答 meta 用。設問末尾の「は正しい」等を除去（正答記号は answer_tail で付与）。"""
    s = (statement or "").strip()
    return _ICHIMON_META_SUFFIX_RE.sub("", s).rstrip("。． ")


def question_meta_description(
    mode: str,
    *,
    headline: str,
    category: str,
    body: str = "",
    answer_tail: str = "",
) -> str:
    """各問ページの meta description（問題文抜粋＋正答＋モード横断の一言）。"""
    c = seo_copy()
    prefix = f"{headline}・{category}。"
    if mode == "past":
        tail = f"{c['mockExam']}対策や{c['studyModes']}と併用して学習できます。"
    elif mode == "practice":
        tail = (
            f"{c['mockExam']}前の演習として{c['studyModes']}と併用できます。"
            "選択肢と解説を掲載。"
        )
    else:
        tail = f"{c['mockExam']}前の確認に。{c['studyModes']}と併用できます。正誤と解説を掲載。"
    ans = (answer_tail or "").strip()
    ans_part = f" 正答: {ans}。" if ans else ""
    core = body.strip() if body.strip() else tail
    if body.strip():
        combo = prefix + core + ans_part
        if len(combo) + len(tail) <= 140:
            return meta_description(combo + tail, 155)
        if len(combo) <= 150:
            return meta_description(combo, 155)
        return meta_description(prefix + core[: max(40, 120 - len(prefix) - len(ans_part))] + ans_part, 155)
    combo = prefix + ans_part + tail if ans_part else prefix + tail
    return meta_description(combo, 155)


def index_search_placeholder(mode: str) -> str:
    if mode == "ichimon":
        return "例：2026-01-1、分野、問題文…"
    if mode == "past" and _past_numbering_rules():
        return "例：問31、分野、問題文…"
    return "例：第1問、分野、問題文…"


def index_search_index_suffix() -> str:
    """一覧 JSON の search 列に足す共通キーワード。"""
    c = seo_copy()
    return f"{c['mockExam']} {c['studyModes']}"


def index_h1(mode: str) -> str:
    """一覧ページの H1（試験名＋モード名を先頭に）。"""
    return f"{exam_name()} {MODE_LABEL[mode]}"


def index_page_title(mode: str) -> str:
    """一覧ページの <title>。検索需要の高いキーワード（例: FP3級 過去問）を先頭に置く。"""
    c = seo_copy()
    label = MODE_LABEL[mode]
    # ブランド名から短い級名（例: FP3級マスター→FP3級）を取り出し、キーワードを前方配置。
    short = brand_name().replace("マスター", "").strip() or exam_name()
    if mode == "past":
        head = f"{short} {label}一覧（無料）"
        sub = f"{c['mockExam']}対策"
    elif mode == "practice":
        head = f"{short} {label}一覧"
        sub = f"{c['mockExam']}前の演習"
    else:
        head = f"{short} {label}一覧"
        sub = f"{c['mockExam']}前の確認"
    return f"{head}｜{sub}｜{brand_name()}"


def past_year_display(year: int, wareki: str = "") -> str:
    """過去問の年度表示。exam_wareki があれば優先（20202 等の内部 ID を避ける）。"""
    w = (wareki or "").strip()
    if w:
        return w
    return f"{year}年"


def _past_numbering_rules() -> list[dict]:
    """site-config.json の pastQuestionNumbering.rules（公式の問題番号への読み替え）。

    例（FP3級）: {"contains": "三答択", "kind": "学科", "offset": 30}
      … 年度表示（exam_wareki）に「三答択」を含む CSV の問 1 は、公式の「学科 問31」。
    設定がないサイトは従来どおり「第N問」と表示する。
    """
    raw = CONFIG.get("pastQuestionNumbering")
    rules = raw.get("rules") if isinstance(raw, dict) else None
    return [r for r in rules or [] if isinstance(r, dict) and r.get("contains")]


def past_official_number(qno: int, year_label: str = "") -> tuple[str, int] | None:
    """CSV の問番号を公式の（区分, 問番号）に読み替える（例: (学科, 31)）。設定がなければ None。"""
    label = year_label or ""
    for rule in _past_numbering_rules():
        if str(rule["contains"]) in label:
            return str(rule.get("kind") or ""), int(qno) + int(rule.get("offset") or 0)
    return None


def past_year_only(year_label: str) -> str:
    """年度表示から区分の括弧を除く（例: 2025年5月公表（学科・三答択）→ 2025年5月公表）。"""
    return re.sub(r"（[^）]*）$", "", (year_label or "").strip()).strip()


def past_question_label(qno: int, year_label: str = "", *, with_year: bool = False) -> str:
    """一覧・リンク用の問題番号（例: 学科 問31／2025年5月公表 学科 問31）。設定がなければ「第N問」。"""
    off = past_official_number(qno, year_label)
    if off is None:
        base = f"第{qno}問"
        return f"{year_label} {base}".strip() if with_year and year_label else base
    kind, n = off
    base = f"{kind} 問{n}".strip()
    return f"{past_year_only(year_label)} {base}".strip() if with_year else base


def past_sort_key(qno: int, year_label: str = "") -> tuple[int, int]:
    """年度内の並び順（公式の順：学科 問1〜 → 実技 問1〜）。設定がなければ CSV の問番号順。"""
    off = past_official_number(qno, year_label)
    if off is None:
        return (0, int(qno))
    kind, n = off
    return (1 if kind == "実技" else 0, n)


def short_exam_label() -> str:
    """検索で使われる短い級名（例: FP3級マスター→FP3級）。各問ページの title・H1 の先頭に置く。"""
    return brand_name().replace("マスター", "").strip() or exam_name()


def compact_year_label(year_label: str) -> str:
    """title 用に年度表示を短くする（例: 令和7年度（学科・三答択）→ 令和7年度 学科）。"""
    return re.sub(r"（([^）・]+)(?:・[^）]*)?）", r" \1", year_label).strip()


def question_h1(
    mode: str,
    *,
    year: int = 0,
    qno: int = 0,
    question_id: str = "",
    category: str = "",
    year_label: str = "",
) -> str:
    """各問ページの H1（級名＋モード＋識別子＋分野）。

    以前は試験の正式名（「ファイナンシャル・プランナー試験（FP3級）」）を先頭に置いていたが、
    検索結果で見える範囲（全角30字前後）がそれで埋まり、年度・問題番号・分野が切れていたため、
    検索で使われる「FP3級 過去問」を先頭にする。正式名は本文・説明文・パンくずに残る。
    """
    ex = short_exam_label()
    label = MODE_LABEL[mode]
    if mode == "past":
        yl = (year_label or "").strip() or past_year_display(year)
        if past_official_number(qno, yl) is not None:
            return f"{ex} {label} {past_question_label(qno, yl, with_year=True)}（{category}）"
        return f"{ex} {label} {yl} 第{qno}問（{category}）"
    if mode == "practice":
        return f"{ex} {label} 第{qno}問（{category}）"
    return f"{ex} {label} {question_id}（{category}）"


def question_page_title(
    mode: str,
    *,
    year: int = 0,
    qno: int = 0,
    question_id: str = "",
    category: str = "",
    year_label: str = "",
) -> str:
    """各問ページの <title>（例: FP3級 過去問 令和7年度 学科 第1問（ライフプランニングと資金計画）解答・解説｜FP3級マスター）。"""
    ex = short_exam_label()
    label = MODE_LABEL[mode]
    if mode == "past":
        raw_yl = (year_label or "").strip() or past_year_display(year)
        if past_official_number(qno, raw_yl) is not None:
            head = f"{ex} {label} {past_question_label(qno, raw_yl, with_year=True)}（{category}）"
        else:
            head = f"{ex} {label} {compact_year_label(raw_yl)} 第{qno}問（{category}）"
    elif mode == "practice":
        head = f"{ex} {label} 第{qno}問（{category}）"
    else:
        head = f"{ex} {label} {question_id}（{category}）"
    return f"{head}解答・解説｜{brand_name()}"


def question_meta_headline(
    mode: str,
    *,
    year: int = 0,
    qno: int = 0,
    question_id: str = "",
    year_label: str = "",
) -> str:
    """各問 meta description の headline 用（短い級名で始め、問題文の抜粋を多く見せる）。"""
    ex = short_exam_label()
    label = MODE_LABEL[mode]
    if mode == "past":
        yl = (year_label or "").strip() or past_year_display(year)
        off = past_official_number(qno, yl)
        if off is not None:
            # 例: FP3級の過去問 2025年5月公表（学科・三答択） 問31（区分は年度表示の括弧に入っている）
            return f"{ex}の{label} {yl} 問{off[1]}"
        return f"{ex}の{label} {yl} 第{qno}問"
    if mode == "practice":
        return f"{ex}の{label} 第{qno}問"
    return f"{ex}の{label} {question_id}"
