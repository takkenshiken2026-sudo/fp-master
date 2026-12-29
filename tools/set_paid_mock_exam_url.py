#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""site-config.json の paidMockExam.url（有料模試の note 記事 URL）を書き換える。

  python3 tools/set_paid_mock_exam_url.py fp3 'https://note.com/shikaku_master/n/xxxxxxxxxxxx'
  python3 tools/set_paid_mock_exam_url.py fp2 'https://note.com/shikaku_master/n/yyyyyyyyyyyy'

url の行だけを書き換える（JSON 全体を整形し直さない）。価格・回数を変えるときは
site-config.json の priceLabel・scoreMeta・footnote を直接編集する（docs/paid-mock-exam.md）。
反映は python3 tools/fp_site_build.py（アプリの 05番・結果画面と、過去問ページの案内の両方）。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CONFIGS = {"fp3": ROOT / "site-config.json", "fp2": ROOT / "fp2" / "site-config.json"}
_URL_LINE_RE = re.compile(r'("paidMockExam"\s*:\s*\{[^{}]*?"url"\s*:\s*)"[^"]*"', re.S)


def main() -> int:
    ap = argparse.ArgumentParser(description="有料模試（note）の URL を設定する")
    ap.add_argument("grade", choices=sorted(CONFIGS), help="fp3（リポジトリ直下）または fp2（fp2/）")
    ap.add_argument("url", help="note 記事 URL（例: https://note.com/shikaku_master/n/xxxxxxxxxxxx）")
    args = ap.parse_args()

    url = args.url.strip()
    if not re.fullmatch(r"https://note\.com/[A-Za-z0-9_./-]+", url):
        print("error: note.com の URL を指定してください", file=sys.stderr)
        return 1

    path = CONFIGS[args.grade]
    text = path.read_text(encoding="utf-8")
    new, n = _URL_LINE_RE.subn(lambda m: f'{m.group(1)}"{url}"', text, count=1)
    if n != 1:
        print(f"error: {path.relative_to(ROOT)} に paidMockExam.url がありません", file=sys.stderr)
        return 1
    json.loads(new)  # 壊れた JSON を書かない
    path.write_text(new, encoding="utf-8")
    print(f"updated {path.relative_to(ROOT)}: paidMockExam.url = {url}")
    print("反映: python3 tools/fp_site_build.py")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
