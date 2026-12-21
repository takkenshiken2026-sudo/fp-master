# -*- coding: utf-8 -*-
"""
FPマスター固有の過去問 SEO 拡張（テンプレ同期の対象外：tools/template_site_only.paths）。

tools/build_past_question_pages.py が、このファイルがあれば次を呼ぶ。
  - build_past_root_hub_html(...)   … q/past/index.html（過去問一覧 q/index.html への転送ページ）。
                                       あわせて年度別・学科／実技別・分野別の入口ページを書き出す。
  - build_past_index_nav_html(...)  … 過去問一覧の上部に置く「年度・区分・分野から選ぶ」
  - past_index_copy(...)            … 過去問一覧の title・説明文・H1・リード文

入口ページを作る理由:
  「FP3級 過去問 2025」「FP3級 過去問 実技」「FP3級 過去問 タックスプランニング」のように、
  年度・区分・分野を足して検索する人の受け皿が、過去問一覧 1 ページしかなかったため。
  各ページは問題数・内訳などをデータから組み立て、同じ文面の量産にしない。

問題番号は site-config.json の pastQuestionNumbering で公式の番号（学科 問31 など）に読み替える。
"""

from __future__ import annotations

import html
import json
from pathlib import Path

from tools.build_past_question_pages import (
    HEAD_FONTS,
    Q_INDEX_CSS_VER,
    ROOT,
    build_index_table_row,
    guide_links_for_page,
    load_guide_articles,
    page_qlabel,
    page_sort_key,
    past_year_label,
    public_url,
    rel_href,
)
from tools.html_footer import (
    ROBOTS_INDEX_FOLLOW,
    breadcrumb_html,
    shell_body_class,
    site_page_footer,
    site_page_header,
    site_page_wrap_close,
    site_page_wrap_open,
)
from tools.q_page_seo import past_official_number, past_year_only, short_exam_label
from tools.seo_editorial_chrome import seo_brand_asset_tags
from tools.site_config import CONFIG, brand_name, clean_origin

KIND_SLUG = {"学科": "gakka", "実技": "jitsugi"}
JITSUGI_NAME = "実技（資産設計提案業務）"


# ---------------------------------------------------------------------------
# データの整理
# ---------------------------------------------------------------------------


def _fields() -> list[tuple[str, str]]:
    """(分野ID, 分野名)。site-config.json の fields の順（試験の科目順）。"""
    out = []
    for f in CONFIG.get("fields") or []:
        if isinstance(f, dict) and f.get("id") and f.get("name"):
            out.append((str(f["id"]), str(f["name"])))
    return out


def _kind(page: dict) -> str:
    off = past_official_number(page["qno"], past_year_label(page))
    if off and off[0]:
        return off[0]
    return "実技" if "実技" in past_year_label(page) else "学科"


def _subkind(page: dict) -> str:
    """年度表示の括弧の中（例: 学科・正誤式／学科・三答択／実技）。"""
    label = past_year_label(page)
    i = label.rfind("（")
    return label[i + 1 : -1] if i >= 0 and label.endswith("）") else _kind(page)


def _sorted(pages: list[dict]) -> list[dict]:
    return sorted(pages, key=lambda p: (-p["year"], *page_sort_key(p)))


def _year_text(page: dict) -> str:
    return past_year_only(past_year_label(page)) or f"{page['year']}年"


def _years(pages: list[dict]) -> list[int]:
    return sorted({p["year"] for p in pages}, reverse=True)


def _year_range(pages: list[dict]) -> str:
    ys = sorted({p["year"] for p in pages})
    if not ys:
        return ""
    return f"{ys[0]}年" if len(ys) == 1 else f"{ys[0]}〜{ys[-1]}年"


def _grade() -> str:
    return short_exam_label().replace("FP", "")  # 例: 3級


def _hub_paths(pages: list[dict]) -> dict:
    fields = {name: fid for fid, name in _fields()}
    return {
        "years": {y: f"q/past/y{y}/index.html" for y in _years(pages)},
        "kinds": {k: f"q/past/{slug}/index.html" for k, slug in KIND_SLUG.items() if any(_kind(p) == k for p in pages)},
        "fields": {
            name: f"q/past/field/{fid}/index.html"
            for name, fid in fields.items()
            if any(p["category"] == name for p in pages)
        },
    }


def _num_range(pages: list[dict]) -> str:
    nums = sorted(past_official_number(p["qno"], past_year_label(p))[1] for p in pages if past_official_number(p["qno"], past_year_label(p)))
    return f"問{nums[0]}〜{nums[-1]}" if nums else ""


# ---------------------------------------------------------------------------
# HTML 部品
# ---------------------------------------------------------------------------


def _chips(rel_path: Path, items: list[tuple[str, str]], current: str = "") -> str:
    out = []
    for label, target in items:
        if target == current:
            out.append(f'<span class="related-link" aria-current="page">{html.escape(label)}</span>')
        else:
            out.append(f'<a class="related-link" href="{html.escape(rel_href(rel_path, target))}">{html.escape(label)}</a>')
    return f'<div class="related-box"><div class="related-links">{"".join(out)}</div></div>'


def build_past_index_nav_html(pages: list[dict], rel_path: Path, *, current: str = "") -> str:
    """「年度・区分・分野から選ぶ」入口（過去問一覧と各入口ページの共通部品）。"""
    if not pages:
        return ""
    hubs = _hub_paths(pages)
    by_year = {y: [p for p in pages if p["year"] == y] for y in hubs["years"]}
    year_items = [(f"{_year_text(by_year[y][0])}（{len(by_year[y])}問）", path) for y, path in hubs["years"].items()]
    kind_items = []
    for k, path in hubs["kinds"].items():
        n = sum(1 for p in pages if _kind(p) == k)
        kind_items.append((f"{JITSUGI_NAME if k == '実技' else k}（{n}問）", path))
    field_items = [
        (f"{name}（{sum(1 for p in pages if p['category'] == name)}問）", path) for name, path in hubs["fields"].items()
    ]
    return (
        # q-related: 問題ページの「関連ページ」と同じ横並びのボタン表示（site-pages.css）
        '<section class="q-block q-related q-past-nav" aria-labelledby="q-past-nav-h">'
        '<h2 id="q-past-nav-h" class="q-h2">年度・学科／実技・分野から選ぶ</h2>'
        '<p class="q-similar-lead">年度別のページは本番と同じ順番（学科 問1から）に並んでいるので、上から順に解けば本番1回分の演習になります。</p>'
        f'<h3 class="q-exp-h3">年度で選ぶ</h3>{_chips(rel_path, year_items, current)}'
        f'<h3 class="q-exp-h3">学科・実技で選ぶ</h3>{_chips(rel_path, kind_items, current)}'
        f'<h3 class="q-exp-h3">分野で選ぶ</h3>{_chips(rel_path, field_items, current)}'
        "</section>"
    )


def _table(rel_path: Path, pages: list[dict], *, caption_id: str) -> str:
    rows = []
    for p in pages:
        pg = dict(p)
        pg["href_rel"] = rel_href(rel_path, p["rel_path"])
        rows.append(build_index_table_row(pg))
    return (
        '<div class="q-year-table-wrap">'
        f'<table class="q-year-table" aria-labelledby="{caption_id}">'
        '<thead><tr><th scope="col">問</th><th scope="col">分野</th><th scope="col">問題文（抜粋）</th></tr></thead>'
        f'<tbody>{"".join(rows)}</tbody></table></div>'
    )


def _section(rel_path: Path, sec_id: str, heading: str, pages: list[dict], note: str = "") -> str:
    note_html = f'<p class="q-similar-lead">{html.escape(note)}</p>' if note else ""
    return (
        f'<section class="q-block" aria-labelledby="{sec_id}">'
        f'<h2 id="{sec_id}" class="q-h2">{html.escape(heading)}</h2>{note_html}'
        f"{_table(rel_path, pages, caption_id=sec_id)}</section>"
    )


def _breakdown_table(rows: list[tuple[str, list[int]]], cols: list[str]) -> str:
    head = "".join(f'<th scope="col">{html.escape(c)}</th>' for c in cols)
    body = "".join(
        f'<tr><th scope="row">{html.escape(name)}</th>{"".join(f"<td>{n}</td>" for n in nums)}</tr>' for name, nums in rows
    )
    return (
        '<div class="q-year-table-wrap"><table class="q-year-table q-past-breakdown">'
        f'<thead><tr><th scope="col">分野</th>{head}</tr></thead><tbody>{body}</tbody></table></div>'
    )


def _related_links(rel_path: Path, items: list[tuple[str, str]]) -> str:
    if not items:
        return ""
    links = "".join(
        f'<a class="related-link" href="{html.escape(rel_href(rel_path, t))}">{html.escape(label)}</a>' for t, label in items
    )
    return (
        '<section class="q-block q-related" aria-labelledby="q-related-h">'
        '<h2 id="q-related-h" class="q-h2">関連ページ</h2>'
        f'<div class="related-box"><div class="related-links">{links}</div></div></section>'
    )


def _page(rel_path: Path, *, title: str, desc: str, h1: str, lead: str, body: str, crumb: str, base: str) -> str:
    depth = len(rel_path.parent.parts)
    up = "/".join([".."] * depth)
    canonical = public_url(base, rel_path.as_posix())
    crumbs = [("トップ", "index.html"), ("過去問一覧", "q/index.html"), (crumb, None)]
    ld = {
        "@context": "https://schema.org",
        "@graph": [
            {
                "@type": "CollectionPage",
                "@id": f"{canonical}#webpage",
                "url": canonical,
                "name": title,
                "description": desc,
                "inLanguage": "ja-JP",
            },
            {
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {
                        "@type": "ListItem",
                        "position": i,
                        "name": name,
                        "item": public_url(base, href) if href else canonical,
                    }
                    for i, (name, href) in enumerate(crumbs, start=1)
                ],
            },
        ],
    }
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
{seo_brand_asset_tags(rel_path)}
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{html.escape(title)}</title>
<meta name="description" content="{html.escape(desc)}">
{ROBOTS_INDEX_FOLLOW}
<link rel="canonical" href="{html.escape(canonical)}">
<meta property="og:type" content="website">
<meta property="og:title" content="{html.escape(title)}">
<meta property="og:description" content="{html.escape(desc)}">
<meta property="og:url" content="{html.escape(canonical)}">
<meta name="twitter:card" content="summary_large_image">
{HEAD_FONTS}
<link rel="stylesheet" href="{up}/site-pages.css?v={Q_INDEX_CSS_VER}">
<link rel="stylesheet" href="{up}/site-theme.css">
<script type="application/ld+json">
{json.dumps(ld, ensure_ascii=False, indent=2)}
</script>
</head>
<body class="{shell_body_class('q-index-page q-past-hub-page')}">
{site_page_wrap_open()}
{site_page_header(rel_path, current="q")}
<main class="site-page-main">
  {breadcrumb_html(rel_path, crumbs)}
  <h1>{html.escape(h1)}</h1>
  <p class="site-page-lead">{html.escape(lead)}</p>
  {body}
</main>
{site_page_footer(rel_path, current="q")}
{site_page_wrap_close()}
</body>
</html>
"""


# ---------------------------------------------------------------------------
# 各入口ページ
# ---------------------------------------------------------------------------


def _app_link(rel_path: Path) -> tuple[str, str]:
    return ("index.html#past", "アプリで年度・分野を選んで解く")


def _reiwa(year: int) -> str:
    """西暦の年を令和の年に（例: 2025 → 令和7年）。「FP3級 過去問 令和7年」で検索する人向けに年度ページで併記する。"""
    n = year - 2018
    if n < 1:
        return ""
    return "令和元年" if n == 1 else f"令和{n}年"


def _play_block(rel_path: Path, year: int, yt: str, total: int, gakka: int, jitsugi: int) -> str:
    """この回をアプリで本番と同じ順番に通しで解く入口（index.html#past-year-YYYY を受けてアプリが出題する）。"""
    def href(suffix: str = "") -> str:
        return html.escape(rel_href(rel_path, f"index.html#past-year-{year}{suffix}"))

    subs = []
    if gakka:
        subs.append(f'<a class="related-link" href="{href("-gakka")}">学科だけ解く（{gakka}問）</a>')
    if jitsugi:
        subs.append(f'<a class="related-link" href="{href("-jitsugi")}">実技だけ解く（{jitsugi}問）</a>')
    return (
        '<section class="q-block q-related q-past-play" aria-labelledby="q-past-play-h">'
        f'<h2 id="q-past-play-h" class="q-h2">この回を通しで解く</h2>'
        f'<p class="q-past-play-lead">{html.escape(yt)}の全{total}問を、本番と同じ順番（学科 問1から）でアプリで解けます。'
        "解き終わると正答率と問題ごとの正誤が表示され、間違えた問題だけを解き直せます。"
        "分野ごとの正答率は「記録・分析」で確認できます（記録はこのブラウザに保存）。</p>"
        f'<p><a class="q-past-play-btn" href="{href()}">全{total}問を通しで解く</a></p>'
        + (f'<div class="related-links">{"".join(subs)}</div>' if subs else "")
        + "</section>"
    )


def _year_page(pages: list[dict], year: int, all_pages: list[dict], base: str, guides: list[dict]) -> tuple[Path, str]:
    rel = Path(f"q/past/y{year}/index.html")
    ex, grade = short_exam_label(), _grade()
    ps = sorted([p for p in all_pages if p["year"] == year], key=page_sort_key)
    yt = _year_text(ps[0])
    gakka = [p for p in ps if _kind(p) == "学科"]
    jitsugi = [p for p in ps if _kind(p) == "実技"]
    rw = _reiwa(year)
    yt_rw = f"{yt}（{rw}）" if rw else yt
    title = f"{ex} 過去問 {yt_rw} 学科{len(gakka)}問・実技{len(jitsugi)}問 全問解説｜{brand_name()}"
    h1 = f"{ex} 過去問 {yt}（学科・実技 全{len(ps)}問）"
    lead = (
        f"日本FP協会が{yt_rw}した{grade}FP技能検定の試験問題を、全{len(ps)}問、解答・解説付きで掲載しています。"
        f"学科{len(gakka)}問・実技{len(jitsugi)}問を本番と同じ問題番号・順番で並べているので、"
        "上から順に解けば本番1回分の演習になります。分野ごとの問題数は下の表で確認できます。"
    )
    desc = (
        f"{ex}の過去問（{yt_rw}）全{len(ps)}問を無料で解説。学科{len(gakka)}問・実技{len(jitsugi)}問を"
        f"本番と同じ問題番号で掲載し、問題ごとに正解の理由・ほかの選択肢・覚え方を確認できます。"
    )
    fields = [name for _, name in _fields()]
    breakdown = _breakdown_table(
        [(f, [sum(1 for p in gakka if p["category"] == f), sum(1 for p in jitsugi if p["category"] == f)]) for f in fields],
        ["学科", "実技"],
    )
    sections = []
    for sub in dict.fromkeys(_subkind(p) for p in ps):
        sp = [p for p in ps if _subkind(p) == sub]
        name = sub.replace("学科・", "学科（") + "）" if sub.startswith("学科・") else (JITSUGI_NAME if sub == "実技" else sub)
        note = ""
        if "正誤式" in sub:
            note = "文章が正しい（適切）か誤り（不適切）かを答える問題です。"
        elif "三答択" in sub:
            note = "3つの選択肢から1つを選ぶ問題です。"
        elif sub == "実技":
            note = "資料（表・図）を読み取って答える問題です。資料は各問題のページに載せています。"
        sections.append(_section(rel, f"sec-{len(sections) + 1}", f"{name} {_num_range(sp)}", sp, note))
    other_years = [(p, f"{t}の過去問") for y, p in _hub_paths(all_pages)["years"].items() if y != year for t in [_year_text([q for q in all_pages if q["year"] == y][0])]]
    body = (
        _play_block(rel, year, yt, len(ps), len(gakka), len(jitsugi))
        + f'<section class="q-block" aria-labelledby="q-breakdown-h"><h2 id="q-breakdown-h" class="q-h2">分野別の問題数</h2>{breakdown}</section>'
        + "".join(sections)
        + build_past_index_nav_html(all_pages, rel, current=rel.as_posix())
        + _related_links(rel, [("q/index.html", "過去問一覧（すべての年度）"), *other_years, _app_link(rel)])
    )
    return rel, _page(rel, title=title, desc=desc, h1=h1, lead=lead, body=body, crumb=yt, base=base)


def _kind_page(kind: str, all_pages: list[dict], base: str, guides: list[dict]) -> tuple[Path, str]:
    rel = Path(f"q/past/{KIND_SLUG[kind]}/index.html")
    ex, grade = short_exam_label(), _grade()
    ps = _sorted([p for p in all_pages if _kind(p) == kind])
    yr = _year_range(ps)
    years = _years(ps)
    per_year = len([p for p in ps if p["year"] == years[0]]) if years else 0
    name = JITSUGI_NAME if kind == "実技" else "学科"
    subs = list(dict.fromkeys(_subkind(p) for p in ps))
    if kind == "学科" and len(subs) > 1:
        parts = []
        for s in subs:
            sp = [p for p in ps if _subkind(p) == s and p["year"] == years[0]]
            parts.append(f"{s.replace('学科・', '')}{len(sp)}問（{_num_range(sp)}）")
        fmt = "1回分は" + "・".join(parts) + "です。"
    else:
        fmt = f"1回分は{per_year}問です。"
    # 例: FP3級 過去問 実技（資産設計提案業務・全60問・2024〜2026年公表）（括弧を重ねない）
    paren = "資産設計提案業務・" if kind == "実技" else ""
    title = f"{ex} 過去問 {kind}（{paren}全{len(ps)}問・{yr}公表）解答・解説｜{brand_name()}"
    h1 = f"{ex} 過去問 {kind}（{paren}{yr}公表・全{len(ps)}問）"
    lead = (
        f"{grade}FP技能検定の{name}の過去問を、{yr}に公表された{len(years)}回分・全{len(ps)}問まとめました。"
        f"{fmt}年度ごとに本番と同じ問題番号で並べています。"
    )
    if kind == "実技":
        lead += "実技は資料（表・図）の読み取りと計算が中心です。苦手な分野は下の表で問題数を確かめ、分野別のページで続けて解けます。"
    else:
        lead += "学科は6分野から幅広く出題されます。分野ごとの問題数は下の表で確認できます。"
    desc = (
        f"{ex}の{name}の過去問{len(ps)}問（{yr}公表）を無料で全問解説。"
        f"年度ごとに本番と同じ問題番号で掲載し、分野別の問題数もまとめています。"
    )
    fields = [n for _, n in _fields()]
    breakdown = _breakdown_table(
        [(f, [sum(1 for p in ps if p["category"] == f and p["year"] == y) for y in years]) for f in fields],
        [_year_text([p for p in ps if p["year"] == y][0]) for y in years],
    )
    sections = [
        _section(rel, f"sec-{y}", f"{_year_text(sp[0])}の{name}（{len(sp)}問）", sp)
        for y in years
        for sp in [[p for p in ps if p["year"] == y]]
    ]
    other = [(p, f"{JITSUGI_NAME if k == '実技' else k}の過去問") for k, p in _hub_paths(all_pages)["kinds"].items() if k != kind]
    body = (
        f'<section class="q-block" aria-labelledby="q-breakdown-h"><h2 id="q-breakdown-h" class="q-h2">分野別・年度別の問題数</h2>{breakdown}</section>'
        + "".join(sections)
        + build_past_index_nav_html(all_pages, rel, current=rel.as_posix())
        + _related_links(rel, [("q/index.html", "過去問一覧（学科・実技すべて）"), *other, _app_link(rel)])
    )
    return rel, _page(rel, title=title, desc=desc, h1=h1, lead=lead, body=body, crumb=name, base=base)


def _field_page(fid: str, fname: str, all_pages: list[dict], base: str, guides: list[dict]) -> tuple[Path, str]:
    rel = Path(f"q/past/field/{fid}/index.html")
    ex, grade = short_exam_label(), _grade()
    ps = _sorted([p for p in all_pages if p["category"] == fname])
    yr = _year_range(ps)
    years = _years(ps)
    n_g = sum(1 for p in ps if _kind(p) == "学科")
    n_j = sum(1 for p in ps if _kind(p) == "実技")
    title = f"{ex} 過去問 {fname}（全{len(ps)}問）解答・解説｜{brand_name()}"
    h1 = f"{ex} 過去問 {fname}（{yr}公表・全{len(ps)}問）"
    lead = (
        f"{grade}FP技能検定の過去問（{yr}公表）から、{fname}の問題だけを集めました。"
        f"学科{n_g}問・実技{n_j}問、あわせて{len(ps)}問です。"
        "同じ分野を続けて解くと、毎回問われる論点と数値が見えてきます。用語の意味は用語解説で確認できます。"
    )
    desc = (
        f"{ex}の{fname}の過去問{len(ps)}問（学科{n_g}問・実技{n_j}問、{yr}公表）を無料で全問解説。"
        "年度・問題番号つきで一覧でき、各問題のページで正解の理由と覚え方を確認できます。"
    )
    sections = [
        _section(rel, f"sec-{y}", f"{_year_text(sp[0])}の{fname}（{len(sp)}問）", sp)
        for y in years
        for sp in [[p for p in ps if p["year"] == y]]
    ]
    rel_items: list[tuple[str, str]] = [("q/index.html", "過去問一覧（すべての分野）")]
    try:
        from tools.build_glossary_pages import field_hub_slug
        from tools.knowledge_hub_seo import field_hub_page_exists

        if field_hub_page_exists(fname):
            rel_items.append((f"terms/{field_hub_slug(fname)}/index.html", f"{fname}の用語一覧"))
    except ImportError as e:  # テンプレの関数名が変わったときに気づけるようにする
        raise RuntimeError(f"用語一覧へのリンクを作れません: {e}") from e
    rel_items += [(h, t) for h, t in guide_links_for_page(fname, guides)]
    rel_items.append(_app_link(rel))
    body = (
        "".join(sections)
        + build_past_index_nav_html(all_pages, rel, current=rel.as_posix())
        + _related_links(rel, rel_items)
    )
    return rel, _page(rel, title=title, desc=desc, h1=h1, lead=lead, body=body, crumb=fname, base=base)


def write_past_hub_pages(pages: list[dict], base: str) -> list[Path]:
    guides = load_guide_articles()
    out: list[tuple[Path, str]] = []
    for y in _years(pages):
        out.append(_year_page(pages, y, pages, base, guides))
    for kind in _hub_paths(pages)["kinds"]:
        out.append(_kind_page(kind, pages, base, guides))
    for fid, fname in _fields():
        if any(p["category"] == fname for p in pages):
            out.append(_field_page(fid, fname, pages, base, guides))
    written = []
    for rel, text in out:
        f = ROOT / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")
        written.append(rel)
    return written


# ---------------------------------------------------------------------------
# build_past_question_pages.py から呼ばれる入口
# ---------------------------------------------------------------------------


def build_past_root_hub_html(years, pages, origin, brand, exam) -> str:  # noqa: ARG001
    """q/past/index.html。入口ページを書き出したうえで、過去問一覧（q/index.html）への転送ページを返す。

    /q/past/ は過去問一覧と同じ役割になるため、検索には載せず（noindex）一覧へ転送する。
    """
    base = (origin or clean_origin()).rstrip("/")
    written = write_past_hub_pages(pages, base)
    print(f"過去問の入口ページ: {len(written)} ページ（年度別・学科／実技別・分野別）")
    target = public_url(base, "q/index.html")
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="robots" content="noindex, follow">
<title>過去問一覧へ移動します｜{html.escape(brand_name())}</title>
<link rel="canonical" href="{html.escape(target)}">
<meta http-equiv="refresh" content="0; url=../index.html">
</head>
<body>
<p><a href="../index.html">過去問一覧へ移動します</a></p>
</body>
</html>
"""


def past_index_copy(pages: list[dict]) -> dict[str, str]:
    """過去問一覧（q/index.html）の title・説明文・H1・リード文。"""
    if not pages:
        return {}
    ex, grade = short_exam_label(), _grade()
    yr = _year_range(pages)
    published = "・".join(dict.fromkeys(_year_text(p) for p in _sorted(pages)))
    n_g = sum(1 for p in pages if _kind(p) == "学科")
    n_j = sum(1 for p in pages if _kind(p) == "実技")
    return {
        "title": f"{ex} 過去問【無料・全{len(pages)}問解説】{yr}公表 学科・実技｜{brand_name()}",
        "h1": f"{ex} 過去問（{yr}公表・学科／実技 全{len(pages)}問）",
        "description": (
            f"{ex}の過去問{len(pages)}問（日本FP協会の{published}問題）を全問解説付きで無料公開。"
            f"学科{n_g}問・実技{n_j}問を本番と同じ問題番号で掲載し、年度別・学科／実技別・分野別に解けます。"
        ),
        "lead": (
            f"日本FP協会が公表した{grade}FP技能検定の試験問題（{published}）を、"
            f"学科{n_g}問・実技{n_j}問、すべて解答・解説付きで掲載しています。"
            "問題番号は本番と同じです。年度・学科／実技・分野から選ぶか、キーワード検索で問題を探せます。"
        ),
    }
