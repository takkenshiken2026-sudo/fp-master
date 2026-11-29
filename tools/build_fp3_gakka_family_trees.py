#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FP3級 学科（三答択）の親族関係図を data/question_diagrams/ に JSON 化する。

  python3 tools/build_fp3_gakka_family_trees.py

公表PDFの学科問題は親族関係図が図で示されるが、テキスト抽出では人物名が
並ぶだけになり、被相続人Ａさんの位置や婚姻・親子関係が読み取れない。
問題文・解答に必要な関係（親子・婚姻・死亡・離婚）を図として再現する。
"""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "data" / "question_diagrams"


def _tree(view_w: int, view_h: int, nodes: list[dict], edges: list[dict], footnotes: list[str]) -> dict:
    return {
        "type": "fp_materials",
        "sections": [
            {
                "type": "family_tree",
                "layout": "svg",
                "title": "親族関係図",
                "view_w": view_w,
                "view_h": view_h,
                "footnotes": footnotes,
                "nodes": nodes,
                "edges": edges,
            }
        ],
    }


GAKKA_FAMILY_TREES: dict[str, dict] = {
    # 2024 学科 問57（サイト上は令和6年度 第27問）
    "fp3-gakka-202405-q057": _tree(
        440,
        210,
        [
            {"id": "e", "name": "父Ｅさん", "x": 40, "y": 18},
            {"id": "f", "name": "母Ｆさん", "x": 230, "y": 18},
            {"id": "a", "name": "Ａさん", "role": "decedent", "sub": "（被相続人）", "x": 110, "y": 82},
            {"id": "b", "name": "元夫Ｂさん", "x": 290, "y": 92},
            {"id": "c", "name": "子Ｃさん", "x": 110, "y": 178},
            {"id": "d", "name": "子Ｄさん", "x": 270, "y": 178},
        ],
        [
            {"type": "marriage", "a": "e", "b": "f"},
            {"type": "child", "from": ["e", "f"], "to": "a"},
            {"type": "marriage", "a": "a", "b": "b"},
            {"type": "parent_bus", "from": ["a", "b"], "to": ["c", "d"]},
        ],
        [],
    ),
    # 2025 学科 問57（サイト上は令和7年度 第27問）
    "fp3-gakka-202505-q057": _tree(
        460,
        180,
        [
            {"id": "c", "name": "父Ｃさん", "x": 110, "y": 18},
            {"id": "d", "name": "母Ｄさん", "deceased": True, "x": 280, "y": 10},
            {"id": "e", "name": "妹Ｅさん", "x": 40, "y": 120},
            {"id": "a", "name": "Ａさん", "role": "decedent", "sub": "（被相続人）", "x": 200, "y": 110},
            {"id": "b", "name": "妻Ｂさん", "x": 350, "y": 120},
        ],
        [
            {"type": "marriage", "a": "c", "b": "d"},
            {"type": "parent_bus", "from": ["c", "d"], "to": ["e", "a"]},
            {"type": "marriage", "a": "a", "b": "b"},
        ],
        [],
    ),
    # 2026 学科 問57（サイト上は令和8年度 第27問）
    "fp3-gakka-202605-q057": _tree(
        480,
        210,
        [
            {"id": "c", "name": "父Ｃさん", "deceased": True, "x": 80, "y": 10},
            {"id": "d", "name": "母Ｄさん", "deceased": True, "x": 260, "y": 10},
            {"id": "e", "name": "兄Ｅさん", "x": 20, "y": 120},
            {"id": "f", "name": "姉Ｆさん", "x": 140, "y": 120},
            {"id": "a", "name": "Ａさん", "role": "decedent", "sub": "（被相続人）", "x": 250, "y": 110},
            {"id": "b", "name": "妻Ｂさん", "x": 380, "y": 120},
        ],
        [
            {"type": "marriage", "a": "c", "b": "d"},
            {"type": "parent_bus", "from": ["c", "d"], "to": ["e", "f", "a"]},
            {"type": "marriage", "a": "a", "b": "b"},
        ],
        [],
    ),
}


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for did, payload in GAKKA_FAMILY_TREES.items():
        path = OUT_DIR / f"{did}.json"
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print("wrote", did)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
