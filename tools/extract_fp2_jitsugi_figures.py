#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FP2級 実技の公表問題 PDF から、各問の資料（表・図・関係図など）を画像として切り出す。

  python3 tools/extract_fp2_jitsugi_figures.py \\
    --pdf-2025 path/to/j2_202505_q.pdf --pdf-2026 path/to/j2_202605_q.pdf

PDF は日本FP協会のサイト（https://www.jafp.or.jp/exam/mohan/）で公開されている。
切り出す範囲は data/fp2_jitsugi/y20XX.py の各問の fig（開始行・終了行の先頭文字列）で指定する。

出力:
  assets/q-diagrams/fp2-jitsugi-YYYY05-qNNN[-k].png   資料の画像
  data/question_diagrams/fp2-jitsugi-YYYY05-qNNN.json  資料の定義（pdf_figure、問題文の直後に表示）

テキスト抽出だと表が崩れて読めなくなるため、資料は画像で掲載する（文字情報は alt に入れる）。
画像は一度作ればよいので、本番ビルド（fp_site_build.py）では実行しない。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
warnings.filterwarnings("ignore")

try:
    import pymupdf  # noqa: E402
except ImportError as exc:  # pragma: no cover
    raise SystemExit("PyMuPDF が必要です: pip install pymupdf") from exc

from fp2_jitsugi import load_year, diagram_id  # noqa: E402

OUT_DIR = ROOT / "assets" / "q-diagrams"
DIAGRAM_DIR = ROOT / "data" / "question_diagrams"
FW = str.maketrans("０１２３４５６７８９", "0123456789")
FOOTER_RE = re.compile(r"－\s*\d+\s*－|２級\s*実技試験")
ZOOM = 2.0


def page_lines(page) -> list[tuple[float, float, str]]:
    """ページ内の行（上端 y、下端 y、文字列）。フッターは除く。"""
    out = []
    for block in page.get_text("dict").get("blocks") or []:
        for line in block.get("lines") or []:
            text = "".join(span.get("text", "") for span in line.get("spans") or []).strip()
            if not text or FOOTER_RE.search(text):
                continue
            out.append((line["bbox"][1], line["bbox"][3], text))
    out.sort()
    return out


def footer_top(page) -> float:
    ys = [
        line["bbox"][1]
        for block in page.get_text("dict").get("blocks") or []
        for line in block.get("lines") or []
        if FOOTER_RE.search("".join(s.get("text", "") for s in line.get("spans") or []))
    ]
    return min(ys) if ys else page.rect.height - 50


def question_anchor(doc, qno: int) -> tuple[int, float]:
    want = f"問{qno}"
    for pi in range(doc.page_count):
        for y0, _y1, text in page_lines(doc[pi]):
            if text.translate(FW).replace(" ", "") == want:
                return pi, y0
    raise LookupError(f"問{qno} が PDF に見つかりません")


def next_anchor_y(doc, pi: int, after_y: float) -> float | None:
    for y0, _y1, text in page_lines(doc[pi]):
        if y0 > after_y + 1 and re.fullmatch(r"問[０-９0-9]+", text.replace(" ", "")):
            return y0
    return None


def trim_bottom(pix_rect, page, rect):
    """切り出し範囲の下側の余白を詰める（白い行を除く）。"""
    pix = page.get_pixmap(matrix=pymupdf.Matrix(1, 1), clip=rect, alpha=False)
    w, h, n = pix.width, pix.height, pix.n
    data = pix.samples
    def dark(yy: int) -> int:
        row = data[yy * w * n:(yy + 1) * w * n]
        return sum(1 for k in range(0, len(row), n) if row[k] < 200)

    ink = [dark(yy) > 0 for yy in range(h)]
    last = max((yy for yy in range(h) if ink[yy]), default=0)
    # 下端に次の枠の上辺（横罫線）が紛れ込んだ場合は取り除く：
    # 最下部のインクの塊の最上行が長い横線で、その上が白い行なら、その横線から下を捨てる
    top = last
    while top > 0 and ink[top - 1]:
        top -= 1
    if last - top <= 12 and dark(top) > w * 0.4 and top >= 5 and not any(ink[top - k] for k in range(1, 3)):
        last = top - 1
        while last > 0 and not ink[last]:
            last -= 1
    return pymupdf.Rect(rect.x0, rect.y0, rect.x1, min(rect.y1, rect.y0 + last + 3))


def crop_rects(doc, qno: int, specs: list) -> list[tuple[int, "pymupdf.Rect"]]:
    pi, y = question_anchor(doc, qno)
    out = []
    for start, end in specs:
        found = None
        p, yy = pi, y
        while p < doc.page_count and found is None:
            for y0, _y1, text in page_lines(doc[p]):
                if (p > pi or y0 > yy + 1) and text.startswith(start):
                    found = (p, y0)
                    break
            if found is None:
                p, yy = p + 1, -1
        if found is None:
            raise LookupError(f"問{qno}: 開始行「{start}」が見つかりません")
        p, y0 = found
        page = doc[p]
        y1 = None
        if end:
            for ly0, _ly1, text in page_lines(page):
                if ly0 > y0 + 1 and text.startswith(end):
                    y1 = ly0 - 4
                    break
            if y1 is None:
                raise LookupError(f"問{qno}: 終了行「{end}」が「{start}」の後に見つかりません")
        else:
            nxt = next_anchor_y(doc, p, y0)
            y1 = (nxt - 6) if nxt else footer_top(page) - 8
        rect = pymupdf.Rect(36, y0 - 6, page.rect.width - 36, y1)
        rect = trim_bottom(None, page, rect)
        out.append((p, rect))
        pi, y = p, y1
    return out


def save_png(pix, path: Path) -> None:
    """白黒の資料なので、グレースケール16階調に減色して容量を抑える。"""
    from PIL import Image

    img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples).convert("L")
    img.quantize(colors=16).save(path, optimize=True)


def alt_text(doc, p: int, rect) -> str:
    text = doc[p].get_text("text", clip=rect)
    text = re.sub(r"[ 　]+", " ", text)
    text = re.sub(r"\s*\n\s*", " ", text).strip()
    return text[:600]


def extract(pdf_path: Path, year: int) -> int:
    doc = pymupdf.open(pdf_path)
    q = load_year(year)
    n = 0
    for qno, d in sorted(q.items()):
        specs = d.get("fig") or []
        if not specs:
            continue
        did = diagram_id(year, qno)
        sections = []
        for k, (p, rect) in enumerate(crop_rects(doc, qno, specs), start=1):
            name = f"{did}.png" if len(specs) == 1 else f"{did}-{k}.png"
            OUT_DIR.mkdir(parents=True, exist_ok=True)
            pix = doc[p].get_pixmap(matrix=pymupdf.Matrix(ZOOM, ZOOM), clip=rect, alpha=False)
            save_png(pix, OUT_DIR / name)
            sections.append(
                {
                    "type": "pdf_figure",
                    "src": f"assets/q-diagrams/{name}",
                    "alt": alt_text(doc, p, rect) or "試験資料",
                }
            )
        DIAGRAM_DIR.mkdir(parents=True, exist_ok=True)
        (DIAGRAM_DIR / f"{did}.json").write_text(
            json.dumps(
                {"type": "fp_materials", "position": "after_stem", "sections": sections},
                ensure_ascii=False,
                indent=1,
            )
            + "\n",
            encoding="utf-8",
        )
        n += 1
    print(f"{pdf_path.name}: {n} 問の資料を書き出しました")
    return n


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pdf-2025", type=Path, required=True)
    ap.add_argument("--pdf-2026", type=Path, required=True)
    args = ap.parse_args()
    extract(args.pdf_2025, 2025)
    extract(args.pdf_2026, 2026)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
