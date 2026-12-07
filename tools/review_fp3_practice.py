#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FP3級 実践演習（data/practice_questions.csv）の計算問題を検証し、解説を作り直す。

  python3 tools/review_fp3_practice.py            # 検証結果のレポートのみ（CSV は変更しない）
  python3 tools/review_fp3_practice.py --write    # 検証に通った問の解説を CSV へ書き込む
  python3 tools/review_fp3_practice.py --check    # CSV が生成結果と一致するか確認のみ（ビルド後の検査で使用）

実践演習は過去問の数値を入れ替えた派生問題が大半で、従来の解説には
「第N問の派生」など学習者に意味の通らない記述や、誤答の数値の出どころの誤り
（例：ROE の問題で「18％は純利益を株価で割った値」とあるが実際は10％）があった。

このツールは問題文から数値を読み取り、
  1. 正解を計算し、CSV の正解番号と一致するか検証する（不一致は書き込まずに報告）
  2. 誤答の選択肢の数値を、よくある計算ミスの式と照合して出どころを特定する
  3. 「正解の理由／ほかの選択肢／覚え方・注意点」の解説を生成する
を行う。書き込んだ行は explanation_summary を空にする（＝検証済みの印。
tools/build_practice_ichimon_pages.py はこの行の解説を書き換えずに表示する）。

計算問題以外（知識問題）は data/fp3_practice_explanations/*.py に手書きの解説を置き、
tools/apply_fp3_reviewed_explanations.py の仕組みで反映する。
"""

from __future__ import annotations

import csv
import math
import re
import sys
import unicodedata

sys.dont_write_bytecode = True  # data/ 配下に __pycache__ を作らない
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CSV_PATH = ROOT / "data" / "practice_questions.csv"


# ---------------------------------------------------------------- helpers
def z2h(s: str) -> str:
    # ①② は NFKC で数字「1」「2」になるため、先に記号へ置き換える
    s = (s or "").replace("①", "〔1〕").replace("②", "〔2〕")
    return unicodedata.normalize("NFKC", s)


def strip_marks(s: str) -> str:
    return re.sub(r"〔\d〕", " ", s)


def flat(s: str) -> str:
    return re.sub(r"\s+", "", z2h(s))


def num(s: str) -> float:
    return float(s.replace(",", ""))


def man_value(s: str) -> float | None:
    """「1億2,000万円」「3,600万円」「450万円」「5万5,000円」→ 万円単位の数値。"""
    t = flat(s)
    mm = re.search(r"(\d[\d,]*)万(\d[\d,]*)円", t)
    if mm:
        return num(mm.group(1)) + num(mm.group(2)) / 10000
    m = re.search(r"(?:(\d[\d,]*)億)?(?:(\d[\d,]*(?:\.\d+)?)万)?円", t)
    if not m or (m.group(1) is None and m.group(2) is None):
        return None
    oku = num(m.group(1)) if m.group(1) else 0
    man = num(m.group(2)) if m.group(2) else 0
    return oku * 10000 + man


def fmt_man(v: float) -> str:
    v = round(v, 4)
    if abs(v - round(v)) < 1e-9:
        v = int(round(v))
        if v >= 10000:
            oku, man = divmod(v, 10000)
            return f"{oku}億{man:,}万円" if man else f"{oku}億円"
        return f"{v:,}万円"
    return f"{v:,.1f}万円".replace(".0万円", "万円")


def fmt_num(v: float, digits: int = 2) -> str:
    s = f"{v:,.{digits}f}"
    return s.rstrip("0").rstrip(".") if "." in s else s


def first_number(s: str) -> float | None:
    m = re.search(r"-?\d[\d,]*(?:\.\d+)?", flat(s))
    return num(m.group(0)) if m else None


def close(a: float | None, b: float | None, tol: float) -> bool:
    return a is not None and b is not None and abs(a - b) <= tol


def round_half_up(v: float, digits: int) -> float:
    q = 10 ** digits
    return math.floor(v * q + 0.5 + 1e-9) / q


@dataclass
class Result:
    kind: str
    correct_value: object
    correct_index: int | None
    c: str
    w: dict[int, str]
    p: str
    issues: list[str] = field(default_factory=list)


def _choices(row: dict) -> list[str]:
    return [row.get(f"choice_{i}", "") for i in range(1, 5) if row.get(f"choice_{i}", "").strip()]


def _match_index(values: list[float | None], target: float, tol: float) -> list[int]:
    return [i + 1 for i, v in enumerate(values) if close(v, target, tol)]


def _wrong_notes(
    choices: list[str],
    values: list[float | None],
    correct_idx: int,
    mistakes: list[tuple[str, float]],
    tol: float,
    fallback: str,
) -> dict[int, str]:
    out: dict[int, str] = {}
    for i, (txt, v) in enumerate(zip(choices, values), start=1):
        if i == correct_idx:
            continue
        note = None
        for m in mistakes:  # (説明, 値) または (説明, 値, 誤答の作成に使うか)
            if close(v, m[1], tol):
                note = f"{re.sub(chr(92) + 's+', ' ', txt).strip()}は、{m[0]}"
                break
        out[i] = note or f"{re.sub(chr(92) + 's+', ' ', txt).strip()}は、{fallback}"
    return out


# ---------------------------------------------------------------- types
def t_bond(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"表面利率\(クーポンレート\)([\d.]+)%、残存期間(\d+)年の固定利付債券を額面100円当たり([\d.]+)円で購入", st)
    if not m or "最終利回り" not in st:
        return None
    c, n, p = float(m.group(1)), int(m.group(2)), float(m.group(3))
    diff = (100 - p) / n
    y = (c + diff) / p * 100
    yr = round_half_up(y, 2)
    choices = _choices(row)
    vals = [first_number(x) for x in choices]
    idx = _match_index(vals, yr, 0.0051)
    sign = "＋" if diff >= 0 else "－"
    kind_txt = "額面より安く買った（アンダーパー）ので、満期に償還差益" if p < 100 else (
        "額面より高く買った（オーバーパー）ので、満期に償還差損" if p > 100 else "額面で買ったので償還差損益はなく")
    c_txt = (
        f"最終利回り＝{{表面利率＋（額面100円－購入価格）÷残存年数}}÷購入価格×100 で求めます。"
        f"{kind_txt}{'' if p == 100 else f'（{fmt_num(abs(100 - p))}円）が出ます。これを1年当たりにすると{fmt_num(abs(diff), 4)}円です'}。"
        f"{{{fmt_num(c)}{sign}{fmt_num(abs(diff), 4)}}}÷{fmt_num(p)}×100＝{fmt_num(y, 4)}…％ → 小数点以下第3位を四捨五入して{yr:.2f}％です。"
    )
    mistakes = [
        ("表面利率をそのまま答えた値です。購入価格と償還差損益を考慮していません。", c),
        ("表面利率÷購入価格×100で求めた直接利回りです。償還差損益を加減していません。", round_half_up(c / p * 100, 2)),
        (f"分子（{fmt_num(c)}{sign}{fmt_num(abs(diff), 4)}）をそのまま％にした値です。最後に購入価格で割る必要があります。", round_half_up(c + diff, 2)),
        ("償還差損益の符号を逆にした値です。額面より高く買えば差損（マイナス）、安く買えば差益（プラス）です。", round_half_up((c - diff) / p * 100, 2)),
        ("購入価格ではなく額面100円で割った値です。最終利回りの分母は購入価格です。", round_half_up((c + diff) / 100 * 100, 2)),
        (f"償還差損益（{fmt_num(abs(100 - p))}円）を残存年数で割らずに、そのまま表面利率に{'加えた' if p < 100 else '差し引いた'}値です。償還差損益は1年当たりに直してから加減します。",
         round_half_up((c + (100 - p)) / p * 100, 2)),
    ]
    w = _wrong_notes(choices, vals, idx[0] if idx else 0, mistakes, 0.0051,
                     f"誤りです。最終利回りは{{{fmt_num(c)}{sign}{fmt_num(abs(diff), 4)}}}÷{fmt_num(p)}×100≒{fmt_num(y, 4)}％で、四捨五入すると{yr:.2f}％です。")
    p_txt = "最終利回りは「（利息＋1年当たりの償還差損益）÷購入価格」。額面より高く買えば利回りは表面利率より低く、安く買えば高くなります。"
    return Result("債券の最終利回り", yr, idx[0] if len(idx) == 1 else None, c_txt, w, p_txt,
                  [] if len(idx) == 1 else [f"計算値{yr:.2f}％に一致する選択肢が{len(idx)}個"])


def t_portfolio(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"A資産の期待収益率が([\d.]+)%、B資産の期待収益率が([\d.]+)%の場合に、A資産を([\d.]+)%、B資産を([\d.]+)%の割合", st)
    if not m:
        return None
    a, b, x, yv = map(float, m.groups())
    r = a * x / 100 + b * yv / 100
    choices = _choices(row)
    vals = [first_number(t) for t in choices]
    idx = _match_index(vals, r, 0.0051)
    c_txt = (f"ポートフォリオの期待収益率は、各資産の期待収益率を組入比率で加重平均して求めます。"
             f"A資産{fmt_num(a)}％×{fmt_num(x)}％＝{fmt_num(a * x / 100, 4)}％、B資産{fmt_num(b)}％×{fmt_num(yv)}％＝{fmt_num(b * yv / 100, 4)}％で、"
             f"合計{fmt_num(r, 4)}％です。")
    mistakes = [
        ("2資産の期待収益率を単純に平均した値です。組入比率で重み付けをしていません。", (a + b) / 2),
        ("2資産の期待収益率を足しただけの値です。組入比率を掛けていません。", a + b),
        ("組入比率をA・B逆に掛けた値です。A資産の収益率にはA資産の組入比率を掛けます。", a * yv / 100 + b * x / 100),
        ("2資産の期待収益率の差です。期待収益率は加重平均で求めます。", abs(b - a), False),
        (f"A資産の分（{fmt_num(a)}％×{fmt_num(x)}％）だけを計算した値です。B資産の分も加えます。", a * x / 100),
        ("B資産の期待収益率そのものです。組入比率で加重平均します。", b),
        ("A資産の期待収益率そのものです。組入比率で加重平均します。", a),
        (f"B資産の分（{fmt_num(b)}％×{fmt_num(yv)}％）だけを計算した値です。A資産の分も加えます。", b * yv / 100),
    ]
    w = _wrong_notes(choices, vals, idx[0] if idx else 0, mistakes, 0.0051,
                     f"誤りです。期待収益率は{fmt_num(a)}％×{fmt_num(x)}％＋{fmt_num(b)}％×{fmt_num(yv)}％＝{fmt_num(r, 4)}％です。")
    p_txt = "期待収益率は組入比率で加重平均すれば求まります。一方、リスク（標準偏差）は相関係数が＋1でない限り加重平均より小さくなります（分散投資の効果）。"
    return Result("ポートフォリオの期待収益率", r, idx[0] if len(idx) == 1 else None, c_txt, w, p_txt,
                  [] if len(idx) == 1 else [f"計算値{r}に一致する選択肢が{len(idx)}個"])


def _company(st: str) -> tuple[str, dict[str, float]]:
    co = re.search(r"([A-ZＡ-Ｚ])社", st)
    vals: dict[str, float] = {}
    for key, pat in (
        ("S", r"株価(?:が|:)([\d,]+)円"),
        ("E", r"1株当たり(?:当期)?純利益(?:が|:)([\d,]+)円"),
        ("B", r"1株当たり純資産(?:\(自己資本\))?(?:が|:)([\d,]+)円"),
        ("D", r"1株当たり(?:年間)?配当金(?:が|:)([\d,]+)円"),
    ):
        mm = re.search(pat, st)
        if mm:
            vals[key] = num(mm.group(1))
    return (co.group(1) if co else "X"), vals


def t_ratio(row: dict) -> Result | None:
    st = flat(row["stem"])
    co, v = _company(st)
    choices = _choices(row)
    vals = [first_number(t) for t in choices]
    S, E, B = v.get("S"), v.get("E"), v.get("B")
    if "ROE" in st and E and B:
        r = E / B * 100
        tol = 0.051
        c_txt = (f"ROE（自己資本利益率）＝1株当たり純利益÷1株当たり純資産（自己資本）×100＝{fmt_num(E)}円÷{fmt_num(B)}円×100＝{fmt_num(r, 3)}％です。"
                 + (f"株価{fmt_num(S)}円はPERやPBRの計算に使う数値で、ROEには使いません。" if S else ""))
        D = v.get("D")
        mistakes = []
        if S:
            mistakes += [
                ("1株当たり純利益を株価で割った値（益利回り）です。ROEの分母は株価ではなく純資産です。", E / S * 100),
                ("株価÷1株当たり純利益で求めたPER（株価収益率）の値です。ROEは％で表す収益性の指標です。", S / E, False),
                ("株価÷1株当たり純資産で求めたPBR（株価純資産倍率）の値です。", S / B, False),
            ]
        if D:
            mistakes += [
                ("1株当たり配当金÷1株当たり純資産で求めた値（純資産配当率）です。ROEの分子は配当金ではなく純利益です。", D / B * 100),
                ("1株当たり配当金÷1株当たり純利益で求めた配当性向です。ROEは純利益÷純資産です。", D / E * 100),
            ]
            if S:
                mistakes.append(("1株当たり配当金÷株価で求めた配当利回りです。ROEは純利益÷純資産です。", D / S * 100))
        mistakes += [("1株当たり純資産÷1株当たり純利益で、分母と分子が逆です。", B / E, False),
                     ("1株当たり純資産÷1株当たり純利益×100で、分母と分子が逆です。", B / E * 100, False)]
        kind, p_txt = "ROE", "ROE＝純利益÷自己資本×100（収益性）。PER＝株価÷1株当たり純利益（倍）、PBR＝株価÷1株当たり純資産（倍）。ROEには株価を使いません。"
    elif "PER" in st and S and E:
        r = S / E
        tol = 0.051
        c_txt = f"PER（株価収益率）＝株価÷1株当たり純利益＝{fmt_num(S)}円÷{fmt_num(E)}円＝{fmt_num(r, 3)}倍です。"
        D = v.get("D")
        mistakes = [("1株当たり純利益÷株価×100（益利回り）を求めた値で、分母と分子が逆です。", E / S * 100),
                    ("1株当たり純利益÷株価で、分母と分子が逆です。", E / S, False)]
        if B:
            mistakes.append(("株価÷1株当たり純資産で求めたPBRの値です。PERは純利益で割ります。", S / B))
        if D:
            mistakes.append(("株価÷1株当たり配当金で求めた値です。PERは配当金ではなく純利益で割ります。", S / D))
        if B:
            mistakes.append(("1株当たり純資産÷1株当たり純利益で求めた値です。PERの分子は株価です。", B / E))
        kind, p_txt = "PER", "PER＝株価÷1株当たり純利益。低いほど利益に比べて株価が割安と判断します。PBR（株価÷1株当たり純資産）と取り違えないこと。"
    elif "PBR" in st and S and B:
        r = S / B
        tol = 0.051
        c_txt = f"PBR（株価純資産倍率）＝株価÷1株当たり純資産＝{fmt_num(S)}円÷{fmt_num(B)}円＝{fmt_num(r, 3)}倍です。"
        D = v.get("D")
        mistakes = [("1株当たり純資産÷株価で、分母と分子が逆です。", B / S),
                    ("1株当たり純資産÷株価×100で、分母と分子が逆です。", B / S * 100)]
        if E:
            mistakes.append(("株価÷1株当たり純利益で求めたPERの値です。PBRは純資産で割ります。", S / E))
        if D:
            mistakes.append(("株価÷1株当たり配当金で求めた値です。PBRは配当金ではなく純資産で割ります。", S / D))
        if E:
            mistakes.append(("1株当たり純資産÷1株当たり純利益で求めた値です。PBRの分子は株価です。", B / E))
        kind, p_txt = "PBR", "PBR＝株価÷1株当たり純資産。1倍を下回ると株価が解散価値より安い（割安）と判断します。"
    else:
        return None
    idx = _match_index(vals, r, tol)
    if len(idx) > 1:  # 単位（％／倍）で絞り込む
        unit = "%" if kind == "ROE" else "倍"
        idx = [i for i in idx if unit in z2h(choices[i - 1])]
    formula = {
        "ROE": f"ROEは{fmt_num(E or 0)}円÷{fmt_num(B or 0)}円×100＝{fmt_num(r, 3)}％",
        "PER": f"PERは{fmt_num(S or 0)}円÷{fmt_num(E or 0)}円＝{fmt_num(r, 3)}倍",
        "PBR": f"PBRは{fmt_num(S or 0)}円÷{fmt_num(B or 0)}円＝{fmt_num(r, 3)}倍",
    }[kind]
    w = _wrong_notes(choices, vals, idx[0] if idx else 0, mistakes, tol, f"誤りです。{formula}です。")
    return Result(kind, r, idx[0] if len(idx) == 1 else None, c_txt, w, p_txt,
                  [] if len(idx) == 1 else [f"{kind}={r}に一致する選択肢が{len(idx)}個"])


def t_payout(row: dict) -> Result | None:
    st = flat(row["stem"])
    if "配当性向" not in st or "配当利回り" not in st:
        return None
    co, v = _company(st)
    S, E, D = v.get("S"), v.get("E"), v.get("D")
    if not (S and E and D):
        return None
    po, yl = D / E * 100, D / S * 100
    choices = _choices(row)
    pairs = []
    for t in choices:
        nums = re.findall(r"\d[\d,]*(?:\.\d+)?", strip_marks(flat(t)))
        pairs.append((num(nums[0]), num(nums[1])) if len(nums) >= 2 else (None, None))
    idx = [i + 1 for i, (a, b) in enumerate(pairs) if close(a, po, 0.051) and close(b, yl, 0.051)]
    c_txt = (f"配当性向＝1株当たり配当金÷1株当たり純利益×100＝{fmt_num(D)}円÷{fmt_num(E)}円×100＝{fmt_num(po, 3)}％。"
             f"配当利回り＝1株当たり配当金÷株価×100＝{fmt_num(D)}円÷{fmt_num(S)}円×100＝{fmt_num(yl, 3)}％です。")
    w: dict[int, str] = {}
    for i, (a, b) in enumerate(pairs, start=1):
        if idx and i == idx[0]:
            continue
        label = re.sub(r"\s+", " ", choices[i - 1]).strip()
        if close(a, yl, 0.051) and close(b, po, 0.051):
            note = "配当性向と配当利回りを取り違えた組合せです。"
        elif close(a, po, 0.051):
            note = f"①配当性向{fmt_num(po, 3)}％は正しいですが、②配当利回りは配当金÷株価で{fmt_num(yl, 3)}％です。"
        elif close(b, yl, 0.051):
            note = f"②配当利回り{fmt_num(yl, 3)}％は正しいですが、①配当性向は配当金÷純利益で{fmt_num(po, 3)}％です。"
        else:
            note = f"①は配当金÷純利益＝{fmt_num(po, 3)}％、②は配当金÷株価＝{fmt_num(yl, 3)}％で、いずれも一致しません。"
        w[i] = f"{label}は、{note}"
    p_txt = "配当性向は「利益のうち何％を配当したか」（÷純利益）、配当利回りは「株価に対して何％の配当か」（÷株価）。分母が違います。"
    return Result("配当性向・配当利回り", (po, yl), idx[0] if len(idx) == 1 else None, c_txt, w, p_txt,
                  [] if len(idx) == 1 else [f"一致する選択肢が{len(idx)}個"])


def t_gift(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"父から([\d,]+)万円、母から([\d,]+)万円の贈与を受けた場合、贈与税の課税価格\(基礎控除後\)", st)
    if not m:
        return None
    a, b = num(m.group(1)), num(m.group(2))
    r = max(a + b - 110, 0)
    choices = _choices(row)
    vals = [man_value(t) for t in choices]
    idx = _match_index(vals, r, 0.01)
    c_txt = (f"暦年課税の基礎控除は、受贈者（もらった人）1人につき年110万円です。父と母からの贈与を合計し、"
             f"{fmt_man(a)}＋{fmt_man(b)}＝{fmt_man(a + b)}から110万円を差し引いて、基礎控除後の課税価格は{fmt_man(r)}です。")
    mistakes = [
        ("基礎控除を父・母それぞれ110万円（合計220万円）差し引いた値です。基礎控除は受贈者単位で年110万円です。", max(a + b - 220, 0)),
        ("基礎控除を差し引く前の贈与額の合計です。", a + b),
        ("基礎控除額110万円そのものです。", 110),
        ("父からの贈与だけから基礎控除を差し引いた値です。1年間の贈与はすべて合計します。", max(a - 110, 0)),
        ("母からの贈与だけから基礎控除を差し引いた値です。1年間の贈与はすべて合計します。", max(b - 110, 0)),
    ]
    w = _wrong_notes(choices, vals, idx[0] if idx else 0, mistakes, 0.01, f"誤りです。{fmt_man(a)}＋{fmt_man(b)}－110万円＝{fmt_man(r)}です。")
    p_txt = "暦年課税の基礎控除は「もらった人ごとに年110万円」。複数の人から贈与を受けたら合計してから1回だけ差し引きます。"
    return Result("贈与税の基礎控除", r, idx[0] if len(idx) == 1 else None, c_txt, w, p_txt,
                  [] if len(idx) == 1 else [f"一致する選択肢が{len(idx)}個"])


def t_listed_stock(row: dict) -> Result | None:
    st = flat(row["stem"])
    if "上場株式" not in st or "相続税評価額" not in st:
        return None
    m2 = re.search(r"前々月の毎日の最終価格の月平均額:([\d,]+)円", st)
    m1 = re.search(r"前月の毎日の最終価格の月平均額:([\d,]+)円", st)
    m0 = re.search(r"死亡した月の毎日の最終価格の月平均額:([\d,]+)円", st)
    md = re.search(r"死亡した日の最終価格:([\d,]+)円", st)
    if not (m2 and m1 and m0 and md):
        return None
    v2, v1, v0, vd = (num(x.group(1)) for x in (m2, m1, m0, md))
    r = min(v2, v1, v0, vd)
    choices = _choices(row)
    vals = [first_number(t) for t in choices]
    idx = _match_index(vals, r, 0.5)
    c_txt = (f"上場株式の相続税評価額は、①死亡した日の終値（{fmt_num(vd)}円）、②死亡した月の月平均額（{fmt_num(v0)}円）、"
             f"③前月の月平均額（{fmt_num(v1)}円）、④前々月の月平均額（{fmt_num(v2)}円）のうち、最も低い価額です。よって{fmt_num(r)}円です。")
    labels = {vd: "死亡した日の終値", v0: "死亡した月の月平均額", v1: "前月の月平均額", v2: "前々月の月平均額"}
    mistakes = [(f"{labels[v]}です。4つの価額のうち最も低いものを選ぶので、評価額にはなりません。", v) for v in (vd, v0, v1, v2) if v != r]
    mistakes.append(("4つの価額を平均した値です。平均ではなく最も低い価額を選びます。", (v2 + v1 + v0 + vd) / 4))
    m3 = re.search(r"3カ月前の毎日の最終価格の月平均額:([\d,]+)円", st)
    if m3:
        v3 = num(m3.group(1))
        c_txt += f"死亡した月の3カ月前の月平均額（{fmt_num(v3)}円）は比較の対象に含まれません。"
        mistakes.insert(0, ("死亡した月の3カ月前の月平均額です。比較できるのは前々月までの月平均額と死亡日の終値で、3カ月前の月平均額は使えません。", v3))
    m4 = re.search(r"死亡した月の翌月の毎日の最終価格の月平均額:([\d,]+)円", st)
    if m4:
        v4 = num(m4.group(1))
        c_txt += f"死亡した月の翌月の月平均額（{fmt_num(v4)}円）も比較の対象に含まれません。"
        mistakes.insert(0, ("死亡した月の翌月の月平均額です。比較できるのは死亡した月以前（死亡した月・前月・前々月）の月平均額と死亡日の終値で、翌月の月平均額は使えません。", v4))
    w = _wrong_notes(choices, vals, idx[0] if idx else 0, mistakes, 0.5, f"資料のいずれの価額とも一致しません（正しくは最も低い{fmt_num(r)}円）。")
    p_txt = "上場株式は「死亡日の終値」「死亡月・前月・前々月の月平均」の4つから最も低い価額。納税者に有利な価額を使えると覚えます。"
    return Result("上場株式の相続税評価", r, idx[0] if len(idx) == 1 else None, c_txt, w, p_txt,
                  [] if len(idx) == 1 else [f"一致する選択肢が{len(idx)}個"])


def t_fund(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"基準価額([\d,]+)円\(1万口当たり\)で1万口購入した後、最初の決算時に1万口当たり([\d,]+)円の収益分配金が支払われ、分配落ち後の基準価額が([\d,]+)円", st)
    if not m:
        return None
    P, d, A = (num(x) for x in m.groups())
    tok = min(d, max(P - A, 0))
    fu = d - tok
    choices = _choices(row)
    pairs = []
    for t in choices:
        nums = re.findall(r"\d[\d,]*", strip_marks(flat(t)))
        pairs.append((num(nums[0]), num(nums[1])) if len(nums) >= 2 else (None, None))
    idx = [i + 1 for i, (a, b) in enumerate(pairs) if close(a, fu, 0.5) and close(b, tok, 0.5)]
    before = A + d
    if tok == 0:
        body = f"分配落ち後の基準価額{fmt_num(A)}円が個別元本{fmt_num(P)}円以上なので、分配金{fmt_num(d)}円の全額が普通分配金で、元本払戻金は0円です。"
    else:
        body = (f"分配落ち後の基準価額{fmt_num(A)}円が個別元本{fmt_num(P)}円を下回る{fmt_num(P)}円－{fmt_num(A)}円＝{fmt_num(tok)}円が元本払戻金（特別分配金）、"
                f"残りの{fmt_num(d)}円－{fmt_num(tok)}円＝{fmt_num(fu)}円が普通分配金です。")
    c_txt = (f"分配落ち前の基準価額は、分配落ち後{fmt_num(A)}円＋分配金{fmt_num(d)}円＝{fmt_num(before)}円です。購入時の基準価額{fmt_num(P)}円が個別元本です。" + body)
    w: dict[int, str] = {}
    for i, (a, b) in enumerate(pairs, start=1):
        if idx and i == idx[0]:
            continue
        label = re.sub(r"\s+", " ", choices[i - 1]).strip()
        if close(a, tok, 0.5) and close(b, fu, 0.5):
            note = "普通分配金と元本払戻金が逆になっています。個別元本を下回った部分が元本払戻金です。"
        elif close(a, d, 0.5) and close(b, 0, 0.5):
            note = "分配金の全額を普通分配金とした値です。分配落ち後の基準価額が個別元本を下回る部分は元本払戻金です。"
        elif close(a, 0, 0.5) and close(b, d, 0.5):
            note = "分配金の全額を元本払戻金とした値です。分配落ち前の基準価額が個別元本を上回っていた部分は普通分配金です。"
        else:
            note = f"正しい内訳（普通分配金{fmt_num(fu)}円・元本払戻金{fmt_num(tok)}円）に一致しません。"
        w[i] = f"{label}は、{note}"
    p_txt = "元本払戻金（特別分配金）は「元本の一部が戻っただけ」なので非課税で、その分、個別元本が下がります。普通分配金は配当所得として課税されます。"
    return Result("収益分配金の内訳", (fu, tok), idx[0] if len(idx) == 1 else None, c_txt, w, p_txt,
                  [] if len(idx) == 1 else [f"一致する選択肢が{len(idx)}個"])


def _pct(st: str, label: str) -> float | None:
    m = re.search(label + r"が([\d.]+)%", st)
    return float(m.group(1)) / 100 if m else None


def _money_after(st: str, label: str) -> float | None:
    m = re.search(label + r"が((?:\d[\d,]*億)?(?:\d[\d,]*万)?円)", st)
    return man_value(m.group(1)) if m else None


def t_land(row: dict) -> Result | None:
    st = flat(row["stem"])
    choices = _choices(row)
    vals = [man_value(t) for t in choices]
    L, R, r_ = _pct(st, "借地権割合"), _pct(st, "借家権割合"), _pct(st, "賃貸割合")
    if st.startswith("貸家建付地") and L is not None and R is not None and r_ is not None:
        V = _money_after(st, "自用地としての価額")
        if V is None:
            return None
        val = V * (1 - L * R * r_)
        c_txt = (f"貸家建付地の評価額＝自用地としての価額×（1－借地権割合×借家権割合×賃貸割合）です。"
                 f"{fmt_man(V)}×（1－{fmt_num(L, 2)}×{fmt_num(R, 2)}×{fmt_num(r_, 2)}）＝{fmt_man(V)}×{fmt_num(1 - L * R * r_, 4)}＝{fmt_man(val)}です。")
        mistakes = [
            ("自用地価額×（1－借地権割合）で求めた貸宅地（底地）の評価額です。貸家建付地では借家権割合と賃貸割合も掛けます。", V * (1 - L)),
            ("自用地価額×借地権割合で求めた借地権の価額です。", V * L),
            ("自用地としての価額そのものです。貸家が建っている分の減額をしていません。", V),
            ("自用地価額×（1－借家権割合×賃貸割合）で、借地権割合を掛け忘れた値です。", V * (1 - R * r_)),
            ("減額される部分（自用地価額×借地権割合×借家権割合×賃貸割合）の金額です。", V * L * R * r_),
        ]
        kind = "貸家建付地の評価"
        p_txt = "貸宅地＝自用地×（1－借地権割合）、貸家建付地＝自用地×（1－借地権割合×借家権割合×賃貸割合）、貸家（建物）＝固定資産税評価額×（1－借家権割合×賃貸割合）。"
    elif st.startswith("借地権(定期借地権等を除く)の目的となっている宅地") and L is not None:
        V = _money_after(st, "自用地としての価額")
        if V is None:
            return None
        val = V * (1 - L)
        c_txt = (f"借地権の目的となっている宅地（貸宅地・底地）の評価額＝自用地としての価額×（1－借地権割合）です。"
                 f"{fmt_man(V)}×（1－{fmt_num(L, 2)}）＝{fmt_man(val)}です。")
        mistakes = [("自用地価額×借地権割合で求めた借地権の価額です。貸宅地は（1－借地権割合）を掛けます。", V * L),
                    ("自用地としての価額そのものです。借地権が設定されている分を差し引きます。", V)]
        if R is not None:
            mistakes += [("貸家建付地の算式（自用地価額×（1－借地権割合×借家権割合" + ("×賃貸割合" if r_ is not None else "") + "））で求めた値です。"
                          "借地権の目的となっている宅地（貸宅地）は、自用地価額×（1－借地権割合）で評価します。", V * (1 - L * R * (r_ if r_ is not None else 1))),
                         ("借地権割合ではなく借家権割合を使った値（自用地価額×（1－借家権割合））です。借家権割合は貸家・貸家建付地の評価に使います。", V * (1 - R)),
                         ("自用地価額×借地権割合×借家権割合で、貸家建付地の評価で差し引く額を求めた値です。貸宅地は自用地価額×（1－借地権割合）です。", V * L * R * (r_ if r_ is not None else 1)),
                         ("自用地価額×（1－借地権割合）×（1－借家権割合）で、借家権割合まで差し引いた値です。借家権割合は、貸宅地の評価には使いません。", V * (1 - L) * (1 - R))]
        kind = "貸宅地の評価"
        p_txt = "貸宅地（底地）＝自用地×（1－借地権割合）、借地権＝自用地×借地権割合。2つを合計すると自用地評価額になります。"
    elif st.startswith("貸家の相続税評価額") and R is not None and r_ is not None:
        V = _money_after(st, "固定資産税評価額")
        if V is None:
            return None
        val = V * (1 - R * r_)
        c_txt = (f"貸家（人に貸している建物）の評価額＝固定資産税評価額×（1－借家権割合×賃貸割合）です。"
                 f"{fmt_man(V)}×（1－{fmt_num(R, 2)}×{fmt_num(r_, 2)}）＝{fmt_man(val)}です。借地権割合は土地の評価に使うもので、建物の評価には使いません。")
        mistakes = [("固定資産税評価額×借家権割合で求めた借家権の価額です。", V * R)]
        if L is not None:
            mistakes.append(("土地（貸家建付地）の算式（1－借地権割合×借家権割合×賃貸割合）を建物に当てはめた値です。", V * (1 - L * R * r_)))
            mistakes.append(("固定資産税評価額×（1－借地権割合）で、借家権割合ではなく借地権割合を使った値です。借地権割合は土地の評価に使います。", V * (1 - L)))
        mistakes.append(("固定資産税評価額そのもの（自用家屋の評価額）です。", V))
        kind = "貸家の評価"
        p_txt = "自用家屋＝固定資産税評価額×1.0、貸家＝固定資産税評価額×（1－借家権割合×賃貸割合）。借家権割合は全国一律30％です。"
    else:
        return None
    idx = _match_index(vals, val, 0.6)
    w = _wrong_notes(choices, vals, idx[0] if idx else 0, mistakes, 0.6, f"誤りです。正しい評価額は{fmt_man(round(val, 1))}です。")
    if abs(val - round(val)) > 1e-6:
        c_txt += f"（選択肢は万円未満を四捨五入した{fmt_man(round(val))}）"
    return Result(kind, val, idx[0] if len(idx) == 1 else None, c_txt, w, p_txt,
                  [] if len(idx) == 1 else [f"一致する選択肢が{len(idx)}個"])


def t_retire(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"給与所得者が(\d+)年間勤務した会社を(?:定年)?退職し、退職金([\d,]+)万円の支給を受けた場合、所得税における(?:退職所得の金額の計算上、)?退職所得控除額は", st)
    if not m:
        return None
    n = int(m.group(1))
    val = max(40 * n, 80) if n <= 20 else 800 + 70 * (n - 20)
    choices = _choices(row)
    vals = []
    for t in choices:
        tt = flat(t)
        mm = re.search(r"=([\d,億万]+円)$", tt)
        vals.append(man_value(mm.group(1)) if mm else man_value(tt))
    idx = _match_index(vals, val, 0.01)
    if n <= 20:
        c_txt = f"勤続{n}年は20年以下なので、退職所得控除額＝40万円×勤続年数＝40万円×{n}年＝{fmt_man(val)}です（最低80万円）。"
    else:
        c_txt = f"勤続{n}年は20年超なので、退職所得控除額＝800万円＋70万円×（勤続年数－20年）＝800万円＋70万円×{n - 20}年＝{fmt_man(val)}です。"
    mistakes = [
        ("20年を超える部分にも40万円を使った値です。20年超の部分は1年につき70万円です。", 800 + 40 * (n - 20)),
        ("勤続年数の全期間に70万円を掛けた値です。最初の20年分は40万円×20年＝800万円です。", 70 * n),
        ("勤続年数の全期間に40万円を掛けた値です。20年を超える部分は70万円で計算します。", 40 * n),
        ("20年以下の部分に70万円、20年超の部分に40万円と、単価を逆にした値です。", 70 * 20 + 40 * (n - 20)),
        ("最初の20年分（40万円×20年＝800万円）を加えていない値です。", 70 * (n - 20) if n > 20 else -1),
        ("退職所得控除額を2分の1にした値です。2分の1にするのは「（退職金－退職所得控除額）×1/2」の退職所得の計算で、控除額そのものではありません。", val / 2),
    ]
    w = _wrong_notes(choices, vals, idx[0] if idx else 0, mistakes, 0.01, f"誤りです。正しい控除額は{fmt_man(val)}です。")
    for i, t in enumerate(choices, start=1):
        if idx and i == idx[0]:
            continue
        tt = flat(t)
        if n <= 20 and tt.startswith("800万円+70万円"):
            w[i] = f"{re.sub(chr(92) + 's+', ' ', t).strip()}は、勤続20年超の算式です。勤続{n}年は20年以下なので、40万円×勤続年数で計算します（20年以下に20年超の式を当てはめても控除額にはなりません）。"
        elif n > 20 and tt.startswith("40万円×") and "800万円" not in tt:
            w[i] = f"{re.sub(chr(92) + 's+', ' ', t).strip()}は、勤続20年以下の算式です。勤続{n}年は20年超なので、800万円＋70万円×（勤続年数－20年）で計算します。"
    p_txt = "退職所得控除額：20年以下＝40万円×年数（最低80万円）、20年超＝800万円＋70万円×（年数－20年）。退職所得＝（収入－控除額）×1/2。"
    return Result("退職所得控除額", val, idx[0] if len(idx) == 1 else None, c_txt, w, p_txt,
                  [] if len(idx) == 1 else [f"一致する選択肢が{len(idx)}個"])


def t_ichiji(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"一時所得に係る総収入金額が([\d,]+)万円で、その収入を得るために支出した金額が([\d,]+)万円である場合", st)
    if not m:
        return None
    R, C = num(m.group(1)), num(m.group(2))
    base = R - C
    amt = max(base - min(50, max(base, 0)), 0)
    half = amt / 2
    choices = _choices(row)
    pairs = []
    for t in choices:
        nums = re.findall(r"\d[\d,]*(?:\.\d+)?", strip_marks(flat(t)))
        pairs.append((num(nums[0]), num(nums[1])) if len(nums) >= 2 else (None, None))
    idx = [i + 1 for i, (a, b) in enumerate(pairs) if close(a, amt, 0.01) and close(b, half, 0.01)]
    c_txt = (f"一時所得の金額＝総収入金額－収入を得るために支出した金額－特別控除額（最高50万円）＝{fmt_man(R)}－{fmt_man(C)}－50万円＝{fmt_man(amt)}。"
             f"総所得金額に算入されるのはその2分の1なので、{fmt_man(amt)}×1/2＝{fmt_man(half)}です。")
    w: dict[int, str] = {}
    for i, (a, b) in enumerate(pairs, start=1):
        if idx and i == idx[0]:
            continue
        label = re.sub(r"\s+", " ", choices[i - 1]).strip()
        if close(a, base, 0.01):
            note = "①が特別控除50万円を差し引く前の金額です。"
        elif close(a, max(amt - 50, 0), 0.01):
            note = "①で特別控除50万円を2回差し引いています。特別控除は1回だけ（最高50万円）です。"
        elif close(a, amt, 0.01) and close(b, amt, 0.01):
            note = "②で2分の1にしていません。総所得金額に算入するのは一時所得の金額の2分の1です。"
        elif close(a, amt, 0.01):
            note = f"①{fmt_man(amt)}は正しいですが、②は①の2分の1の{fmt_man(half)}です。"
        else:
            note = f"誤りです。①は{fmt_man(R)}－{fmt_man(C)}－50万円＝{fmt_man(amt)}、②はその2分の1の{fmt_man(half)}です。"
        w[i] = f"{label}は、{note}"
    p_txt = "一時所得は「特別控除50万円を引いてから、総所得金額には2分の1を算入」。満期保険金・懸賞の賞金・競馬の払戻金などが該当します。"
    return Result("一時所得", (amt, half), idx[0] if len(idx) == 1 else None, c_txt, w, p_txt,
                  [] if len(idx) == 1 else [f"一致する選択肢が{len(idx)}個"])


def t_loan(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"住宅借入金の年末残高が([\d,]+)万円であり、控除率が([\d.]+)%であるとき、(?:控除額の計算上、)?控除額は", st)
    if not m:
        return None
    X, rate = num(m.group(1)), float(m.group(2))
    val = X * rate / 100
    choices = _choices(row)
    vals = [man_value(t) for t in choices]
    idx = _match_index(vals, val, 0.01)
    c_txt = f"住宅ローン控除の控除額＝住宅借入金等の年末残高×控除率＝{fmt_man(X)}×{fmt_num(rate)}％＝{fmt_man(val)}です。"
    mistakes = [("控除率を1.0％（2021年以前の居住の控除率）として計算した値です。現在の控除率は0.7％です。", X * 0.01),
                ("年末残高×控除率を10倍にした値で、％の計算を誤っています。", val * 10, False),
                ("控除率を6％と読み違えるなど、％の換算を誤った値です。", X * 0.06, False),
                ("1年分の控除額を13年分（新築住宅の控除期間）合計した値です。問われているのはその年の控除額です。", val * 13)]
    if val > 9.75:
        mistakes.append(("所得税から控除しきれない分を住民税から控除する場合の上限額（最高9.75万円）です。問われているのは控除額そのものです。", 9.75))
    w = _wrong_notes(choices, vals, idx[0] if idx else 0, mistakes, 0.01, f"誤りです。控除額は{fmt_man(X)}×{fmt_num(rate)}％＝{fmt_man(val)}です。")
    p_txt = "住宅ローン控除＝年末残高（借入限度額まで）×0.7％。控除しきれない分は翌年度の住民税から控除（上限あり）。"
    return Result("住宅ローン控除額", val, idx[0] if len(idx) == 1 else None, c_txt, w, p_txt,
                  [] if len(idx) == 1 else [f"一致する選択肢が{len(idx)}個"])


def _simple(row: dict, kind: str, val: float, c_txt: str, mistakes: list[tuple[str, float]], fallback: str, p_txt: str,
            *, parse=None, tol: float = 0.01, issues: list[str] | None = None) -> Result:
    choices = _choices(row)
    vals = [(parse or man_value)(t) for t in choices]
    idx = _match_index(vals, val, tol)
    w = _wrong_notes(choices, vals, idx[0] if idx else 0, mistakes, tol, fallback)
    iss = list(issues or [])
    if len(idx) != 1:
        iss.append(f"一致する選択肢が{len(idx)}個")
    return Result(kind, val, idx[0] if len(idx) == 1 else None, c_txt, w, p_txt, iss)


def t_disposable(row: dict) -> Result | None:
    st = flat(row["stem"])
    if "可処分所得" not in st:
        return None
    g = re.search(r"給与収入:([\d,]+)万円\(給与所得:([\d,]+)万円\)", st)
    t = re.search(r"所得税・住民税:([\d,]+)万円", st)
    si = re.search(r"社会保険料:([\d,]+)万円", st)
    li = re.search(r"生命保険料:([\d,]+)万円", st)
    if not (g and t and si):
        return None
    X, G, T, SI = num(g.group(1)), num(g.group(2)), num(t.group(1)), num(si.group(1))
    L = num(li.group(1)) if li else 0
    val = X - T - SI
    c_txt = (f"可処分所得＝年収（給与収入）－（所得税・住民税＋社会保険料）＝{fmt_man(X)}－{fmt_man(T)}－{fmt_man(SI)}＝{fmt_man(val)}です。"
             "生命保険料は家計の支出ですが、可処分所得の計算では差し引きません。")
    mistakes = [("給与収入ではなく給与所得から税金と社会保険料を差し引いた値です。出発点は給与収入（額面の年収）です。", G - T - SI)]
    if L:
        mistakes.append(("生命保険料も差し引いた値です。生命保険料は可処分所得の計算では差し引きません。", X - T - SI - L))
    mistakes += [("社会保険料を差し引いていない値です。", X - T), ("所得税・住民税を差し引いていない値です。", X - SI),
                 ("給与収入そのものです。税金と社会保険料を差し引きます。", X)]
    if L:
        mistakes.append(("給与収入から生命保険料だけを差し引いた値です。差し引くのは税金と社会保険料です。", X - L))
    return _simple(row, "可処分所得", val, c_txt, mistakes, f"誤りです。{fmt_man(X)}－{fmt_man(T)}－{fmt_man(SI)}＝{fmt_man(val)}です。",
                   "可処分所得＝年収－（所得税＋住民税＋社会保険料）。差し引くのは税金と社会保険料だけです。")


def t_gaisan(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"譲渡収入金額が([\d,]+)万円であり、譲渡した土地の取得費が不明である場合、概算取得費", st)
    if not m:
        return None
    X = num(m.group(1))
    val = X * 0.05
    c_txt = f"取得費が不明な場合、譲渡収入金額の5％相当額を概算取得費とすることができます。{fmt_man(X)}×5％＝{fmt_man(val)}です。"
    mistakes = [("譲渡収入金額の10％で計算した値です。概算取得費は5％です。", X * 0.10),
                ("譲渡収入金額の20％で計算した値です。概算取得費は5％です。", X * 0.20, False),
                ("譲渡収入金額の15％で計算した値です。概算取得費は5％です。", X * 0.15, False),
                ("譲渡収入金額から概算取得費（5％）を差し引いた残り（95％）です。問われているのは概算取得費そのものです。", X * 0.95)]
    return _simple(row, "概算取得費", val, c_txt, mistakes, f"誤りです。概算取得費は{fmt_man(X)}×5％＝{fmt_man(val)}です。",
                   "概算取得費＝譲渡収入金額×5％。実際の取得費が5％より少ない場合にも使えます。")


def t_shokibo(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"宅地\(評価額([\d,億万]+円)\)が「小規模宅地等の特例」における(特定居住用|特定事業用|貸付事業用)宅地等に該当し、([\d,]+)m2までの部分について評価額の(\d+)%を減額できる場合、相続税の課税価格から減額できる金額", st)
    if not m:
        return None
    V = man_value(m.group(1))
    kind_name, area, r = m.group(2), m.group(3), int(m.group(4)) / 100
    val = V * r
    c_txt = (f"{kind_name}宅地等は{area}㎡までの部分について評価額の{int(r * 100)}％を減額できます。減額できる金額は{fmt_man(V)}×{int(r * 100)}％＝{fmt_man(val)}です"
             f"（課税価格に算入されるのは残りの{fmt_man(V - val)}）。")
    other = 0.5 if r == 0.8 else 0.8
    mistakes = [(f"減額した後に課税価格に算入される金額（評価額の{int((1 - r) * 100)}％）です。問われているのは減額できる金額です。", V * (1 - r)),
                ("評価額そのものです。減額できるのは評価額の一定割合です。", V),
                (f"減額割合を{int(other * 100)}％で計算した値です。{kind_name}宅地等の減額割合は{int(r * 100)}％です。", V * other)]
    return _simple(row, "小規模宅地等の特例", val, c_txt, mistakes, f"誤りです。{fmt_man(V)}×{int(r * 100)}％＝{fmt_man(val)}です。",
                   "小規模宅地等の特例：特定居住用＝330㎡・80％、特定事業用＝400㎡・80％、貸付事業用＝200㎡・50％。")


def t_jishin(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"年間((?:\d+万)?(?:[\d,]+)?円)の地震保険料を支払った場合、地震保険料控除として控除できる金額", st)
    if not m:
        return None
    P = man_value(m.group(1))
    if P is None:
        return None
    val = min(P, 5)
    c_txt = (f"所得税の地震保険料控除は、支払った保険料の全額が控除額になり、上限は5万円です。支払保険料{fmt_man(P)}は"
             + ("上限以内なので、全額の" if P <= 5 else "上限を超えるので、") + f"{fmt_man(val)}が控除額です。")
    mistakes = [("支払保険料の2分の1にした値です。2分の1になるのは住民税の地震保険料控除（上限2.5万円）です。", P / 2),
                ("上限の5万円です。支払保険料が5万円以下なら全額が控除額です。", 5),
                ("支払保険料の全額です。所得税の控除額の上限は5万円です。", P)]
    return _simple(row, "地震保険料控除", val, c_txt, mistakes, f"誤りです。控除額は{fmt_man(val)}です。",
                   "地震保険料控除：所得税＝全額・上限5万円、住民税＝2分の1・上限2.5万円。")


def t_kiso(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"法定相続人は.*?\(計(\d+)人\)である場合、相続税の基礎控除額", st)
    if not m:
        return None
    n = int(m.group(1))
    val = 3000 + 600 * n
    c_txt = f"遺産に係る基礎控除額＝3,000万円＋600万円×法定相続人の数＝3,000万円＋600万円×{n}人＝{fmt_man(val)}です。"
    mistakes = [(f"法定相続人を{n - 1}人として計算した値です。", 3000 + 600 * (n - 1)),
                (f"法定相続人を{n + 1}人として計算した値です。", 3000 + 600 * (n + 1)),
                ("改正前（2014年まで）の算式5,000万円＋1,000万円×人数の定額部分です。", 5000)]
    return _simple(row, "相続税の基礎控除額", val, c_txt, mistakes, f"誤りです。3,000万円＋600万円×{n}人＝{fmt_man(val)}です。",
                   "基礎控除＝3,000万円＋600万円×法定相続人の数。相続放棄をした人も数に含め、普通養子は実子がいれば1人・いなければ2人まで。")


def _pct_value(t: str) -> float | None:
    return first_number(t)


def t_kuriage(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"(\d+)歳(\d+)カ月で老齢基礎年金の繰上げ支給の請求をし、支給開始を(\d+)カ月繰り上げた", st)
    k = "繰上げ"
    if not m:
        m = re.search(r"(\d+)歳(\d+)カ月で老齢基礎年金の繰下げ支給の申出をし、支給開始を(\d+)カ月繰り下げた", st)
        k = "繰下げ"
    if not m:
        return None
    age_y, age_m, months = int(m.group(1)), int(m.group(2)), int(m.group(3))
    implied = abs(65 * 12 - (age_y * 12 + age_m))
    issues = [] if implied == months else [f"年齢{age_y}歳{age_m}カ月と月数{months}カ月が矛盾（年齢から計算すると{implied}カ月）"]
    rate = 0.4 if k == "繰上げ" else 0.7
    val = round(rate * months, 1)
    if k == "繰上げ":
        c_txt = f"繰上げ受給の減額率は、1カ月当たり0.4％です（1962年4月2日以後生まれ）。{age_y}歳{age_m}カ月から65歳までは{months}カ月なので、0.4％×{months}カ月＝{val}％の減額です。減額は一生続きます。"
        mistakes = [("1カ月当たり0.5％（1962年4月1日以前生まれの人の減額率）で計算した値です。", 0.5 * months),
                    ("1カ月当たり0.7％（繰下げの増額率）で計算した値です。", 0.7 * months),
                    ("60歳で繰り上げた場合の最大の減額率（0.4％×60カ月）です。", 24.0),
                    ("繰り上げた月数をそのまま％にした値です。", float(months))]
        p_txt = "繰上げ＝1カ月0.4％減額（最大60カ月で24％）、繰下げ＝1カ月0.7％増額（最大120カ月で84％）。"
    else:
        c_txt = f"繰下げ受給の増額率は、1カ月当たり0.7％です。65歳から{age_y}歳{age_m}カ月までは{months}カ月なので、0.7％×{months}カ月＝{val}％の増額です。増額は一生続きます。"
        mistakes = [("1カ月当たり0.4％（繰上げの減額率）で計算した値です。", 0.4 * months),
                    ("70歳まで60カ月繰り下げた場合の増額率（0.7％×60カ月）です。", 42.0),
                    ("繰り下げた月数をそのまま％にした値です。", float(months))]
        p_txt = "繰下げ＝1カ月0.7％増額で75歳まで（最大84％）。繰上げ＝1カ月0.4％減額。"
    return _simple(row, f"老齢基礎年金の{k}", val, c_txt, mistakes, f"誤りです。{rate}％×{months}カ月＝{val}％です。", p_txt,
                   parse=_pct_value, tol=0.051, issues=issues)


def t_fuka(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"付加保険料に係る保険料納付済期間が(\d+)カ月である者が、65歳から老齢基礎年金を受給する場合、?の?付加年金の年額", st)
    if not m:
        return None
    n = int(m.group(1))
    val = 200 * n
    c_txt = f"付加年金の年額＝200円×付加保険料納付済期間の月数＝200円×{n}カ月＝{val:,}円です。"
    mistakes = [("400円（毎月の付加保険料の額）×月数で計算した値です。受け取る付加年金は200円×月数です。", 400 * n),
                ("800円×月数で計算した値です。", 800 * n, False),
                ("200円×月数を月額と考えて12倍した値です。200円×納付月数がそのまま付加年金の年額です。", 200 * n * 12)]
    if n % 12 == 0 or (200 * n / 12) == int(200 * n / 12):
        mistakes.append((f"月数ではなく年数（{fmt_num(n / 12)}年）に200円を掛けた値です。付加年金は200円×納付月数です。", 200 * n / 12))
    return _simple(row, "付加年金", val, c_txt, mistakes, f"誤りです。200円×{n}カ月＝{val:,}円です。",
                   "付加年金：納める付加保険料は月400円、受け取る付加年金は200円×納付月数（年額）。2年受け取れば元が取れます。",
                   parse=first_number, tol=0.5)


def t_area(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"([\d,]+)m2の土地に建築面積([\d,]+)m2、延べ面積([\d,]+)m2の.*?(建蔽率|容積率)は", st)
    if not m:
        return None
    A, B, F, k = num(m.group(1)), num(m.group(2)), num(m.group(3)), m.group(4)
    kv, ov = (B / A * 100, F / A * 100) if k == "建蔽率" else (F / A * 100, B / A * 100)
    if k == "建蔽率":
        c_txt = f"建蔽率＝建築面積÷敷地面積×100＝{fmt_num(B)}㎡÷{fmt_num(A)}㎡×100＝{fmt_num(kv)}％です。"
        mistakes = [("延べ面積÷敷地面積で求めた容積率です。建蔽率は建築面積で計算します。", ov)]
    else:
        c_txt = f"容積率＝延べ面積÷敷地面積×100＝{fmt_num(F)}㎡÷{fmt_num(A)}㎡×100＝{fmt_num(kv)}％です。"
        mistakes = [("建築面積÷敷地面積で求めた建蔽率です。容積率は延べ面積で計算します。", ov)]
    mistakes.append(("延べ面積÷建築面積の値で、敷地面積に対する割合ではありません。", F / B * 100))
    mistakes.append((f"敷地面積÷{'建築面積' if k == '建蔽率' else '延べ面積'}で、分母と分子が逆です。", A / (B if k == "建蔽率" else F) * 100))
    return _simple(row, k, kv, c_txt, mistakes, f"誤りです。正しくは{fmt_num(kv)}％です。",
                   "建蔽率＝建築面積÷敷地面積（建物の1階部分の広さ）、容積率＝延べ面積÷敷地面積（全フロアの合計）。",
                   parse=_pct_value, tol=0.051)


def t_tetsuke(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"売主が([\d,]+)万円の解約手付を受領した場合、売主は、買主が契約の履行に着手するまでは、買主に\(\)を現実に提供", st)
    if not m:
        return None
    X = num(m.group(1))
    val = X * 2
    c_txt = (f"解約手付が交付された場合、相手方が履行に着手するまでは、買主は手付を放棄して、売主は手付の倍額を現実に提供して契約を解除できます。"
             f"売主は受け取った手付{fmt_man(X)}の倍額、{fmt_man(val)}を提供します。")
    mistakes = [("受け取った手付をそのまま返すだけの金額です。売主は倍額を提供する必要があります。", X),
                ("手付の3倍の金額です。売主が提供するのは倍額です。", X * 3)]
    return _simple(row, "解約手付", val, c_txt, mistakes, f"誤りです。手付{fmt_man(X)}の倍額は{fmt_man(val)}です。",
                   "手付解除：買主＝手付を放棄、売主＝手付の倍額を現実に提供。いずれも相手方が履行に着手するまで。")


# ---------------------------------------------------------------- 過去問の解説の再利用
PAST_CSV = ROOT / "data" / "past_questions.csv"
MANUAL_DIR = ROOT / "data" / "fp3_practice_explanations"


def _key(t: str) -> str:
    return re.sub(r"\s+", "", z2h(t))


def _parse_notes(raw: str) -> dict[int, str]:
    out: dict[int, str] = {}
    for chunk in (raw or "").split(";"):
        m = re.match(r"^(\d+):(.+)$", chunk.strip(), re.S)
        if m:
            out[int(m.group(1))] = m.group(2).strip()
    return out


def load_past_index() -> list[dict]:
    import difflib  # noqa: F401
    with PAST_CSV.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    out = []
    for r in rows:
        if not r.get("explanation_correct"):
            continue
        out.append({
            "row": r,
            "stem": _key(r["stem"]),
            "choices": [_key(r.get(f"choice_{i}", "")) for i in range(1, 5) if r.get(f"choice_{i}", "").strip()],
            "notes": _parse_notes(r.get("explanation_choices", "")),
        })
    return out


def load_manual() -> dict[int, dict]:
    """data/fp3_practice_explanations/*.py の EXPL（キー＝実践演習の問番）。
    c・p を省略した場合は過去問から引き継ぎ、w は選択肢番号ごとに上書きする。"""
    import importlib.util
    out: dict[int, dict] = {}
    for path in sorted(MANUAL_DIR.glob("*.py")):
        spec = importlib.util.spec_from_file_location(f"fp3prac_{path.stem}", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        out.update(mod.EXPL)
    return out


def reuse_from_past(row: dict, past_idx: list[dict], manual: dict) -> tuple[Result | None, list[str]]:
    import difflib
    qno = int(row["question_no"])
    pc = [_key(row.get(f"choice_{i}", "")) for i in range(1, 5) if row.get(f"choice_{i}", "").strip()]
    st = _key(row["stem"])
    correct = int(row["correct"])
    best = None
    best_score = None
    for p in past_idx:
        sim = difflib.SequenceMatcher(None, st, p["stem"]).ratio()
        common = len(set(pc) & set(p["choices"]))
        score = (sim >= 0.6, common, sim)  # 問題文が似ている中で、選択肢の一致数が多い過去問を優先
        if best_score is None or score > best_score:
            best_score, best = score, (sim, p)
    man = manual.get(qno, {})
    issues: list[str] = []
    c_txt = man.get("c")
    p_txt = man.get("p")
    w: dict[int, str] = {}
    if best and best[0] >= 0.6:
        p = best[1]
        pr = p["row"]
        pcorrect = int(pr["correct"])
        same_correct = pc[correct - 1] == p["choices"][pcorrect - 1] if pcorrect - 1 < len(p["choices"]) else False
        same_order = pc == p["choices"]
        if c_txt is None:
            if same_correct and (same_order or not re.search(r"(?<![\d.,])[1-4](?:の|は|と)", pr["explanation_correct"])):
                c_txt = pr["explanation_correct"]
            else:
                issues.append("正解の理由を過去問から引き継げません（正解肢の文言・番号が異なる）")
        if p_txt is None:
            p_txt = pr["explanation_point"]
        for i, t in enumerate(pc, start=1):
            if i == correct:
                continue
            if i in man.get("w", {}):
                w[i] = man["w"][i]
            elif t in p["choices"]:
                j = p["choices"].index(t) + 1
                if j in p["notes"]:
                    w[i] = p["notes"][j]
            if i not in w:
                issues.append(f"選択肢{i}の解説がありません（過去問にない選択肢）")
    else:
        w = dict(man.get("w", {}))
        if c_txt is None or p_txt is None or set(w) != {i for i in range(1, len(pc) + 1) if i != correct}:
            issues.append("対応する過去問がなく、手書きの解説も不足しています")
    if issues:
        return None, issues
    return Result("過去問の解説を再利用" if not man else "手書き・過去問の解説", None, correct, c_txt, w, p_txt), []


TYPES = (t_bond, t_portfolio, t_payout, t_ratio, t_gift, t_listed_stock, t_fund, t_land, t_retire, t_ichiji, t_loan,
         t_disposable, t_gaisan, t_shokibo, t_jishin, t_kiso, t_kuriage, t_fuka, t_area, t_tetsuke)


def review(row: dict) -> Result | None:
    for fn in TYPES:
        res = fn(row)
        if res is not None:
            return res
    return None


def main() -> int:
    write = "--write" in sys.argv[1:]
    check = "--check" in sys.argv[1:]
    with CSV_PATH.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        cols = list(reader.fieldnames or [])
        rows = list(reader)
    stats: dict[str, int] = {}
    problems: list[str] = []
    applied = 0
    unmatched = 0
    past_idx = load_past_index()
    manual = load_manual()
    pending: list[str] = []
    for row in rows:
        res = review(row)
        if res is None:
            res, miss = reuse_from_past(row, past_idx, manual)
            if res is None:
                unmatched += 1
                pending.append(f"第{row['question_no']}問: " + "／".join(miss))
                continue
        stats[res.kind] = stats.get(res.kind, 0) + 1
        qno = row.get("question_no") or row.get("﻿question_no")
        csv_correct = int(row["correct"])
        if res.correct_index is None or res.correct_index != csv_correct or res.issues:
            problems.append(f"第{qno}問 [{res.kind}] 計算上の正解={res.correct_index} CSV={csv_correct} {' '.join(res.issues)}")
            continue
        if write or check:
            before = {k: row.get(k, "") for k in ("explanation", "explanation_summary", "explanation_correct", "explanation_choices", "explanation_point")}
            row["explanation"] = "\n\n".join([
                f"正解は{csv_correct}です。",
                "【正解の理由】\n" + res.c,
                "【ほかの選択肢】\n" + "\n".join(f"（{k}）{v}" for k, v in sorted(res.w.items())),
                "【覚え方・注意点】\n" + res.p,
            ])
            row["explanation_summary"] = ""
            row["explanation_correct"] = res.c
            row["explanation_choices"] = ";".join(f"{k}:{v}" for k, v in sorted(res.w.items()))
            row["explanation_point"] = res.p
            if check and any(row.get(k, "") != v for k, v in before.items()):
                problems.append(f"第{qno}問: CSV の解説が正本（このツールの生成結果）と一致しません")
        applied += 1
    print("計算問題として検証:", sum(stats.values()), "問", stats)
    print("解説を作成した問:", applied, "／ 未対応:", unmatched)
    for p in pending:
        print("  *", p)
    print("正解の不一致・選択肢の重複など:", len(problems))
    for p in problems:
        print("  -", p)
    if check:
        return 1 if (problems or unmatched) else 0
    if write:
        with CSV_PATH.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
            w.writeheader()
            w.writerows(rows)
        print(f"書き込み: {CSV_PATH.relative_to(ROOT)}（{applied} 問）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
