#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FP3級 実践演習の静的ページのうち、検索エンジンに登録する（index）ページを選び、
残りを noindex にする方針ファイルを書き出す。

  python3 tools/select_fp3_practice_index.py          # 選定結果を表示のみ
  python3 tools/select_fp3_practice_index.py --write  # data/practice_index_policy.json を更新
  python3 tools/select_fp3_practice_index.py --site fp2 --write  # FP2級（fp2/data/practice_index_policy.json）

背景:
  実践演習 650問の多くは、同じ過去問の数値だけを入れ替えた派生問題（例：債券の最終利回り53問）。
  ほぼ同じ内容のページが大量にあると、検索エンジン・広告審査で「内容の薄い重複ページ」と
  判断されやすい。問題そのものはアプリ（SPA）の演習で全問使い続け、静的ページだけを整理する。
  削除ではなく noindex にするため、公開済み URL はそのまま残り、外部リンクも切れない。

選定基準:
  1. 計算問題は、計算の型ごとに最大 KEEP_PER_KIND 問を index にする。
     誤答の選択肢が表す計算ミスの種類（解説の内容）がなるべく重ならない問題を優先して選ぶ。
  2. 知識問題で、過去問とほぼ同じ文面（類似度 0.85 以上）のものは noindex
     （過去問ページを正本とする）。言い換え・数値変更をした問題は index のまま。
"""

from __future__ import annotations

import csv
import difflib
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

import review_fp3_practice as rv  # noqa: E402
import review_fp2_practice as rv2  # noqa: E402

FP2 = "--site" in sys.argv and sys.argv[sys.argv.index("--site") + 1] == "fp2"
DATA_DIR = ROOT / ("fp2/data" if FP2 else "data")
CSV_PATH = DATA_DIR / "practice_questions.csv"
POLICY_PATH = DATA_DIR / "practice_index_policy.json"
KEEP_PER_KIND = 6
PAST_SIMILARITY = 0.85


def _mistake_labels(res: rv.Result) -> set[str]:
    """誤答の解説から、選択肢の数値部分を除いた「ミスの種類」を取り出す。"""
    out = set()
    for note in res.w.values():
        body = note.split("は、", 1)[-1]
        body = re.sub(r"[\d,.]+", "#", body)
        out.add(body[:40])
    return out


def select() -> tuple[list[int], list[int], dict[str, list[int]]]:
    with CSV_PATH.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    past = [] if FP2 else rv.load_past_index()
    review = rv2.review if FP2 else rv.review
    by_kind: dict[str, list[tuple[dict, rv.Result]]] = {}
    keep: list[int] = []
    drop: list[int] = []
    for row in rows:
        res = review(row)
        if res is not None:
            by_kind.setdefault(res.kind, []).append((row, res))
            continue
        st = rv._key(row["stem"])
        sim = max((difflib.SequenceMatcher(None, st, p["stem"]).ratio() for p in past), default=0.0)
        (drop if sim >= PAST_SIMILARITY else keep).append(int(row["question_no"]))
    kept_by_kind: dict[str, list[int]] = {}
    for kind, items in by_kind.items():
        items.sort(key=lambda x: int(x[0]["question_no"]))
        chosen: list[int] = []
        seen: set[str] = set()
        remaining = list(items)
        while remaining and len(chosen) < KEEP_PER_KIND:
            best = max(remaining, key=lambda x: (len(_mistake_labels(x[1]) - seen), -int(x[0]["question_no"])))
            chosen.append(int(best[0]["question_no"]))
            seen |= _mistake_labels(best[1])
            remaining.remove(best)
        kept_by_kind[kind] = sorted(chosen)
        keep.extend(chosen)
        drop.extend(int(r["question_no"]) for r, _ in remaining)
    return sorted(keep), sorted(drop), kept_by_kind


def main() -> int:
    keep, drop, kept_by_kind = select()
    print(f"index: {len(keep)} 問 ／ noindex: {len(drop)} 問")
    for kind, qs in sorted(kept_by_kind.items(), key=lambda kv: kv[0]):
        print(f"  {kind}: index {qs}")
    if "--write" in sys.argv[1:]:
        policy = {
            "description": "実践演習の静的ページの index 方針（tools/select_fp3_practice_index.py が生成）。"
            "noindex の問もアプリの演習では使う。",
            "keep_per_kind": KEEP_PER_KIND,
            "past_similarity": PAST_SIMILARITY,
            "index": keep,
            "noindex": drop,
        }
        POLICY_PATH.write_text(json.dumps(policy, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print(f"書き込み: {POLICY_PATH.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
