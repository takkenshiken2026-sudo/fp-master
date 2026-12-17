# -*- coding: utf-8 -*-
"""公開データに書いてはいけない、試験制度・資格についての誤った表現の一覧と検査。

一度直した誤り（2026年12月の事実確認で見つけたもの）が、古い作業用スクリプトの再実行や
記事の書き直しで戻ってこないようにする。tools/validate_csv.py から呼ばれ、見つかるとエラーにする。

正しい内容は日本FP協会の試験要綱（https://www.jafp.or.jp/exam/outline/）で確認したもの。
新しい誤りを見つけて直したら、ここに (正規表現, 正しい内容) を足す。
"""

from __future__ import annotations

import csv
import re
from pathlib import Path

# (誤った表現を見つける正規表現, 正しい内容)
FORBIDDEN: list[tuple[str, str]] = [
    (r"受験票",
     "日本FP協会のCBT試験では受検票は発行されない。予約内容はCBTソリューションズの受検者ページで確認する"),
    (r"受検票(で|に記載|の会場|の開始|を保存|を確認|が正本|情報)",
     "受検票は発行されない。予約内容は受検者ページで確認する"),
    (r"同日2部制|同じ端末で実技|学科.{0,6}→休憩→実技",
     "学科と実技は科目ごとに日時を予約する（同日・別日どちらも可）。休憩を挟む2部制ではない"),
    (r"午前[＝=（(]学科|午後[＝=（(]実技",
     "午前学科・午後実技は旧ペーパー試験の形式。CBT試験は科目ごとに予約する"),
    (r"3級合格だけでは(足りない|申込めない|受検資格が足りず)|3級だけでは申込不可|3級合格＋α",
     "2級の受検資格は3級合格だけで満たせる"),
    (r"FP2級合格は必須ではありません|2級合格は(AFPの)?必須前提ではない",
     "AFPの登録には、AFP認定研修の修了と2級合格の両方が必要（税理士課程などの例外を除く）"),
    (r"合格率(は)?70％台|公表値が70％台",
     "日本FP協会のCBT試験の3級合格率は学科・実技とも8割台"),
    (r"協会マイページ|日本FP協会のマイページから",
     "2級・3級の申込はCBTソリューションズの受検者ページで行う"),
    (r"全国約300",
     "テストセンターの数は公式に確認できないため書かない"),
    (r"きんざい[^。]{0,20}(紙の試験|ペーパー試験)(で|を)(実施|受け)|きんざい（全商）",
     "きんざい（金融財政事情研究会）の2級・3級もCBT試験。全商ではない"),
    (r"有償のファイナンシャル・プランニングを行うには",
     "FP業務自体に資格は必須ではない（税務相談・投資助言などは別の法律で制限）"),
    (r"決済手数料(は)?(数百円|\d+円)|手数料\d+円程度|8,?500円前後|12,?000円前後|実質損\d+円前後",
     "事務手数料または払込手数料の額は公表されていない。「別途必要・額は予約時に確認」と書く"),
]

_COMPILED = [(re.compile(p), why) for p, why in FORBIDDEN]

# 公開されない管理用の列（修正履歴など。誤った表現を「直した」と書くことがある）
SKIP_COLUMNS = frozenset({"revision_note", "original_note"})


def find_forbidden(text: str) -> list[tuple[str, str]]:
    """text に含まれる誤った表現を (一致した文字列, 正しい内容) のリストで返す。"""
    hits: list[tuple[str, str]] = []
    for rx, why in _COMPILED:
        for m in rx.finditer(text or ""):
            hits.append((m.group(0), why))
    return hits


def scan_csv_files(data_dirs: list[Path]) -> list[tuple[Path, int, str, str, str]]:
    """data_dirs 直下の CSV を検査し、(path, 行番号, 列名, 一致した文字列, 正しい内容) を返す。"""
    out: list[tuple[Path, int, str, str, str]] = []
    for d in data_dirs:
        if not d.is_dir():
            continue
        for path in sorted(d.glob("*.csv")):
            with path.open(encoding="utf-8-sig", newline="") as fh:
                reader = csv.DictReader(fh)
                for line, row in enumerate(reader, start=2):
                    for col, value in row.items():
                        if col in SKIP_COLUMNS or not value or not isinstance(value, str):
                            continue
                        for hit, why in find_forbidden(value):
                            out.append((path, line, col or "", hit, why))
    return out


_TAG_RE = re.compile(r"<script.*?</script>|<style.*?</style>|<[^>]+>", re.S | re.I)


def scan_html_files(paths: list[Path]) -> list[tuple[Path, str, str]]:
    """生成済みの HTML（表示される文字だけ）を検査し、(path, 一致した文字列, 正しい内容) を返す。"""
    out: list[tuple[Path, str, str]] = []
    for path in paths:
        text = _TAG_RE.sub(" ", path.read_text(encoding="utf-8"))
        for hit, why in find_forbidden(text):
            out.append((path, hit, why))
    return out
