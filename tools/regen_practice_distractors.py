#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
実践演習（FP3級・FP2級）の計算問題で、出どころを説明できない誤答選択肢を、
典型的な計算ミスから求めた値に作り直し、正解の位置（1〜3／1〜4）の偏りを均す。

  python3 tools/regen_practice_distractors.py           # 変更内容の集計だけ表示
  python3 tools/regen_practice_distractors.py --write   # CSV を書き換える（その後、各 review ツールの --write で解説を作り直す）

方針:
  - 誤答の候補は、各問の型（tools/review_fp3_practice.py・review_fp2_practice.py）が持つ
    「計算ミスの式」で求めた値だけを使う。どの式にも当たらない値は選択肢に残さない。
  - 「誤答の作成に使わない」印（3要素目が False）の式は、単位が合わない値や不自然な値なので使わない。
  - 計算ミスを作る材料が問題文にない型（株価指標・建ぺい率／容積率・不動産の利回り・貸宅地）は、
    実際の試験と同じく、計算に使わない資料（1株当たり純資産・配当金、延べ面積、経費・諸費用、借家権割合）を問題文に加える。
  - 選択肢は小さい順に並べ、正解の位置はファイル全体で偏りが小さくなるように選ぶ。
  - 問題数・問題番号（URL）は変えない。
変更内容は docs/audit/practice-distractor-regen.csv に記録する。
"""

from __future__ import annotations

import csv
import io
import re
import sys
from collections import Counter
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import review_fp3_practice as rv  # noqa: E402
import review_fp2_practice as r2  # noqa: E402

LOG = ROOT / "docs" / "audit" / "practice-distractor-regen.csv"

# ---------------------------------------------------------------- 誤答の式の取り出し
CAP: dict = {}
_orig_wrong_notes = rv._wrong_notes


def _capture(choices, values, correct_idx, mistakes, tol, fallback):
    CAP.update(choices=list(choices), values=list(values), ci=correct_idx, mistakes=list(mistakes), tol=tol)
    return _orig_wrong_notes(choices, values, correct_idx, mistakes, tol, fallback)


rv._wrong_notes = _capture
r2._wrong_notes = _capture

SKIP_KINDS = {"退職所得控除額", "一時所得", "収益分配金の内訳", "配当性向・配当利回り", "解約手付"}
PAIR_KINDS = {"一時所得", "収益分配金の内訳", "配当性向・配当利回り"}
PCT_KINDS = {"PER", "PBR", "ROE", "債券の最終利回り", "ポートフォリオの期待収益率", "ポートフォリオの期待収益率（3資産）",
             "外貨預金の利回り", "流動比率", "固定長期適合率", "自己資本比率", "ROE（貸借対照表）", "建ぺい率", "容積率",
             "建蔽率", "表面利回り", "NOI利回り", "老齢基礎年金の繰上げ", "老齢基礎年金の繰下げ"}
ROUND_RE = re.compile(r"四捨五入|切り上げ|切上げ|切り捨て|切捨て")
NUM_RE = re.compile(r"[0-9０-９][0-9０-９,，.．]*")
MONEY_RE = re.compile(r"(?:[0-9０-９][0-9０-９,，]*億)?(?:[0-9０-９][0-9０-９,，.．]*万)?(?:[0-9０-９][0-9０-９,，]*)?円")
FW = str.maketrans("0123456789", "０１２３４５６７８９")


def review(mod, row: dict):
    CAP.clear()
    res = mod.review(row)
    return res, dict(CAP)


def choices_of(row: dict) -> list[str]:
    return [row.get(f"choice_{i}", "") for i in range(1, 5) if row.get(f"choice_{i}", "").strip()]


def decimals(choices: list[str]) -> int:
    ds = []
    for t in choices:
        m = re.search(r"\d[\d,]*\.(\d+)", rv.flat(t))
        ds.append(len(m.group(1)) if m else 0)
    return max(ds) if ds else 0


MONEY_FULL = re.compile(r"約?(?:\d[\d,]*億)?(?:\d[\d,.]*万)?(?:\d[\d,]*)?円")


def is_money(template: str) -> bool:
    t = rv.flat(template)
    return bool(MONEY_FULL.fullmatch(t)) and ("万" in t or "億" in t)


def fmt_money(v: float) -> str:
    if abs(v - round(v)) < 1e-9:
        return rv.fmt_man(round(v))
    man = int(v)
    yen = round((v - man) * 10000)
    return f"{man:,}万{yen:,}円"


def fmt_choice(template: str, v: float, d: int) -> str:
    fw = bool(re.search("[０-９]", template))
    if is_money(template):
        new = fmt_money(v)
        out = MONEY_RE.sub(lambda _m: new, template, count=1)
    else:
        s = f"{v:,.{d}f}"
        out = NUM_RE.sub(lambda _m: s, template, count=1)
    return out.translate(FW) if fw else out


def _unit(t: str) -> str:
    return re.sub(r"[\d,.\s]", "", rv.flat(t))


def stem_decimals(row: dict) -> int | None:
    """問題文の端数処理の指示（「小数点以下第N位を四捨五入」）から、選択肢の表示桁数を求める。"""
    t = rv.flat(row.get("stem", "") + row.get("preamble", ""))
    m = re.search(r"小数点以下第(\d)位を四捨五入", t)
    if m:
        return int(m.group(1)) - 1
    if re.search(r"小数点以下を四捨五入", t):
        return 0
    return None


def gen_ok(m) -> bool:
    return not (len(m) >= 3 and m[2] is False)


def match(v, mistakes, tol):
    for m in mistakes:
        if rv.close(v, m[1], tol):
            return m
    return None


def pool_for(mod, row: dict, need: int):
    """その問で使える誤答の候補 [(値, 表示, 既存の選択肢か)] と、型の情報を返す。
    資料を加えて正解の値が変わった場合（既存の選択肢に正解がない場合）も、計算上の正解を使って候補を作る。"""
    res, cap = review(mod, row)
    if res is None or not cap or res.kind in SKIP_KINDS:
        return None
    choices = cap["choices"]
    tol = cap["tol"]
    ci = cap["ci"]
    if res.correct_index is not None and not res.issues:
        correct_v = cap["values"][ci - 1]
        template = choices[ci - 1]
    elif (res.correct_index is None and isinstance(res.correct_value, (int, float))
          and res.issues and all("0個" in i for i in res.issues)):
        ci = 0
        template = choices[0]
        correct_v = float(res.correct_value)
    else:
        return None
    unit = _unit(template)
    d = decimals([t for t in choices if _unit(t) == unit] or [template])
    sd = stem_decimals(row)
    if sd is not None and not is_money(template):
        d = sd
    rounding = bool(ROUND_RE.search(row.get("stem", "") + row.get("preamble", "")))
    money = is_money(template)
    dc = 4 if money and correct_v < 100 else d
    shown_c = rv.round_half_up(correct_v, dc)
    if abs(shown_c - correct_v) > 1e-9 and not (rounding and abs(shown_c - correct_v) <= tol + 1e-12):
        return None
    existing = {rv.flat(t) for i, t in enumerate(choices, 1) if i != ci}
    out = []
    seen_vals = [shown_c]
    for m in cap["mistakes"]:
        if not gen_ok(m):
            continue
        v = m[1]
        if v is None or v <= 0 or (money and v < 1):
            continue
        dd = 4 if money and v < 100 else d
        shown = rv.round_half_up(v, dd)
        if abs(shown - v) > 1e-9 and not rounding:
            continue
        if abs(shown - v) > tol + 1e-12:
            continue
        if res.kind in PCT_KINDS and not (0.1 <= shown <= 2000):
            continue
        if any(abs(shown - sv) <= max(2 * tol, 0.5 * 10 ** (-dd)) for sv in seen_vals):
            continue
        if match(shown, cap["mistakes"], tol) is not m:  # 先に別の式に当たる値は説明が食い違うので使わない
            continue
        txt = fmt_choice(template, shown, dd)
        seen_vals.append(shown)
        out.append((shown, txt, rv.flat(txt) in existing))
    bad = 0 if ci else len(choices)
    for i, (t, v) in enumerate(zip(choices, cap["values"]), 1):
        if i == ci or not ci:
            continue
        m = match(v, cap["mistakes"], tol)
        if m is None or not gen_ok(m):
            bad += 1
    return dict(res=res, cap=cap, pool=out, correct=shown_c, correct_txt=fmt_choice(template, shown_c, dc),
                template=template, d=d, bad=bad, tol=tol)


# ---------------------------------------------------------------- 問題文に資料を加える
def _rot(lst: list, q: int) -> list:
    k = q % len(lst)
    return lst[k:] + lst[:k]


def _isint(x: float) -> bool:
    return abs(x - round(x)) < 1e-9


def _ex(x: float, d: int) -> bool:
    return abs(rv.round_half_up(x, d) - x) < 1e-9


def _roundness(*xs: float) -> int:
    return sum(len(str(int(x))) - len(str(int(x)).rstrip("0")) for x in xs if _isint(x))


def _distinct_exact(vals: list[float], r: float, d: int, lo: float = 0.1, hi: float = 2000) -> int:
    got: list[float] = []
    for x in vals:
        if _ex(x, d) and lo <= x <= hi and all(abs(x - y) > 0.5 * 10 ** (-d) for y in got + [r]):
            got.append(x)
    return len(got)


def aug_ratio(row: dict, kind: str) -> list[str]:
    """株価指標の問に、計算に使わない資料（1株当たり純資産・純利益・配当金・株価）を加える。
    加える値は、誤答の候補（ほかの指標の値）が選択肢の表示桁でちょうど割り切れるものから選ぶ。"""
    st = row["stem"]
    m = re.match(r"^(.+?社の)(.+?)である場合、", st)
    if not m:
        return []
    _, v = rv._company(rv.flat(st))
    S, E, B, D = (v.get(k) for k in "SEBD")
    d = decimals(choices_of(row))
    cands: list[tuple] = []
    if kind == "PER" and S and E and not B:
        r = S / E
        Bs = sorted((x for x in range(int(4 * E), int(2 * S) + 1) if 0.8 <= S / x <= 6),
                    key=lambda x: (-_distinct_exact([S / x, x / E], r, d), -_roundness(x)))[:6]
        for B_ in Bs:
            Ds = sorted((x for x in range(max(1, int(0.15 * E)), int(0.6 * E) + 1)),
                        key=lambda x: (-_distinct_exact([S / B_, B_ / E, S / x, E / S * 100], r, d), -_roundness(x)))[:6]
            for D_ in Ds:
                cands.append((_distinct_exact([S / B_, B_ / E, S / D_, E / S * 100], r, d), _roundness(B_, D_), S, E, B_, D_))
    elif kind == "PBR" and S and B and not E:
        r = S / B
        Es = sorted((x for x in range(max(1, int(0.03 * B)), int(0.25 * B) + 1)),
                    key=lambda x: (-_distinct_exact([S / x, B / x], r, d), -_roundness(x)))[:6]
        for E_ in Es:
            Ds = sorted((x for x in range(max(1, int(0.15 * E_)), int(0.6 * E_) + 1)),
                        key=lambda x: (-_distinct_exact([S / E_, B / E_, S / x, B / S * 100], r, d), -_roundness(x)))[:6]
            for D_ in Ds:
                cands.append((_distinct_exact([S / E_, B / E_, S / D_, B / S * 100], r, d), _roundness(E_, D_), S, E_, B, D_))
    elif kind == "ROE" and E and B and not D:
        r = E / B * 100
        Ss = [S] if S else sorted((x for x in range(int(0.6 * B) // 10 * 10, int(4 * B), 10)),
                                  key=lambda x: (-_distinct_exact([E / x * 100], r, d), -_roundness(x)))[:6]
        for S_ in Ss:
            Ds = sorted((x for x in range(max(1, int(0.15 * E)), int(0.6 * E) + 1)),
                        key=lambda x: (-_distinct_exact([E / S_ * 100, x / B * 100, x / E * 100, x / S_ * 100], r, d), -_roundness(x)))[:6]
            for D_ in Ds:
                cands.append((_distinct_exact([E / S_ * 100, D_ / B * 100, D_ / E * 100, D_ / S_ * 100], r, d), _roundness(S_, D_), S_, E, B, D_))
    else:
        return []
    cands.sort(key=lambda c: (-c[0], -c[1]))
    out = []
    for _, _, S_, E_, B_, D_ in cands[:30]:
        body = (f"株価が{S_:,.0f}円、１株当たり純利益が{E_:,.0f}円、１株当たり純資産（自己資本）が{B_:,.0f}円、"
                f"１株当たり年間配当金が{D_:,.0f}円")
        out.append(m.group(1) + body + st[m.end() - len("である場合、"):])
    return out


def aug_area(row: dict, kind: str) -> list[str]:
    st = row["stem"]
    fl = rv.flat(st)
    m = re.search(r"敷地面積([\d,]+)m2の土地に、(建築面積|延べ面積)([\d,]+)m2の建築物", fl)
    if not m:
        return []
    A, X = rv.num(m.group(1)), rv.num(m.group(3))
    out = []
    if m.group(2) == "建築面積":
        Fs = [F for F in range(int(X) + 1, int(2 * X) + 1) if _isint(F / A * 100) and F / A * 100 <= 400]
        Fs.sort(key=lambda F: (-_roundness(F), abs(F - 1.7 * X)))
        for F in Fs[:10]:
            out.append(st.replace(f"建築面積{m.group(3)}㎡の建築物", f"建築面積{m.group(3)}㎡、延べ面積{F:,}㎡の2階建ての建築物"))
    else:
        Bs = [b for b in range((int(X) + 1) // 2, int(X)) if _isint(b / A * 100) and b <= 0.8 * A]
        Bs.sort(key=lambda b: (-_roundness(b), abs(b - 0.6 * X)))
        for Bv in Bs[:10]:
            out.append(st.replace(f"延べ面積{m.group(3)}㎡の建築物", f"建築面積{Bv:,}㎡、延べ面積{m.group(3)}㎡の2階建ての建築物"))
    return out


def _round_sentence(d: int) -> str:
    return f"計算結果は、％表示の小数点以下第{d + 1}位を四捨五入すること。" if d else "計算結果は、％表示の小数点以下を四捨五入すること。"


def aug_yield(row: dict, kind: str) -> list[str]:
    st = row["stem"]
    fl = rv.flat(st)
    price = re.search(r"((?:\d[\d,]*億)?(?:\d[\d,]*万)?円)で購入", fl) or re.search(r"購入価格が((?:\d[\d,]*億)?(?:\d[\d,]*万)?円)", fl)
    rent = re.search(r"年間賃料収入(?:\(経費控除前\))?が([\d,]+)万円", fl)
    exp = re.search(r"(?:年間の管理費等および固定資産税|管理費等および固定資産税|年間経費)が([\d,]+)万円", fl)
    who = re.match(r"^([Ａ-Ｚ]さん)", st)
    if not (price and rent):
        return []
    P = rv.man_value(price.group(1))
    R = rv.num(rent.group(1))
    d = decimals(choices_of(row))
    E_opts = [rv.num(exp.group(1))] if exp else [round(R * f) for f in (0.2, 0.18, 0.22, 0.15, 0.25)]
    C_opts = [round(P * f / 10) * 10 for f in (0.06, 0.07, 0.05, 0.08)]
    head = f"{who.group(1)}が購入を検討している賃貸用マンション" if who else "賃貸用マンション"
    out = []
    for E in E_opts:
        for C in C_opts:
            Y = round(P * 0.4 / 100) * 100
            data = (f"{head}の購入価格が{rv.fmt_man(P)}（うち自己資金{rv.fmt_man(Y)}）、購入時の諸費用が{rv.fmt_man(C)}、"
                    f"年間賃料収入（経費控除前）が{rv.fmt_man(R)}、年間経費が{rv.fmt_man(E)}である場合、")
            if kind == "表面利回り":
                tail = "当該不動産の表面利回り（年率）は、 （   ）である。なお、表面利回り＝年間賃料収入÷購入価格×100とする。"
            else:
                tail = "当該不動産のＮＯＩ利回り（年率）は、 （   ）である。なお、ＮＯＩ利回り＝（年間賃料収入－年間経費）÷購入価格×100とする。"
            out.append(data + tail + "また、" + _round_sentence(d))
    return out


def aug_kashitaku(row: dict, kind: str) -> list[str]:
    st = row["stem"]
    if "借家権割合" in st:
        return []
    m = re.search(r"借地権割合が([0-9０-９.]+)[％%]", st)
    if not m:
        return []
    return [st[:m.end()] + "、借家権割合が30％" + st[m.end():]]


def aug_round(row: dict, kind: str) -> list[str]:
    st = row["stem"]
    d = decimals(choices_of(row))
    if kind not in PCT_KINDS or ROUND_RE.search(st + row.get("preamble", "")):
        return []
    if kind in ("PER", "PBR", "ROE"):
        d = max(d, 1)  # 株価指標の型は許容誤差が0.05なので、小数点以下第1位まで表示する
        head, sep, tail = st.partition("\n\n")
        h = head.rstrip()
        sent = f"計算結果は、％表示の小数点以下第{d + 1}位を四捨五入すること。" if kind == "ROE" else f"計算結果は、小数点以下第{d + 1}位を四捨五入すること。"
        return [h + ("また、" if "なお、" in h else "なお、") + sent + (sep + tail if sep else head[len(h):])]
    head, sep, tail = st.partition("\n\n")
    h = head.rstrip()
    add = ("また、" if "なお、" in h else "なお、") + _round_sentence(d)
    return [h + add + (sep + tail if sep else head[len(h):])]


def aug_total_income(row: dict, kind: str) -> list[str]:
    """損失のない総所得金額の問に、2分の1を算入する一時所得を加える。"""
    st = row["stem"]
    if "一時所得" in st or "であるとき" not in st:
        return []
    q = int(row["question_no"])
    out = []
    for ij in _rot([60, 40, 80, 50, 70, 30, 90, 100], q):
        out.append(st.replace("であるとき", f"、一時所得の金額（特別控除後）が{ij}万円であるとき", 1))
    return out


def aug_bs_current(row: dict, kind: str) -> list[str]:
    """流動資産と流動負債しかない貸借対照表に、当座資産・固定資産・固定負債・純資産を加える。"""
    st = row["stem"]
    fl = rv.flat(st)
    if "固定資産" in fl or "当座資産" in fl:
        return []
    ca = re.search(r"流動資産([\d,]+)", fl)
    cl = re.search(r"流動負債([\d,]+)", fl)
    if not (ca and cl):
        return []
    CA, CL = rv.num(ca.group(1)), rv.num(cl.group(1))
    out = []
    for qf, ff, lf in ((0.62, 0.8, 1.2), (0.7, 0.9, 1.0), (0.66, 1.1, 1.5), (0.58, 0.7, 0.9)):
        QA = round(CA * qf / 10) * 10
        FA = round(CA * ff / 10) * 10
        FL = round(CL * lf / 10) * 10
        NA = CA + FA - CL - FL
        if NA <= 0:
            continue
        lines = st.split("\n")
        new = []
        for ln in lines:
            new.append(ln)
            if ln.startswith("流動資産"):
                new.append(f"うち当座資産\u3000{QA:,.0f}")
                new.append(f"固定資産\u3000{FA:,.0f}")
            elif ln.startswith("流動負債"):
                new.append(f"固定負債\u3000{FL:,.0f}")
                new.append(f"純資産\u3000{NA:,.0f}")
        out.append("\n".join(new))
    return out


def aug_stock(row: dict, kind: str) -> list[str]:
    """上場株式の評価の問に、比較の対象にならない「3カ月前の月平均額」（評価額より低い値）を加える。"""
    st = row["stem"]
    if "3カ月前" in st:
        return []
    lines = st.split("\n")
    i = next((k for k, ln in enumerate(lines) if "前々月の毎日の最終価格の月平均額" in ln), None)
    if i is None:
        return []
    res = rv.t_listed_stock(row)
    if res is None:
        return []
    r = res.correct_value
    out = []
    for k in (30, 40, 20, 50, 25):
        v3 = r - k
        if v3 <= 0:
            continue
        ln = lines[i]
        new_ln = re.sub(r"前々月", "3カ月前", ln, count=1)
        new_ln = re.sub(r"[0-9０-９][0-9０-９,，]*円", f"{v3:,.0f}円", new_ln)
        out.append("\n".join(lines[:i] + [new_ln] + lines[i:]))
    return out


def aug_equity(row: dict, kind: str) -> list[str]:
    """自己資本比率の貸借対照表に、純資産の内訳として資本金を加える（自己資本と資本金の取り違えを誤答にする）。"""
    st = row["stem"]
    if "資本金" in st:
        return []
    lines = st.split("\n")
    i = next((k for k, ln in enumerate(lines) if ln.startswith("純資産")), None)
    if i is None:
        return []
    na = rv.num(re.search(r"([\d,]+)", rv.flat(lines[i])).group(1))
    out = []
    for f in (0.3, 0.25, 0.4, 0.2):
        cap_ = round(na * f / 100) * 100 or round(na * f / 10) * 10
        if 0 < cap_ < na:
            out.append("\n".join(lines[:i + 1] + [f"（うち資本金\u3000{cap_:,.0f}）"] + lines[i + 1:]))
    return out


AUGMENT = {"自己資本比率": aug_equity, "上場株式の相続税評価": aug_stock, "総所得金額": aug_total_income, "流動比率": aug_bs_current, "PER": aug_ratio, "PBR": aug_ratio, "ROE": aug_ratio, "建ぺい率": aug_area, "容積率": aug_area,
           "表面利回り": aug_yield, "NOI利回り": aug_yield, "貸宅地の評価": aug_kashitaku}


# ---------------------------------------------------------------- 組み立て
def build(mod, row: dict, counts: Counter, kc: dict, force: bool = False, global_pass: bool = False):
    n = len(choices_of(row))
    need = n - 1
    base = pool_for(mod, row, need)
    if base is None or (base["bad"] == 0 and not force):
        return None, "変更不要" if base else "対象外"
    kind = base["res"].kind
    stems = [row["stem"]]
    if AUGMENT.get(kind):
        stems += AUGMENT[kind](row, kind)
    stems += [x for st in list(stems) for x in aug_round(dict(row, stem=st), kind)]
    k = kc[kind]
    order = sorted(range(1, n + 1), key=lambda p: (k[p], counts[p], p))
    if force:  # 偏りを均すための作り直しは、同じ型の中で今より使われていない位置に移せる場合だけ
        cur = int(row["correct"])
        if global_pass:  # 3巡目：型の中の偏りを悪くしない範囲で、全体の偏りを均す
            order = sorted([p for p in range(1, n + 1) if k[p] <= k[cur] and counts[p] < counts[cur] - 1], key=lambda p: (counts[p], k[p], p))
        else:
            order = [p for p in order if k[p] < k[cur] - 1 or (k[p] == k[cur] - 1 and counts[p] < counts[cur] - 1)]
        if not order:
            return None, "変更不要"
    best = None
    for oi, st in enumerate(stems):
        info = base if oi == 0 else pool_for(mod, dict(row, stem=st), need)
        if info is None or len(info["pool"]) < need:
            continue
        cv = info["correct"]
        below = [p for p in info["pool"] if p[0] < cv]
        above = [p for p in info["pool"] if p[0] > cv]
        feas = [p for p in order if len(below) >= p - 1 and len(above) >= n - p]
        if not feas:
            continue
        score = (order.index(feas[0]), -min(len(info["pool"]), need + 2), oi)
        if best is None or score < best[0]:
            best = (score, st, info, below, above, feas[0])
    if best is None:
        return None, f"候補不足（{kind}）"
    _, st, info, below, above, pos = best

    def pick(lst, k):
        # 既存の選択肢を優先し、残りは式の並び順（ありがちな誤りの順）で選ぶ
        return sorted(lst, key=lambda p: not p[2])[:k]

    chosen = pick(below, pos - 1) + pick(above, n - pos)
    vals = sorted([(info["correct"], info["correct_txt"], True)] + [(v, t, False) for v, t, _ in chosen], key=lambda x: x[0])
    new = dict(row, stem=st)
    for i in range(1, 5):
        new[f"choice_{i}"] = ""
    for i, (v, t, is_c) in enumerate(vals, 1):
        new[f"choice_{i}"] = t
        if is_c:
            new["correct"] = str(i)
    chk = pool_for(mod, new, need)
    if chk is None or chk["bad"] != 0 or chk["res"].correct_index != int(new["correct"]):
        return None, f"検証失敗（{kind}）"
    return new, kind


def _load(path: Path):
    text = path.read_text(encoding="utf-8-sig")
    rd = csv.DictReader(io.StringIO(text, newline=""))
    return list(rd.fieldnames or []), list(rd)


def _save(path: Path, cols, rows):
    out = io.StringIO()
    w = csv.DictWriter(out, fieldnames=cols, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
    path.write_text(out.getvalue(), encoding="utf-8-sig")


def run(label: str, mod, path: Path, write: bool, log: list):
    cols, rows = _load(path)
    counts = Counter(int(r["correct"]) for r in rows)
    kc: dict = {}
    kinds: dict = {}
    for r in rows:
        res, _ = review(mod, r)
        kinds[r["question_no"]] = res.kind if res else None
        kc.setdefault(kinds[r["question_no"]], Counter())[int(r["correct"])] += 1

    def move(old: int, new: int, qno: str) -> None:
        counts[old] -= 1
        counts[new] += 1
        kc[kinds[qno]][old] -= 1
        kc[kinds[qno]][new] += 1
    stats: Counter = Counter()
    fails: list[str] = []
    for idx, row in enumerate(rows):
        new, why = build(mod, row, counts, kc)
        if new is None:
            stats[why.split("（")[0]] += 1
            if why.startswith(("候補不足", "検証失敗")):
                fails.append(f"第{row['question_no']}問 {why}")
            continue
        stats["作り直し"] += 1
        move(int(row["correct"]), int(new["correct"]), row["question_no"])
        for f in ["stem", "choice_1", "choice_2", "choice_3", "choice_4", "correct"]:
            if row.get(f, "") != new.get(f, ""):
                log.append((label, row["question_no"], f, row.get(f, ""), new.get(f, "")))
        rows[idx] = new
    # 2巡目：誤答に問題はないが、同じ型の中で正解の位置が偏っている問を作り直す
    # 3巡目：型の中の偏りを悪くしない範囲で、ファイル全体の偏りを均す
    for gp, idx, row in [(gp, i, None) for gp in (False, True) for i in range(len(rows))]:
        row = rows[idx]
        res, _ = review(mod, row)
        if res is None or res.kind in SKIP_KINDS:
            continue
        new, why = build(mod, row, counts, kc, force=True, global_pass=gp)
        if new is None:
            continue
        stats["位置の調整"] += 1
        move(int(row["correct"]), int(new["correct"]), row["question_no"])
        for f in ["stem", "choice_1", "choice_2", "choice_3", "choice_4", "correct"]:
            if row.get(f, "") != new.get(f, ""):
                log.append((label, row["question_no"], f, row.get(f, ""), new.get(f, "")))
        rows[idx] = new
    # 組合せの選択肢（①②）は、内容を変えずに並び順だけを変えて正解の位置を均す
    for idx, row in enumerate(rows):
        res, _ = review(mod, row)
        if res is None or res.kind not in PAIR_KINDS or res.correct_index != int(row["correct"]):
            continue
        ch = choices_of(row)
        n = len(ch)
        cur = int(row["correct"])
        k = kc[res.kind]
        tgt = min(range(1, n + 1), key=lambda p: (k[p], counts[p], p))
        if k[tgt] >= k[cur] - 1:
            continue
        others = [t for i, t in enumerate(ch, 1) if i != cur]
        new_ch = others[:tgt - 1] + [ch[cur - 1]] + others[tgt - 1:]
        new = dict(row)
        for i, t in enumerate(new_ch, 1):
            new[f"choice_{i}"] = t
        new["correct"] = str(tgt)
        chk, _ = review(mod, new)
        if chk is None or chk.correct_index != tgt:
            continue
        stats["並び替え"] += 1
        move(cur, tgt, row["question_no"])
        for f in ["choice_1", "choice_2", "choice_3", "choice_4", "correct"]:
            if row.get(f, "") != new.get(f, ""):
                log.append((label, row["question_no"], f, row.get(f, ""), new.get(f, "")))
        rows[idx] = new
    print(f"{label}: {dict(stats)}  正解位置: {dict(sorted(counts.items()))}")
    for f in fails:
        print("  -", f)
    if write:
        _save(path, cols, rows)


def main() -> int:
    write = "--write" in sys.argv[1:]
    log: list = []
    run("FP3", rv, rv.CSV_PATH, write, log)
    run("FP2", r2, r2.CSV_PATH, write, log)
    if write:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f, lineterminator="\n")
            w.writerow(["level", "question_no", "field", "before", "after"])
            w.writerows(log)
        print(f"記録: {LOG.relative_to(ROOT)}（{len(log)} 件）")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
