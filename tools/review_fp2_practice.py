#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FP2級 実践演習（fp2/data/practice_questions.csv）の計算問題を検証し、誤りを直して解説を作り直す。

  python3 tools/review_fp2_practice.py            # 検証レポートのみ
  python3 tools/review_fp2_practice.py --fix      # 正解番号・選択肢・問題文の誤りを修正（CSV を書き換え）
  python3 tools/review_fp2_practice.py --write    # 検証に通った問の解説を CSV へ書き込む
  python3 tools/review_fp2_practice.py --check    # CSV が生成結果と一致するか確認のみ

FP2級の実践演習 550問は、学科の過去問19問をもとに数値を入れ替えた計算問題で、
正解そのものが誤っている問題が多数あった（例：生命保険料控除で上限4万円を超える正解、
固定長期適合率の定義が逆、仲介手数料・医療費控除・外貨預金利回りの計算誤り）。

--fix の修正方針:
  - 計算上の正解が別の選択肢と一致する → 正解番号を直す
  - 計算上の正解がどの選択肢とも一致しない → 正解番号の選択肢の数値を正しい値に直す
  - 問題文の定義や前提の誤り → FIXES_STEM の置換で直す
修正内容は docs/audit/fp2-practice-fixes.csv に記録する。
"""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import review_fp3_practice as rv  # noqa: E402
from review_fp3_practice import (  # noqa: E402
    Result, _choices, _match_index, _simple, _wrong_notes, close, first_number, flat, fmt_man, fmt_num,
    man_value, num, round_half_up, strip_marks, z2h,
)

CSV_PATH = ROOT / "fp2" / "data" / "practice_questions.csv"
KNOWLEDGE_EXPL = ROOT / "fp2" / "data" / "practice_explanations_knowledge.py"
FIX_LOG = ROOT / "docs" / "audit" / "fp2-practice-fixes.csv"

# 問題文の定義・前提の誤り（置換前, 置換後）
FIXES_STEM = [
    # 固定長期適合率の定義が逆数になっていた
    ("固定長期適合率＝（純資産＋固定負債）÷固定資産×100", "固定長期適合率＝固定資産÷（純資産＋固定負債）×100"),
    ("固定長期適合率=(純資産+固定負債)÷固定資産×100", "固定長期適合率=固定資産÷(純資産+固定負債)×100"),
    # 不動産所得と事業所得の損失を損益通算した結果は「不動産所得の金額」ではなく総所得金額
    ("損益通算後の不動産所得の金額は、", "総所得金額は、"),
]


def _decimals(choices: list[str]) -> int:
    ds = []
    for t in choices:
        m = re.search(r"\d[\d,]*\.(\d+)", flat(t))
        ds.append(len(m.group(1)) if m else 0)
    return max(ds) if ds else 0


def _pct_choices(row: dict, val: float, c_txt: str, mistakes, p_txt: str, kind: str, fallback: str,
                 issues: list[str] | None = None, formula: str = "") -> Result:
    choices = _choices(row)
    d = _decimals(choices)
    r = round_half_up(val, d)
    tol = 0.5 * 10 ** (-d) + 1e-9
    vals = [first_number(t) for t in choices]
    idx = _match_index(vals, r, tol)
    mk = [(m[0], round_half_up(m[1], d), *m[2:]) for m in mistakes]
    shown = f"{r:,.{d}f}％"
    if abs(val - r) > 1e-9:
        c_txt = c_txt.rstrip("。") + f"。表示単位（小数点以下{d}位）に合わせて四捨五入すると{shown}です。" if d else c_txt.rstrip("。") + f"。四捨五入すると{shown}です。"
    if formula:
        fallback = f"誤りです。{formula}＝{shown}（四捨五入後）で、この値にはなりません。" if abs(val - r) > 1e-9 else f"誤りです。{formula}＝{shown}で、この値にはなりません。"
    elif "正しくは" in fallback:
        fallback = fallback.split("正しくは")[0] + f"正しくは{shown}です。"
    w = _wrong_notes(choices, vals, idx[0] if idx else 0, mk, tol, fallback)
    iss = list(issues or [])
    if len(idx) != 1:
        iss.append(f"一致する選択肢が{len(idx)}個（計算値{r}）")
    res = Result(kind, r, idx[0] if len(idx) == 1 else None, c_txt, w, p_txt, iss)
    res.fmt = lambda v, d=d: f"{v:,.{d}f}％"  # type: ignore[attr-defined]
    return res


# ---------------------------------------------------------------- 新しい型
def f_fx(row: dict) -> Result | None:
    st = flat(row["stem"])
    if "米ドル建定期預金" not in st:
        return None
    m = re.search(r"([\d,]+)米ドルを預け入れ", st)
    rate = re.search(r"預金金利:([\d.]+)%", st)
    pre = re.search(r"預入時\.*TTS:([\d.]+)円TTB:([\d.]+)円", st)
    mat = re.search(r"満期時\.*TTS:([\d.]+)円TTB:([\d.]+)円", st)
    if not (m and rate and pre and mat):
        return None
    usd, r = num(m.group(1)), float(rate.group(1))
    s0, b0, s1, b1 = float(pre.group(1)), float(pre.group(2)), float(mat.group(1)), float(mat.group(2))
    cost = usd * s0
    back = usd * (1 + r / 100) * b1
    y = (back - cost) / cost * 100
    c_txt = (f"預入時は円を米ドルに換えるのでTTS（{fmt_num(s0)}円）を使います。{fmt_num(usd)}米ドル×{fmt_num(s0)}円＝{cost:,.0f}円。"
             f"満期時の元利合計は{fmt_num(usd)}米ドル×（1＋{fmt_num(r)}％）＝{fmt_num(usd * (1 + r / 100))}米ドルで、円に換えるのでTTB（{fmt_num(b1)}円）を使い、"
             f"{back:,.0f}円。利回り＝（{back:,.0f}円－{cost:,.0f}円）÷{cost:,.0f}円×100＝{fmt_num(y, 4)}…％です。")
    mk = [
        ("預入時・満期時ともにTTSを使った値です。満期時に円に換えるときはTTBです。", (usd * (1 + r / 100) * s1 - cost) / cost * 100),
        ("預入時にTTBを使った値です。円を米ドルに換えるときはTTSです。", (back - usd * b0) / (usd * b0) * 100),
        ("預入時にTTB、満期時にTTSを使った値で、両方のレートが逆です。", (usd * (1 + r / 100) * s1 - usd * b0) / (usd * b0) * 100),
        ("仲値など手数料を考慮しないレートで計算した値に近く、為替手数料を差し引いていません。",
         (usd * (1 + r / 100) * (s1 + b1) / 2 - usd * (s0 + b0) / 2) / (usd * (s0 + b0) / 2) * 100),
        ("預金金利だけを答えた値です。為替レートの変動も反映します。", r),
        ("満期時の受取額を元本の米ドルだけで計算し、利息を加えていない値です。満期時は元利合計を円に換えます。", (usd * b1 - cost) / cost * 100),
        (f"満期時も預入時のTTB（{fmt_num(b0)}円）で円に換えた値です。満期時は満期時のTTB（{fmt_num(b1)}円）を使います。", (usd * (1 + r / 100) * b0 - cost) / cost * 100),
    ]
    return _pct_choices(row, y, c_txt, mk,
                        "外貨預金の利回り：預入時（円→外貨）はTTS、満期時（外貨→円）はTTB。為替手数料の分だけ利回りが下がります。",
                        "外貨預金の利回り", f"誤りです。正しくは{fmt_num(y, 4)}％です。",
                        formula=f"（満期時の受取額{back:,.0f}円－預入時の払込額{cost:,.0f}円）÷{cost:,.0f}円×100")


def f_portfolio3(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"預金([\d.]+)%期待収益率([\d.]+)%債券([\d.]+)%期待収益率([\d.]+)%株式([\d.]+)%期待収益率([\d.]+)%", st)
    if not m:
        return None
    a, ra, b, rb, c, rc = map(float, m.groups())
    val = a * ra / 100 + b * rb / 100 + c * rc / 100
    c_txt = (f"期待収益率は、各資産の期待収益率を構成比で加重平均して求めます。預金{fmt_num(ra)}％×{fmt_num(a)}％＋債券{fmt_num(rb)}％×{fmt_num(b)}％"
             f"＋株式{fmt_num(rc)}％×{fmt_num(c)}％＝{fmt_num(a * ra / 100, 4)}％＋{fmt_num(b * rb / 100, 4)}％＋{fmt_num(c * rc / 100, 4)}％＝{fmt_num(val, 4)}％です。")
    mk = [("3資産の期待収益率を単純に平均した値です。構成比で重み付けをしていません。", (ra + rb + rc) / 3),
          ("株式の期待収益率×構成比だけを計算した値です。預金と債券の分も加えます。", c * rc / 100),
          ("株式の期待収益率そのものです。構成比で加重平均します。", rc),
          ("3資産の期待収益率を足しただけの値です。", ra + rb + rc, False),
          ("預金の分を加えていない値（債券と株式の分だけ）です。3資産すべてを加えます。", b * rb / 100 + c * rc / 100),
          ("債券と株式の構成比を取り違えた値です。各資産の期待収益率には、その資産の構成比を掛けます。", a * ra / 100 + c * rb / 100 + b * rc / 100),
          ("預金と株式の構成比を取り違えた値です。各資産の期待収益率には、その資産の構成比を掛けます。", c * ra / 100 + b * rb / 100 + a * rc / 100)]
    return _pct_choices(row, val, c_txt, mk,
                        "期待収益率＝Σ（各資産の期待収益率×構成比）。リスク（標準偏差）は加重平均以下になります。",
                        "ポートフォリオの期待収益率（3資産）", f"誤りです。正しくは{fmt_num(val, 4)}％です。",
                        formula=f"{fmt_num(ra)}％×{fmt_num(a)}％＋{fmt_num(rb)}％×{fmt_num(b)}％＋{fmt_num(rc)}％×{fmt_num(c)}％")


def f_bs(row: dict) -> Result | None:
    st = flat(row["stem"])
    if "貸借対照表" not in st:
        return None
    g = lambda lab: (num(mm.group(1)) if (mm := re.search(lab + r"([\d,]+)", st)) else None)  # noqa: E731
    if "流動比率" in st:
        ca, cl = g("流動資産"), g("流動負債")
        if ca is None or cl is None:
            return None
        val = ca / cl * 100
        c_txt = f"流動比率＝流動資産÷流動負債×100＝{fmt_num(ca)}÷{fmt_num(cl)}×100＝{fmt_num(val, 3)}％です。短期の支払能力を示し、高いほど安全性が高いと判断します。"
        fa, fl, qa = g("固定資産"), g("固定負債"), g("当座資産")
        mk = [("流動負債÷流動資産で、分母と分子が逆です。", cl / ca * 100)]
        if qa is not None:
            mk.append(("当座資産÷流動負債で求めた当座比率です。流動比率の分子は流動資産全体です。", qa / cl * 100))
        if fl is not None:
            mk.append(("流動資産を負債合計（流動負債＋固定負債）で割った値です。流動比率の分母は流動負債だけです。", ca / (cl + fl) * 100))
        if fa is not None:
            mk.append(("固定資産÷流動負債で求めた値です。流動比率の分子は流動資産です。", fa / cl * 100))
            mk.append(("流動資産÷総資産（流動資産＋固定資産）で求めた値です。流動比率は流動負債で割ります。", ca / (ca + fa) * 100))
            mk.append(("総資産（流動資産＋固定資産）÷流動負債で求めた値です。流動比率の分子は流動資産だけです。", (ca + fa) / cl * 100))
        formula = f"流動資産{fmt_num(ca)}÷流動負債{fmt_num(cl)}×100"
        kind, p = "流動比率", "流動比率＝流動資産÷流動負債（高いほど良い）、当座比率＝当座資産÷流動負債、固定比率＝固定資産÷自己資本（低いほど良い）。"
    elif "固定長期適合率" in st:
        fa, fl, na = g("固定資産"), g("固定負債"), g("純資産")
        if None in (fa, fl, na):
            return None
        val = fa / (na + fl) * 100
        c_txt = (f"固定長期適合率＝固定資産÷（純資産＋固定負債）×100＝{fmt_num(fa)}÷（{fmt_num(na)}＋{fmt_num(fl)}）×100＝{fmt_num(val, 3)}％です。"
                 "固定資産が長期の資金（自己資本と固定負債）でどれだけまかなわれているかを示し、100％以下が望ましいとされます。")
        cl = g("流動負債")
        mk = [("（純資産＋固定負債）÷固定資産で、分母と分子が逆です。", (na + fl) / fa * 100),
              ("固定資産÷純資産で求めた固定比率です。固定長期適合率は分母に固定負債も加えます。", fa / na * 100),
              ("固定資産÷固定負債で求めた値です。分母には純資産と固定負債の両方を使います。", fa / fl * 100)]
        if cl is not None:
            mk.append(("分母に流動負債まで加えた値（固定資産÷（純資産＋固定負債＋流動負債））です。分母は純資産と固定負債です。", fa / (na + fl + cl) * 100))
        formula = f"固定資産{fmt_num(fa)}÷（純資産{fmt_num(na)}＋固定負債{fmt_num(fl)}）×100"
        kind, p = "固定長期適合率", "固定比率＝固定資産÷自己資本、固定長期適合率＝固定資産÷（自己資本＋固定負債）。どちらも低いほど安全性が高い指標です。"
    elif "自己資本比率" in st:
        ta, na = g("総資産"), g("純資産")
        if ta is None or na is None:
            return None
        val = na / ta * 100
        c_txt = f"自己資本比率＝純資産（自己資本）÷総資産×100＝{fmt_num(na)}÷{fmt_num(ta)}×100＝{fmt_num(val, 3)}％です。"
        debt = g("負債合計") or (ta - na)
        mk = [("総資産÷純資産で、分母と分子が逆です。", ta / na * 100),
              (f"負債（{fmt_num(debt)}）÷総資産で求めた値です。自己資本比率の分子は純資産です。", debt / ta * 100),
              (f"純資産÷負債（{fmt_num(debt)}）で求めた値です。自己資本比率の分母は総資産です。", na / debt * 100),
              (f"負債（{fmt_num(debt)}）÷純資産で求めた負債比率です。自己資本比率は純資産÷総資産です。", debt / na * 100)]
        formula = f"純資産{fmt_num(na)}÷総資産{fmt_num(ta)}×100"
        if g("資本金"):
            mk.insert(0, (f"資本金（{fmt_num(g('資本金'))}）÷総資産で求めた値です。自己資本は資本金だけでなく純資産全体です。", g("資本金") / ta * 100))
        kind, p = "自己資本比率", "自己資本比率＝自己資本÷総資産。高いほど返済不要の資金が多く、財務の安全性が高いと判断します。"
    elif "自己資本当期純利益率" in st:
        na, ni = g("純資産"), g("当期純利益")
        if na is None or ni is None:
            return None
        val = ni / na * 100
        c_txt = f"自己資本当期純利益率（ROE）＝当期純利益÷純資産×100＝{fmt_num(ni)}÷{fmt_num(na)}×100＝{fmt_num(val, 3)}％です。"
        mk = []
        formula = f"当期純利益{fmt_num(ni)}÷純資産{fmt_num(na)}×100"
        if g("総資産"):
            ta = g("総資産")
            mk.append(("当期純利益÷総資産で求めた総資産利益率（ROA）です。ROEの分母は純資産です。", ni / ta * 100))
            mk.append((f"当期純利益÷負債（総資産－純資産＝{fmt_num(ta - na)}）で求めた値です。ROEの分母は純資産です。", ni / (ta - na) * 100))
            mk.append(("純資産÷総資産で求めた自己資本比率です。ROEは当期純利益÷純資産です。", na / ta * 100))
        kind, p = "ROE（貸借対照表）", "ROE＝当期純利益÷自己資本、ROA＝当期純利益÷総資産。"
    else:
        return None
    return _pct_choices(row, val, c_txt, mk, p, kind, f"誤りです。正しくは{fmt_num(val, 3)}％です。", formula=formula)


NEW_TABLE = [(2, lambda x: x), (4, lambda x: x / 2 + 1), (8, lambda x: x / 4 + 2), (1e9, lambda x: 4)]
OLD_TABLE = [(2.5, lambda x: x), (5, lambda x: x / 2 + 1.25), (10, lambda x: x / 4 + 2.5), (1e9, lambda x: 5)]
# 住民税の控除額（誤答の候補に使う）
RES_NEW_TABLE = [(1.2, lambda x: x), (3.2, lambda x: x / 2 + 0.6), (5.6, lambda x: x / 4 + 1.4), (1e9, lambda x: 2.8)]
RES_OLD_TABLE = [(1.5, lambda x: x), (4, lambda x: x / 2 + 0.75), (7, lambda x: x / 4 + 1.75), (1e9, lambda x: 3.5)]


def _ded(x: float, table) -> float:
    for lim, fn in table:
        if x <= lim:
            return fn(x)
    return 0


def _seiho_text(x: float, new: bool) -> str:
    if new:
        if x <= 2:
            return f"{fmt_num(x)}万円（2万円以下は全額）"
        if x <= 4:
            return f"{fmt_num(x)}万円×1/2＋1万円＝{fmt_num(_ded(x, NEW_TABLE))}万円"
        if x <= 8:
            return f"{fmt_num(x)}万円×1/4＋2万円＝{fmt_num(_ded(x, NEW_TABLE))}万円"
        return f"{fmt_num(x)}万円は8万円超なので上限の4万円"
    if x <= 2.5:
        return f"{fmt_num(x)}万円（2.5万円以下は全額）"
    if x <= 5:
        return f"{fmt_num(x)}万円×1/2＋1.25万円＝{fmt_num(_ded(x, OLD_TABLE))}万円"
    if x <= 10:
        return f"{fmt_num(x)}万円×1/4＋2.5万円＝{fmt_num(_ded(x, OLD_TABLE))}万円"
    return f"{fmt_num(x)}万円は10万円超なので上限の5万円"


def f_seiho(row: dict) -> Result | None:
    st = flat(row["stem"])
    if "保険料控除" not in st or "地震" in st:
        return None
    items: list[tuple[str, bool, float]] = []  # (区分, 新制度か, 金額)
    m = re.search(r"(\d{4})年\d+月\d+日(以後|以前)に締結した(一般の?生命保険|個人年金保険|介護医療保険)契約について、\d{4}年中に支払った(?:一般の?生命保険料|個人年金保険料|介護医療保険料)が([\d.]+)万円である場合", st)
    if m:
        cat = {"一般生命保険": "一般", "一般の生命保険": "一般", "個人年金保険": "個人年金", "介護医療保険": "介護医療"}[m.group(3)]
        items.append((cat, m.group(2) == "以後", float(m.group(4))))
    else:
        for new_flag, cat, amt in re.findall(r"(旧制度|新制度)の(一般生命保険料|個人年金保険料|介護医療保険料)([\d.]+)万円", st):
            items.append((cat.replace("生命保険料", "").replace("保険料", "") or "一般", new_flag == "新制度", float(amt)))
        mm = re.search(r"2012年1月1日以後に締結した生命保険契約について、\d{4}年中に支払った保険料が、(.+?)である場合", st)
        if mm:
            for cat, amt in re.findall(r"(一般生命保険料|個人年金保険料|介護医療保険料)([\d.]+)万円", mm.group(1)):
                items.append((cat.replace("生命保険料", "").replace("保険料", "") or "一般", True, float(amt)))
        if not items and "新制度の契約とする" in st:
            for cat, amt in re.findall(r"(一般生命保険料|個人年金保険料|介護医療保険料)([\d.]+)万円", st):
                items.append((cat.replace("生命保険料", "").replace("保険料", "") or "一般", True, float(amt)))
        mm = re.search(r"2011年12月31日以前に締結した(一般生命保険)契約と、2012年1月1日以後に締結した(介護医療保険)契約について、\d{4}年中に支払った保険料が、一般生命保険料([\d.]+)万円、介護医療保険料([\d.]+)万円", st)
        if mm:
            items = [("一般", False, float(mm.group(3))), ("介護医療", True, float(mm.group(4)))]
    if not items:
        return None
    by_cat: dict[str, list[tuple[bool, float]]] = {}
    for cat, new, amt in items:
        by_cat.setdefault(cat, []).append((new, amt))
    total = 0.0
    lines = []
    for cat, lst in by_cat.items():
        news = [a for n, a in lst if n]
        olds = [a for n, a in lst if not n]
        cand = []
        if olds:
            cand.append(("旧制度", _ded(sum(olds), OLD_TABLE)))
        if news:
            cand.append(("新制度", _ded(sum(news), NEW_TABLE)))
        if olds and news:
            cand.append(("新旧合算", min(_ded(sum(olds), OLD_TABLE) + _ded(sum(news), NEW_TABLE), 4)))
        best = max(cand, key=lambda x: x[1])
        total += best[1]
        parts = []
        if olds:
            parts.append("旧制度：" + _seiho_text(sum(olds), False))
        if news:
            parts.append("新制度：" + _seiho_text(sum(news), True))
        lines.append(f"{cat}の保険料（{'、'.join(parts)}）→ {fmt_num(best[1])}万円" + (f"（{best[0]}が有利）" if len(cand) > 1 else ""))
    total = min(total, 12)
    c_txt = ("生命保険料控除は区分（一般・個人年金・介護医療）ごとに計算します。新制度（2012年以後の契約）は所得税の上限が各4万円、"
             "旧制度（2011年以前の契約）は上限5万円です。" + "。".join(lines) + f"。控除額は{fmt_num(total)}万円です。")
    choices = _choices(row)
    vals = [man_value(t) for t in choices]
    idx = _match_index(vals, total, 0.001)
    amt_sum = sum(a for _, _, a in items)
    mk = [("支払った保険料をそのまま控除額とした値です。控除額には区分ごとの上限があります。", amt_sum),
          ("支払った保険料の2分の1にした値です。", amt_sum / 2),
          ("生命保険料控除全体の上限額（12万円）です。", 12.0)]
    if len(by_cat) > 1:
        mk.append(("区分ごとに分けず、保険料の合計額を1つの区分として計算した値です。控除額は区分ごとに計算して合計します。",
                   _ded(amt_sum, NEW_TABLE) if all(n for _, n, _ in items) else _ded(amt_sum, OLD_TABLE)))
        if all(n for _, n, _ in items):
            mk.append(("各区分を旧制度（上限5万円）の計算式で求めた値です。本問は新制度（2012年以後）の契約なので、各区分の上限は4万円です。",
                       min(sum(_ded(sum(a for _, _, a in [(c, n, a) for c, n, a in items if c == cat]), OLD_TABLE) for cat in by_cat), 12)))
    if len(items) == 1:
        cat0, new0, amt0 = items[0]
        alt = _ded(amt0, OLD_TABLE if new0 else NEW_TABLE)
        mk.append((f"{'旧制度（2011年以前の契約）' if new0 else '新制度（2012年以後の契約）'}の計算式で求めた値です。本問は{'新' if new0 else '旧'}制度の契約です。", alt))
        mk.append((f"{'旧制度の上限（5万円）' if new0 else '新制度の上限（4万円）'}です。本問は{'新制度で上限4万円' if new0 else '旧制度で上限5万円'}です。", 5.0 if new0 else 4.0))
        lo, hi, add = (4, 8, 2) if new0 else (5, 10, 2.5)
        if lo < amt0 <= hi:
            mk.append((f"支払保険料×1/4に{fmt_num(add)}万円を加えていない値です。{'4万円超8万円以下' if new0 else '5万円超10万円以下'}の部分は「×1/4＋{fmt_num(add)}万円」です。", amt0 / 4))
        mk.append((f"住民税の計算式で求めた値です（住民税の上限は{'2万8,000円' if new0 else '3万5,000円'}）。本問は所得税の控除額です。",
                   _ded(amt0, RES_NEW_TABLE if new0 else RES_OLD_TABLE)))
    w = _wrong_notes(choices, vals, idx[0] if idx else 0, mk, 0.001,
                     f"誤りです。{'、'.join(lines)}で、控除額は{fmt_num(total)}万円になります。")
    p_txt = "所得税：新制度は各区分4万円（8万円超で上限）、旧制度は5万円（10万円超で上限）、全体の上限12万円。同じ区分に新旧両方があれば有利な方法を選べます。"
    res = Result("生命保険料控除", total, idx[0] if len(idx) == 1 else None, c_txt, w, p_txt,
                 [] if len(idx) == 1 else [f"一致する選択肢が{len(idx)}個（計算値{total}万円）"])
    res.fmt = lambda v: f"{fmt_num(v)}万円"  # type: ignore[attr-defined]
    return res


def f_jishin2(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"年中に支払った地震保険料が([\d.]+)万円である場合、所得税における地震保険料控除の控除額", st)
    if not m:
        return None
    P = float(m.group(1))
    val = min(P, 5)
    c_txt = f"所得税の地震保険料控除は、支払った地震保険料の全額で、上限は5万円です。{fmt_num(P)}万円は" + ("上限以内なので" if P <= 5 else "上限を超えるので") + f"、控除額は{fmt_num(val)}万円です。"
    res = _simple(row, "地震保険料控除", val, c_txt,
                  [("支払保険料の2分の1にした値です（2分の1は住民税の計算方法で、上限2.5万円）。", P / 2),
                   ("支払った保険料の全額です。所得税の上限は5万円です。", P),
                   ("生命保険料控除（新制度）の上限で、地震保険料控除の上限ではありません。", 4),
                   ("住民税の地震保険料控除の上限（2.5万円）です。所得税の上限は5万円です。", 2.5)],
                  f"誤りです。控除額は{fmt_num(val)}万円です。",
                  "地震保険料控除：所得税＝全額・上限5万円、住民税＝2分の1・上限2.5万円。")
    res.fmt = lambda v: f"{fmt_num(v)}万円"  # type: ignore[attr-defined]
    return res


def f_kiso2(row: dict) -> Result | None:
    st = flat(row["stem"])
    if "基礎控除額" not in st:
        return None
    m = re.search(r"法定相続人が配偶者(?:(\d+)人)?と子(\d+)人", st)
    if not m:
        return None
    n = 1 + int(m.group(2))
    val = 3000 + 600 * n
    c_txt = f"遺産に係る基礎控除額＝3,000万円＋600万円×法定相続人の数です。法定相続人は配偶者1人と子{n - 1}人の{n}人なので、3,000万円＋600万円×{n}人＝{fmt_man(val)}です。"
    res = _simple(row, "相続税の基礎控除額", val, c_txt,
                  [("配偶者を数に含めずに計算した値です。", 3000 + 600 * (n - 1)),
                   (f"法定相続人を{n + 1}人として計算した値です。", 3000 + 600 * (n + 1)),
                   (f"2014年までの旧基礎控除（5,000万円＋1,000万円×法定相続人の数）で計算した値です。", 5000 + 1000 * n),
                   ("定額部分の3,000万円を加えていない値（600万円×法定相続人の数）です。", 600 * n)],
                  f"誤りです。3,000万円＋600万円×{n}人＝{fmt_man(val)}です。",
                  "基礎控除＝3,000万円＋600万円×法定相続人の数。相続放棄をした人も数に含め、普通養子は実子がいれば1人・いなければ2人まで。")
    res.fmt = fmt_man  # type: ignore[attr-defined]
    return res


def f_area2(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"敷地面積([\d,]+)m2の土地に、(?:建築面積([\d,]+)m2)?、?(?:延べ面積([\d,]+)m2)?の(?:\d+階建ての)?建築物を建築する場合の(建ぺい率|容積率)", st)
    if not m or not (m.group(2) or m.group(3)):
        return None
    A, k = num(m.group(1)), m.group(4)
    BA = num(m.group(2)) if m.group(2) else None
    FA = num(m.group(3)) if m.group(3) else None
    kind_area, X, other = ("建築面積", BA, FA) if k == "建ぺい率" else ("延べ面積", FA, BA)
    if X is None:
        return None
    val = X / A * 100
    c_txt = f"{k}＝{kind_area}÷敷地面積×100＝{fmt_num(X)}㎡÷{fmt_num(A)}㎡×100＝{fmt_num(val, 3)}％です。"
    mk = [(f"敷地面積÷{kind_area}で、分母と分子が逆です。", A / X * 100)]
    if other is not None:
        o_name, o_k = ("延べ面積", "容積率") if k == "建ぺい率" else ("建築面積", "建ぺい率")
        c_txt += f"{o_name}{fmt_num(other)}㎡は{o_k}の計算に使う数値で、{k}には使いません。"
        mk.append((f"{o_name}÷敷地面積で求めた{o_k}です。{k}は{kind_area}で計算します。", other / A * 100))
        mk.append((f"{kind_area}÷{o_name}で求めた値です。{k}の分母は敷地面積です。", X / other * 100))
        if BA is not None and FA is not None and FA > BA:
            mk.append((f"延べ面積から建築面積を差し引いた2階部分の床面積（{fmt_num(FA - BA)}㎡）だけで計算した値です。{k}は{kind_area}÷敷地面積です。", (FA - BA) / A * 100))
    return _pct_choices(row, val, c_txt, mk,
                        "建ぺい率＝建築面積÷敷地面積、容積率＝延べ面積÷敷地面積。", k, f"誤りです。正しくは{fmt_num(val, 3)}％です。",
                        formula=f"{kind_area}{fmt_num(X)}㎡÷敷地面積{fmt_num(A)}㎡×100")


def f_gift1(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"暦年課税により(\S{1,3}?)から現金([\d,]+)万円の贈与を受けた場合の贈与税の課税価格", st)
    if not m:
        return None
    who, X = m.group(1), num(m.group(2))
    val = max(X - 110, 0)
    c_txt = f"暦年課税の贈与税の課税価格（基礎控除後）は、1年間に受けた贈与の合計額から基礎控除110万円を差し引いた額です。{fmt_man(X)}－110万円＝{fmt_man(val)}です。贈与者が{who}でも基礎控除の額は変わりません。"
    res = _simple(row, "贈与税の課税価格", val, c_txt,
                  [("基礎控除を差し引く前の贈与額です。", X), ("基礎控除額110万円そのものです。", 110),
                   ("基礎控除を100万円として差し引いた値です。基礎控除は110万円です。", X - 100),
                   ("基礎控除を120万円として差し引いた値です。", X - 120)],
                  f"誤りです。{fmt_man(X)}－110万円＝{fmt_man(val)}です。",
                  "暦年課税の基礎控除は受贈者1人につき年110万円。特例税率は直系尊属から18歳以上への贈与、それ以外（兄弟・おじ・おばなど）は一般税率。")
    res.fmt = fmt_man  # type: ignore[attr-defined]
    return res


def f_stock2(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"([A-Z])年(\d+)月(\d+)日\(.\)に死亡した被相続人が所有していた上場株式", st)
    if not m:
        return None
    Y, dm, dd = m.group(1), int(m.group(2)), int(m.group(3))
    avgs = {int(a): num(b) for a, b in re.findall(Y + r"年(\d+)月の毎日の最終価格の月平均額:([\d,]+)円", st)}
    days = {(int(a), int(b)): num(c) for a, b, c in re.findall(Y + r"年(\d+)月(\d+)日\(.\)の最終価格:([\d,]+)円", st)}
    issues = []
    cands = {}
    if (dm, dd) in days:
        cands["死亡した日の終値"] = days[(dm, dd)]
    else:
        issues.append("死亡日の終値が資料にない")
    for off, lab in ((0, "死亡した月の月平均額"), (1, "前月の月平均額"), (2, "前々月の月平均額")):
        mo = (dm - off - 1) % 12 + 1
        if mo in avgs:
            cands[f"{lab}（{mo}月）"] = avgs[mo]
        else:
            issues.append(f"{lab}（{mo}月）が資料にない")
    val = min(cands.values())
    c_txt = ("上場株式の相続税評価額は、①死亡した日の終値、②死亡した月の月平均額、③前月の月平均額、④前々月の月平均額のうち最も低い価額です。"
             + "、".join(f"{k}{fmt_num(v)}円" for k, v in cands.items()) + f"のうち、最も低い{fmt_num(val)}円が評価額です。")
    other = []
    for (mo, d), v in days.items():
        if (mo, d) != (dm, dd):
            other.append((f"{mo}月{d}日の終値で、死亡した日の終値ではないため比較の対象になりません。", v))
    for mo, v in avgs.items():
        if not any(f"（{mo}月）" in k for k in cands):
            other.append((f"{mo}月の月平均額で、死亡した月の前々月より前の月なので比較の対象になりません。", v))
    mk = [(f"{k}です。4つの価額のうち最も低いものを選ぶので評価額にはなりません。", v) for k, v in cands.items() if v != val] + other
    res = _simple(row, "上場株式の相続税評価", val, c_txt, mk, f"誤りです。評価額は{fmt_num(val)}円です。",
                  "上場株式は「死亡日の終値」「死亡月・前月・前々月の月平均」の4つから最も低い価額。それより前の月や、死亡日以外の日の終値は使いません。",
                  parse=first_number, tol=0.5, issues=issues)
    res.fmt = lambda v: f"{v:,.0f}円"  # type: ignore[attr-defined]
    return res


def f_medical(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"総所得金額が([\d,]+)万円、医療費として実際に支払った金額が([\d,.]+)万円、その補填として受け取った保険金が([\d,.]+)万円であるとき、医療費控除額", st)
    if not m:
        return None
    T, P, H = (num(x) for x in m.groups())
    th = min(10, T * 0.05)
    val = min(max(P - H - th, 0), 200)
    c_txt = (f"医療費控除額＝（実際に支払った医療費－保険金などで補填される金額）－10万円（総所得金額等が200万円未満なら総所得金額等の5％）です。"
             f"総所得金額{fmt_man(T)}なので差し引く額は{fmt_man(th)}。（{fmt_man(P)}－{fmt_man(H)}）－{fmt_man(th)}＝{fmt_man(val)}です（上限200万円）。")
    res = _simple(row, "医療費控除", val, c_txt,
                  [("補填された保険金を差し引いていない値です。", P - th),
                   ("10万円を差し引いていない値です。", P - H),
                   ("10万円を2回差し引くなど、差し引く額を誤った値です。", P - H - 2 * th, False),
                   *([(f"総所得金額の5％（{fmt_man(T * 0.05)}）を差し引いた値です。5％を使うのは総所得金額等が200万円未満の場合で、本問は10万円を差し引きます。", P - H - T * 0.05)] if T >= 200 else []),
                   *([(f"10万円を差し引いた値です。総所得金額等が200万円未満なので、10万円ではなく総所得金額等の5％（{fmt_man(th)}）を差し引きます。", P - H - 10)] if T < 200 else []),
                   (f"10万円と総所得金額の5％（{fmt_man(T * 0.05)}）の両方を差し引いた値です。差し引くのは、10万円と総所得金額等の5％のいずれか低い方だけです。", P - H - 10 - T * 0.05),
                   ("支払った医療費そのものです。保険金の補填額と10万円を差し引きます。", P)],
                  f"誤りです。（{fmt_man(P)}－{fmt_man(H)}）－{fmt_man(th)}＝{fmt_man(val)}で、この金額にはなりません。",
                  "医療費控除＝（支払った医療費－保険金等の補填額）－10万円（総所得金額等200万円未満は5％）、上限200万円。年末調整では受けられず確定申告が必要です。")
    res.fmt = fmt_man  # type: ignore[attr-defined]
    return res


def f_total_income(row: dict) -> Result | None:
    st = flat(row["stem"])
    if "総所得金額" not in st:
        return None
    parts = re.findall(r"(給与所得|不動産所得|事業所得|配当所得|公的年金等の雑所得|株式等の譲渡所得|総合課税の短期譲渡所得|譲渡所得)の金額が(▲?)([\d,]+)万円", st)
    if not parts:
        return None
    ij = re.search(r"一時所得の金額\(特別控除後\)が([\d,]+)万円", st)
    IJ = num(ij.group(1)) if ij else 0
    issues = []
    total = 0.0
    lines = []
    for kind, neg, amt in parts:
        v = -num(amt) if neg else num(amt)
        if kind == "株式等の譲渡所得":
            lines.append(f"株式等の譲渡所得{fmt_man(v)}は申告分離課税なので総所得金額には含めない")
            continue
        if kind == "譲渡所得":
            issues.append("譲渡所得の種類（分離課税か総合課税か、短期か長期か）が不明")
        total += v
        lines.append(f"{kind}{'▲' if v < 0 else ''}{fmt_man(abs(v))}")
    if IJ:
        total += IJ / 2
        lines.append(f"一時所得は2分の1の{fmt_man(IJ / 2)}を算入")
    kind_txt = "総所得金額"
    c_txt = f"{kind_txt}は、総合課税の所得を合計（損失は損益通算）して求めます。" + "、".join(lines) + f"。合計は{fmt_man(total)}です。"
    if any(k == "事業所得" for k, n, a in parts if n):
        c_txt += "事業所得の損失は、他の所得と損益通算できます。"
    vals_all = [num(a) * (-1 if n else 1) for k, n, a in parts]
    mk = [("損失を差し引かずに合計した値です。事業所得の損失は損益通算できます。", sum(abs(x) for x in vals_all) + IJ / 2)]
    if any(k == "株式等の譲渡所得" for k, n, a in parts):
        mk.insert(0, ("株式等の譲渡所得を加えた値です。上場株式等の譲渡所得は申告分離課税で、総所得金額には含めません。", sum(vals_all) + IJ / 2))
    if IJ:
        mk.insert(0, (f"一時所得{fmt_man(IJ)}を全額加えた値です。総所得金額に算入するのは一時所得の2分の1です。", total + IJ / 2))
        mk.insert(1, ("一時所得を加えていない値です。一時所得は2分の1を総所得金額に算入します。", total - IJ / 2))
    mk += [(f"{k}だけの金額です。ほかの総合課税の所得も合計します。", abs(num(a))) for k, n, a in parts]
    res = _simple(row, "総所得金額", total, c_txt, mk, f"誤りです。総合課税の所得を合計すると{'＋'.join(lines)}＝{fmt_man(total)}で、この金額にはなりません。",
                  "総所得金額は総合課税の所得の合計。上場株式等の譲渡所得・土地建物の譲渡所得・退職所得・山林所得は分離課税で含めません。一時所得・総合課税の長期譲渡所得は2分の1を算入します。",
                  issues=issues)
    res.fmt = fmt_man  # type: ignore[attr-defined]
    return res


def f_yield(row: dict) -> Result | None:
    st = flat(row["stem"])
    if "利回り" not in st or "不動産" not in st and "マンション" not in st:
        return None
    price = re.search(r"((?:\d[\d,]*億)?(?:\d[\d,]*万)?円)で購入", st) or re.search(r"購入価格が((?:\d[\d,]*億)?(?:\d[\d,]*万)?円)", st)
    rent = re.search(r"年間賃料収入(?:\(経費控除前\))?が([\d,]+)万円", st)
    exp = re.search(r"(?:年間の管理費等および固定資産税|管理費等および固定資産税|年間経費)が([\d,]+)万円", st)
    cost = re.search(r"購入時の諸費用が([\d,]+)万円", st)
    C = num(cost.group(1)) if cost else None
    own = re.search(r"うち自己資金((?:\d[\d,]*億)?(?:\d[\d,]*万)?円)", st)
    Y = man_value(own.group(1)) if own else None
    if not (price and rent):
        return None
    P = man_value(price.group(1))
    R = num(rent.group(1))
    if P is None:
        return None
    if "NOI" in st:
        E = num(exp.group(1)) if exp else 0
        val = (R - E) / P * 100
        c_txt = f"NOI利回り（純利回り）＝（年間賃料収入－年間の諸経費）÷購入価格×100＝（{fmt_man(R)}－{fmt_man(E)}）÷{fmt_man(P)}×100＝{fmt_num(val, 4)}％です。"
        mk = [("経費を差し引かずに求めた表面利回りです。NOI利回りは経費を差し引いた純収益で計算します。", R / P * 100)]
        if C:
            mk += [(f"購入価格に購入時の諸費用（{fmt_man(C)}）を加えた額で割った値です。本問のNOI利回りの分母は購入価格です。", (R - E) / (P + C) * 100),
                   (f"経費を差し引かず、さらに購入価格に諸費用（{fmt_man(C)}）を加えた額で割った値です。", R / (P + C) * 100)]
        if Y:
            mk += [(f"NOIを購入価格ではなく自己資金（{fmt_man(Y)}）で割った値です。NOI利回りの分母は購入価格です。", (R - E) / Y * 100),
                   (f"年間賃料収入を自己資金（{fmt_man(Y)}）で割った値です。NOI利回りは経費を差し引き、購入価格で割ります。", R / Y * 100)]
        formula = f"（賃料収入{fmt_man(R)}－経費{fmt_man(E)}）÷購入価格{fmt_man(P)}×100"
        kind = "NOI利回り"
    else:
        val = R / P * 100
        c_txt = f"表面利回り＝年間賃料収入÷購入価格×100＝{fmt_man(R)}÷{fmt_man(P)}×100＝{fmt_num(val, 4)}％です。"
        mk = []
        E = num(exp.group(1)) if exp else None
        if E:
            c_txt += f"表面利回りは経費を差し引く前の年間賃料収入で計算するので、年間経費{fmt_man(E)}は使いません。"
            mk.append((f"年間賃料収入から経費（{fmt_man(E)}）を差し引いて求めたNOI利回り（純利回り）です。表面利回りは経費を差し引きません。", (R - E) / P * 100))
        if C:
            c_txt += f"購入時の諸費用{fmt_man(C)}も分母に含めません。"
            mk.append((f"購入価格に購入時の諸費用（{fmt_man(C)}）を加えた額で割った値です。本問の表面利回りの分母は購入価格です。", R / (P + C) * 100))
        if E and C:
            mk.append(("経費を差し引き、諸費用を加えた額で割った値（いわゆる実質利回り）です。表面利回りは年間賃料収入÷購入価格です。", (R - E) / (P + C) * 100))
        if Y:
            c_txt += f"自己資金{fmt_man(Y)}も使いません。"
            mk.append((f"年間賃料収入を購入価格ではなく自己資金（{fmt_man(Y)}）で割った値です。表面利回りの分母は購入価格です。", R / Y * 100))
            if E:
                mk.append((f"経費を差し引いた純収益を自己資金（{fmt_man(Y)}）で割った値です。表面利回りは年間賃料収入÷購入価格です。", (R - E) / Y * 100))
        kind = "表面利回り"
        formula = f"年間賃料収入{fmt_man(R)}÷購入価格{fmt_man(P)}×100"
    return _pct_choices(row, val, c_txt, mk, "表面利回り＝年間賃料収入÷購入価格、NOI利回り＝（賃料収入－諸経費）÷購入価格。NOI利回りのほうが実態に近い収益性を示します。",
                        kind, f"誤りです。正しくは{fmt_num(val, 4)}％です。", formula=formula)


def f_chukai(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"取引価格([\d,]+)万円\)を行う場合の、売主が支払う仲介手数料の額\(税抜\)", st)
    if not m:
        return None
    X = num(m.group(1))
    val = X * 0.03 + 6
    c_txt = f"取引価格が400万円を超える場合の仲介手数料の上限（税抜）は、取引価格×3％＋6万円です。{fmt_man(X)}×3％＋6万円＝{fmt_man(X * 0.03)}＋6万円＝{fmt_man(val)}です。"
    res = _simple(row, "仲介手数料", val, c_txt,
                  [("6万円を加えていない値です。", X * 0.03), ("取引価格×5％で計算した値です（5％は200万円以下の部分の料率）。", X * 0.05),
                   ("取引価格×5％＋6万円で計算した値です。", X * 0.05 + 6),
                   ("取引価格×4％＋2万円（200万円超400万円以下の速算式）で計算した値です。400万円超は×3％＋6万円です。", X * 0.04 + 2)],
                  f"誤りです。{fmt_man(X)}×3％＋6万円＝{fmt_man(val)}です。",
                  "仲介手数料の上限（税抜）：200万円以下の部分5％、200万円超400万円以下の部分4％、400万円超の部分3％。400万円超なら速算式「×3％＋6万円」。")
    res.fmt = fmt_man  # type: ignore[attr-defined]
    return res


def f_joto(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"譲渡価額が([\d,]+)万円、取得費が([\d,]+)万円、譲渡のための費用が([\d,]+)万円であるとき", st)
    if not m:
        return None
    S, A, E = (num(x) for x in m.groups())
    val = S - A - E
    c_txt = f"譲渡所得の金額＝譲渡価額－（取得費＋譲渡費用）です。{fmt_man(S)}－（{fmt_man(A)}＋{fmt_man(E)}）＝{fmt_man(val)}です。"
    res = _simple(row, "譲渡所得", val, c_txt,
                  [("譲渡費用を差し引いていない値です。", S - A), ("取得費を差し引いていない値です。", S - E),
                   ("譲渡価額そのものです。", S), ("取得費と譲渡費用を足し間違えるなど、差し引く額を誤った値です。", S - A - 2 * E)],
                  f"誤りです。{fmt_man(S)}－（{fmt_man(A)}＋{fmt_man(E)}）＝{fmt_man(val)}で、この金額にはなりません。",
                  "譲渡所得＝譲渡価額－（取得費＋譲渡費用）－特別控除。取得費が不明なら譲渡価額の5％（概算取得費）。")
    res.fmt = fmt_man  # type: ignore[attr-defined]
    return res


def f_kashitaku2(row: dict) -> Result | None:
    st = flat(row["stem"])
    m = re.search(r"貸宅地の相続税評価額は、その自用地としての価額が((?:\d[\d,]*億)?(?:\d[\d,]*万)?円)、借地権割合が([\d.]+)%", st)
    if not m:
        return None
    V, L = man_value(m.group(1)), float(m.group(2)) / 100
    K, RT = rv._pct(st, "借家権割合"), rv._pct(st, "賃貸割合")
    val = V * (1 - L)
    c_txt = f"貸宅地（底地）の評価額＝自用地としての価額×（1－借地権割合）＝{fmt_man(V)}×（1－{fmt_num(L, 2)}）＝{fmt_man(val)}です。賃貸割合は貸家建付地の評価に使うもので、貸宅地には使いません。"
    res = _simple(row, "貸宅地の評価", val, c_txt,
                  [("自用地価額×借地権割合で求めた借地権の価額です。", V * L), ("自用地としての価額そのものです。", V)]
                  + ([("貸家建付地の算式（自用地価額×（1－借地権割合×借家権割合" + ("×賃貸割合" if RT is not None else "") + "））で求めた値です。貸宅地は自用地価額×（1－借地権割合）で評価します。",
                       V * (1 - L * K * (RT if RT is not None else 1))),
                      ("借地権割合ではなく借家権割合を使った値（自用地価額×（1－借家権割合））です。借家権割合は貸家・貸家建付地の評価に使います。", V * (1 - K)),
                      ("自用地価額×借地権割合×借家権割合" + ("×賃貸割合" if RT is not None else "") + "で、貸家建付地の評価で差し引く額を求めた値です。貸宅地は自用地価額×（1－借地権割合）です。", V * L * K * (RT if RT is not None else 1))]
                     if K is not None else []),
                  f"誤りです。{fmt_man(V)}×（1－{fmt_num(L, 2)}）＝{fmt_man(val)}で、この金額にはなりません。",
                  "貸宅地＝自用地×（1－借地権割合）、借地権＝自用地×借地権割合、貸家建付地＝自用地×（1－借地権割合×借家権割合×賃貸割合）。",
                  tol=0.6)
    res.fmt = fmt_man  # type: ignore[attr-defined]
    return res


def f_disposable2(row: dict) -> Result | None:
    st = flat(row["stem"])
    if "可処分所得" not in st:
        return None
    g = re.search(r"給与収入:([\d,]+)万円\(?給与所得:([\d,]+)万円\)?", st)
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
    mk = [("給与収入ではなく給与所得から税金と社会保険料を差し引いた値です。出発点は給与収入（額面の年収）です。", G - T - SI)]
    if L:
        mk.append(("生命保険料も差し引いた値です。生命保険料は可処分所得の計算では差し引きません。", X - T - SI - L))
    mk += [("社会保険料を差し引いていない値です。", X - T), ("所得税・住民税を差し引いていない値です。", X - SI),
           ("給与収入そのものです。", X), ("給与収入から生命保険料だけを差し引いた値です。", X - L)]
    res = _simple(row, "可処分所得", val, c_txt, mk, f"誤りです。{fmt_man(X)}－{fmt_man(T)}－{fmt_man(SI)}＝{fmt_man(val)}です。",
                  "可処分所得＝年収－（所得税＋住民税＋社会保険料）。差し引くのは税金と社会保険料だけです。")
    res.fmt = fmt_man  # type: ignore[attr-defined]
    return res


def f_retire2(row: dict) -> Result | None:
    res = rv.t_retire(row)
    if res is None:
        return None
    res.fmt = None  # type: ignore[attr-defined]  # 式の選択肢は自動修正しない
    return res


def f_ichiji2(row: dict) -> Result | None:
    res = rv.t_ichiji(row)
    if res is None:
        return None
    amt, half = res.correct_value
    res.fmt = ("pair", lambda: f"① {fmt_man(amt)}   ② {fmt_man(half):>5}")  # type: ignore[attr-defined]
    return res


def f_generic(fn):
    def inner(row: dict) -> Result | None:
        res = fn(row)
        if res is None:
            return None
        if not hasattr(res, "fmt"):
            if fn in (rv.t_bond,):
                res.fmt = lambda v: f"{v:.2f}％"  # type: ignore[attr-defined]
            elif fn in (rv.t_land,):
                res.fmt = lambda v: fmt_man(round(v))  # type: ignore[attr-defined]
            else:
                res.fmt = None  # type: ignore[attr-defined]
        return res
    inner.__name__ = fn.__name__
    return inner


TYPES = (
    f_fx, f_portfolio3, f_bs, f_seiho, f_jishin2, f_kiso2, f_area2, f_gift1, f_stock2, f_medical, f_total_income,
    f_yield, f_chukai, f_joto, f_kashitaku2, f_disposable2, f_retire2, f_ichiji2,
    f_generic(rv.t_bond), f_generic(rv.t_ratio), f_generic(rv.t_land), f_generic(rv.t_payout),
)


def review(row: dict) -> Result | None:
    for fn in TYPES:
        res = fn(row)
        if res is not None:
            return _explain_unmatched(row, res)
    return None


_UNMATCHED = ("この値にはなりません", "この金額にはなりません")


def _choice_amount(text: str) -> tuple[float, str] | None:
    """選択肢の数値と単位（％ / 万円 / 円 / 倍）。組み合わせの選択肢などは None。"""
    t = flat(text)
    if re.search(r"[①②]|（ア）|\(ア\)", t):
        return None
    m = re.fullmatch(r"約?([\d,.]+)\s*(％|%|倍)", t)
    if m:
        return float(m.group(1).replace(",", "")), "％" if m.group(2) in "％%" else "倍"
    v = man_value(t)
    if v is not None and re.fullmatch(r"約?[\d,億万円.]+", t):
        return v, "万円"
    return None


def _explain_unmatched(row: dict, res: Result) -> Result:
    """出どころを特定できない誤答の解説を、正しい値との差が分かる形にする（式は「正解の理由」にある）。"""
    choices = [row.get(f"choice_{i}", "") for i in range(1, 5)]
    if not res.correct_index or not 1 <= res.correct_index <= len(choices):
        return res
    cor = _choice_amount(choices[res.correct_index - 1])
    if cor is None:
        return res
    for k, note in list(res.w.items()):
        if not any(u in note for u in _UNMATCHED):
            continue
        got = _choice_amount(choices[k - 1])
        if got is None or got[1] != cor[1]:
            continue
        diff = got[0] - cor[0]
        if abs(diff) < 1e-12:
            continue
        unit = {"％": "ポイント", "倍": "倍", "万円": "万円"}[cor[1]]
        d = fmt_num(abs(diff), 2) if cor[1] in ("％", "倍") else fmt_num(abs(diff))
        shown = re.sub(r"\s+", " ", choices[k - 1]).strip()
        right = re.sub(r"\s+", " ", choices[res.correct_index - 1]).strip()
        res.w[k] = (
            f"{shown}は、誤りです。正しい値は{right}で、この選択肢はそれより{d}{unit}"
            f"{'高い' if diff > 0 else '低い'}値です。計算の手順は「正解の理由」のとおりです。"
            if cor[1] != "万円" else
            f"{shown}は、誤りです。正しい金額は{right}で、この選択肢はそれより{d}{unit}"
            f"{'多い' if diff > 0 else '少ない'}金額です。計算の手順は「正解の理由」のとおりです。"
        )
    return res


# ---------------------------------------------------------------- 修正
def _load(path: Path) -> tuple[list[str], list[dict]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        r = csv.DictReader(f)
        return list(r.fieldnames or []), list(r)


def _save(path: Path, cols: list[str], rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, lineterminator="\n")
        w.writeheader()
        w.writerows(rows)


def apply_fixes(rows: list[dict]) -> list[tuple[str, str, str, str]]:
    log: list[tuple[str, str, str, str]] = []
    for row in rows:
        q = row["question_no"]
        for a, b in FIXES_STEM:
            if a in row["stem"]:
                row["stem"] = row["stem"].replace(a, b)
                log.append((q, "stem", a, b))
        res = review(row)
        if res is None:
            continue
        cur = int(row["correct"])
        if res.correct_index is not None and res.correct_index != cur:
            log.append((q, "correct", str(cur), str(res.correct_index)))
            row["correct"] = str(res.correct_index)
            continue
        if res.correct_index is None and not res.issues[:-1] and getattr(res, "fmt", None):
            fmt = res.fmt
            new_txt = fmt[1]() if isinstance(fmt, tuple) else fmt(res.correct_value)
            col = f"choice_{cur}"
            if any(_choice_eq(row.get(f"choice_{i}", ""), new_txt) for i in range(1, 5) if i != cur):
                continue
            log.append((q, col, row[col], new_txt))
            row[col] = new_txt
    return log


def _choice_eq(a: str, b: str) -> bool:
    return re.sub(r"\s+", "", z2h(a)) == re.sub(r"\s+", "", z2h(b))


def _knowledge_expl() -> dict[int, dict]:
    """知識問題（計算の型に当てはまらない問）の解説。キー＝問番。"""
    if not KNOWLEDGE_EXPL.is_file():
        return {}
    ns: dict = {}
    exec(compile(KNOWLEDGE_EXPL.read_text(encoding="utf-8"), str(KNOWLEDGE_EXPL), "exec"), ns)
    return ns.get("EXPL", {})


def _review_knowledge(row: dict, expl: dict[int, dict]) -> Result | None:
    e = expl.get(int(row["question_no"]))
    if e is None:
        return None
    cur = int(row["correct"])
    issues = []
    if set(e["w"]) != {k for k in range(1, len(_choices(row)) + 1) if k != cur}:
        issues.append("解説の選択肢番号が正解番号と合いません")
    return Result("知識問題", None, cur, e["c"], dict(e["w"]), e["p"], issues)


def main() -> int:
    args = sys.argv[1:]
    cols, rows = _load(CSV_PATH)
    if "--fix" in args:
        log = apply_fixes(rows)
        log += apply_fixes(rows)  # 問題文の修正後に再判定
        _save(CSV_PATH, cols, rows)
        FIX_LOG.parent.mkdir(parents=True, exist_ok=True)
        old = []
        if FIX_LOG.is_file():
            with FIX_LOG.open(encoding="utf-8", newline="") as f:
                old = list(csv.reader(f))[1:]
        with FIX_LOG.open("w", encoding="utf-8", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["question_no", "field", "before", "after"])
            w.writerows(old + [list(x) for x in log])
        print(f"修正: {len(log)} 件 → {FIX_LOG.relative_to(ROOT)}")
    write = "--write" in args
    check = "--check" in args
    stats: dict[str, int] = {}
    problems: list[str] = []
    unmatched: list[str] = []
    applied = 0
    knowledge = _knowledge_expl()
    for row in rows:
        res = review(row) or _review_knowledge(row, knowledge)
        q = row["question_no"]
        if res is None:
            unmatched.append(q)
            continue
        stats[res.kind] = stats.get(res.kind, 0) + 1
        cur = int(row["correct"])
        if res.correct_index != cur or res.issues:
            problems.append(f"第{q}問 [{res.kind}] 計算上の正解={res.correct_index} CSV={cur} {' '.join(res.issues)}")
            continue
        if write or check:
            before = {k: row.get(k, "") for k in ("explanation", "explanation_summary", "explanation_correct", "explanation_choices", "explanation_point")}
            row["explanation"] = "\n\n".join([
                f"正解は{cur}です。", "【正解の理由】\n" + res.c,
                "【ほかの選択肢】\n" + "\n".join(f"（{k}）{v}" for k, v in sorted(res.w.items())),
                "【覚え方・注意点】\n" + res.p,
            ])
            row["explanation_summary"] = ""
            row["explanation_correct"] = res.c
            row["explanation_choices"] = ";".join(f"{k}:{v}" for k, v in sorted(res.w.items()))
            row["explanation_point"] = res.p
            if check and any(row.get(k, "") != v for k, v in before.items()):
                problems.append(f"第{q}問: CSV の解説が生成結果と一致しません")
        applied += 1
    print("判定:", sum(stats.values()), "問", stats)
    print("解説を作成した問:", applied, "／ 型に当てはまらない:", len(unmatched), unmatched[:20])
    print("要確認:", len(problems))
    for p in problems:
        print("  -", p)
    if check:
        return 1 if (problems or unmatched) else 0
    if write:
        _save(CSV_PATH, cols, rows)
        print(f"書き込み: {CSV_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
