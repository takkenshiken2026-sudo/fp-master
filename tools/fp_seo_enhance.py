#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
FPマスター固有の SEO・表示速度の仕上げ。tools/fp_site_build.py から呼ばれる。

テンプレ（exam-site-shell）の共通ファイルに手を入れると同期で消えるため、
生成物に対する後処理としてここにまとめる（何度実行しても結果は同じ）。

  1. アプリ（index.html・fp2/index.html）の問題データ（約1.3MB）を、描画を止めずに読み込む
     - 旧: <body> の途中で3つのデータ JS を同期読み込み → ダウンロードが終わるまで画面が出ない
     - 新: 並列・非同期で読み込み、読み終えたらアプリ本体のスクリプトを元の順番どおりに実行する
  2. Google Fonts の CSS を描画を止めない読み込みにする（全ページ）
  3. 内部リンクを、リンク先ページの正規 URL（canonical）の形にそろえる
     例: articles/xxx/index.html → articles/xxx/、index.html → ./（正規 URL が / のトップ）
  4. 404.html（存在しない URL で表示するページ）を置く
  5. サイトマップの lastmod を「本文が変わった日」にする
     ビルドのたびにファイルの更新日時が新しくなり、全 URL の lastmod がビルド日になっていた。
     本文（<main>）・title・description のハッシュを data/sitemap_lastmod.json に記録し、
     変わったページだけ日付を更新する。

  python3 tools/fp_seo_enhance.py            # 生成物（リポジトリ直下と public_site/）に適用
  python3 tools/fp_seo_enhance.py --check    # 適用済みか検査（未適用なら終了コード 1）
"""

from __future__ import annotations

import argparse
import datetime as _dt
import hashlib
import json
import posixpath
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
PUBLIC = ROOT / "public_site"
LASTMOD_JSON = ROOT / "data" / "sitemap_lastmod.json"
JST = _dt.timezone(_dt.timedelta(hours=9))

# サイト（FP3級＝直下、FP2級＝fp2/）ごとの SPA
SPA_FILES = ("index.html", "fp2/index.html")
DATA_SCRIPTS = (
    "exam-site-data-practice.js",
    "exam-site-data-past.js",
    "exam-site-data-ichimondou.js",
)
DEFERRED_TYPE = "text/x-app-deferred"
LOADER_MARKER = "<!-- FP_ASYNC_DATA_LOADER -->"

# 生成物のうち処理対象の HTML（data/・tools/・docs/ などの作業用フォルダは除く）
HTML_DIRS = ("articles", "q", "terms", "fp2")
HTML_TOP_FILES = ("index.html", "about.html", "privacy.html", "contact.html", "related-sites.html", "404.html")
SKIP_PARTS = {"data", "docs", "tools", "sites", "reports", ".git", ".github", ".cursor", "public_site", "node_modules"}


# ---------------------------------------------------------------------------
# 1. アプリの問題データを非同期で読み込む
# ---------------------------------------------------------------------------

_DATA_TAGS_RE = re.compile(
    r'<script src="exam-site-data-practice\.js"></script>\s*'
    r'<script src="exam-site-data-past\.js"></script>\s*'
    r'<script src="exam-site-data-ichimondou\.js"></script>\s*'
    r"<script>"
)

# アプリ本体の初期画面を開く処理。旧来は DOMContentLoaded を待っていたが、
# 非同期化後はデータ読み込み後に本体を実行するため、全スクリプト実行後の合図を待つ。
_BOOT_OLD = (
    "  if(document.readyState==='loading') document.addEventListener('DOMContentLoaded', openInitialPage);\n"
    "  else openInitialPage();"
)
_BOOT_NEW = (
    "  if(window.__appScriptsPending) document.addEventListener('app:scripts-ready', openInitialPage, {once:true});\n"
    "  else if(document.readyState==='loading') document.addEventListener('DOMContentLoaded', openInitialPage);\n"
    "  else openInitialPage();"
)


def _loader_script() -> str:
    srcs = ",".join(f"'{s}'" for s in DATA_SCRIPTS)
    return f"""{LOADER_MARKER}
<script>
/* 問題データ（約1.3MB）を描画を止めずに並列で読み込み、読み終えてから
   アプリ本体（type="{DEFERRED_TYPE}" のスクリプト）を元の順番どおりに実行する。 */
(function(){{
  window.__appScriptsPending=true;
  var srcs=[{srcs}], left=srcs.length;
  function runApp(){{
    var list=document.querySelectorAll('script[type="{DEFERRED_TYPE}"]');
    for(var i=0;i<list.length;i++){{
      var o=list[i], n=document.createElement('script');
      n.text=o.text;
      o.parentNode.replaceChild(n,o);
    }}
    window.__appScriptsPending=false;
    document.dispatchEvent(new Event('app:scripts-ready'));
  }}
  function done(){{
    if(--left>0) return;
    if(document.readyState==='loading') document.addEventListener('DOMContentLoaded', runApp);
    else runApp();
  }}
  srcs.forEach(function(src){{
    var s=document.createElement('script');
    s.src=src; s.async=false; s.onload=done; s.onerror=done;
    document.head.appendChild(s);
  }});
}})();
</script>
"""


def apply_async_data(text: str) -> str:
    """SPA の index.html を非同期読み込みの形にする（適用済みならそのまま返す）。"""
    if LOADER_MARKER in text:
        return text
    if not _DATA_TAGS_RE.search(text):
        raise SystemExit("fp_seo_enhance: index.html のデータ読み込み（3つの <script src>）が見つかりません")
    if _BOOT_OLD not in text:
        raise SystemExit("fp_seo_enhance: index.html の初期画面を開く処理（openInitialPage）が見つかりません")
    # データ JS ＋ 直後のアプリ本体 → ローダー ＋ 遅延実行するアプリ本体
    text = _DATA_TAGS_RE.sub(lambda _m: _loader_script() + f'<script type="{DEFERRED_TYPE}">', text, count=1)
    text = text.replace(_BOOT_OLD, _BOOT_NEW, 1)
    # アプリ本体より後ろにある素の <script>（ツールチップ・SRS など）も同じ順番で遅延実行する
    head, sep, tail = text.partition(f'<script type="{DEFERRED_TYPE}">')
    ga = tail.find("<script>window.__GA4_MEASUREMENT_ID__")
    if ga < 0:
        raise SystemExit("fp_seo_enhance: index.html の GA4 設定スクリプトが見つかりません")
    tail = tail[:ga].replace("<script>\n", f'<script type="{DEFERRED_TYPE}">\n') + tail[ga:]
    return head + sep + tail


_SPA_DUP_CRUMB_RE = re.compile(
    r'<li class="breadcrumb-item"><a href="/" title="FP[23]級マスター">FP[23]級マスター</a></li>\s*'
    r'(<li class="breadcrumb-item"><a href=")[^"]*(" onclick="event\.preventDefault\(\);gotoPage\(\'quiz-start\'\)" title=")[^"]*(">)[^<]*(</a></li>)'
)
_SPA_TOP_CRUMB_RE = re.compile(
    r'(<li class="breadcrumb-item"><a href=")[^"]*(" onclick="event\.preventDefault\(\);gotoPage\(\'quiz-start\'\)" title=")[^"]*(">)[^<]*(</a></li>)'
)


def fix_spa_markup(text: str, home: str) -> str:
    """アプリ画面のパンくずと、href のないリンクを直す。

    - パンくずの先頭に、行き先が同じ「FP3級マスター」と「トップ」が2つ並んでいた。
      FP2級では両方とも FP3級のトップ（/）を指していた。1つにまとめ、行き先をその級のトップにする。
    - 「パスワードを忘れた方はこちら」が href のない <a> で、クロールできないリンクと判定されていた。
    """
    text = _SPA_DUP_CRUMB_RE.sub(lambda m: f"{m.group(1)}{home}{m.group(2)}トップ{m.group(3)}トップ{m.group(4)}", text)
    text = _SPA_TOP_CRUMB_RE.sub(lambda m: f"{m.group(1)}{home}{m.group(2)}トップ{m.group(3)}トップ{m.group(4)}", text)
    text = text.replace(
        '<a onclick="sendPasswordReset()">',
        '<a href="#" role="button" onclick="sendPasswordReset();return false;">',
    )
    # FP2級（/fp2/ 配下）のアプリは、画面を開くたびに canonical・og:url を JS で書き換える際、
    # 配置場所（/fp2）を付けずに FP3級のトップ（https://fp-master.jp/）にしていた。
    # 検索エンジンは JS 実行後の canonical を読むため、FP2級トップが FP3級トップの重複扱いになる。
    # SNS 共有の URL も同じく FP3級のトップになっていた。
    sub = home.rstrip("/")
    if sub:
        text = text.replace(_CANON_BASE_JS, _CANON_BASE_JS[:-1] + f" + '{sub}';", 1)
        text = text.replace(_SHARE_URL_JS, f"const SHARE_URL = (SITE_CONFIG.siteOrigin || 'https://fp-master.jp') + '{sub}/';", 1)
    return text


_CANON_BASE_JS = "const base = String((window.SITE_CONFIG && SITE_CONFIG.siteOrigin) || 'https://fp-master.jp').replace(/\\/$/, '');"
_SHARE_URL_JS = "const SHARE_URL = (SITE_CONFIG.siteOrigin || 'https://fp-master.jp');"


def is_async_data_applied(text: str) -> bool:
    return (
        (LOADER_MARKER in text or APP_LOADER_MARKER in text)
        and (_BOOT_NEW in text or APP_LOADER_MARKER in text)
        and not re.search(r'<script src="exam-site-data-[a-z]+\.js"></script>', text)
    )


APP_LOADER_MARKER = "<!-- FP_ASYNC_APP_LOADER -->"
_DEFERRED_BLOCK_RE = re.compile(rf'<script type="{DEFERRED_TYPE}">(.*?)</script>\n?', re.S)
_OLD_LOADER_RE = re.compile(re.escape(LOADER_MARKER) + r"\n<script>.*?</script>\n", re.S)


def _app_loader_script(app_srcs: list[str]) -> str:
    srcs = ",".join(f"'{s}'" for s in [*DATA_SCRIPTS, *app_srcs])
    return f"""{APP_LOADER_MARKER}
<script>
/* 問題データとアプリ本体を、描画を止めずに並列でダウンロードし、書かれた順番どおりに実行する。
   （ページの HTML をすべて読み終えた位置に置くため、アプリ本体の実行時には画面の要素がそろっている） */
(function(){{
  window.__appScriptsPending=true;
  var srcs=[{srcs}], left=srcs.length;
  function done(){{
    if(--left>0) return;
    window.__appScriptsPending=false;
    document.dispatchEvent(new Event('app:scripts-ready'));
  }}
  srcs.forEach(function(src){{
    var s=document.createElement('script');
    s.src=src; s.async=false; s.onload=done; s.onerror=done;
    document.body.appendChild(s);
  }});
}})();
</script>
"""


def externalize_app_scripts(index_path: Path) -> bool:
    """公開用の index.html だけで、アプリ本体（遅延実行のスクリプト）を外部ファイル app-N.js に切り出す。

    HTML が約420KBあり、そのうち約250KBがアプリ本体の JS で、最初の表示に必要な HTML の
    ダウンロードを遅らせていた。外部ファイルにするとブラウザにキャッシュもされる。
    開発用の index.html（リポジトリ直下）は編集しやすいようにインラインのまま残す。
    """
    text = index_path.read_text(encoding="utf-8")
    if APP_LOADER_MARKER in text:
        return False
    blocks = _DEFERRED_BLOCK_RE.findall(text)
    if not blocks or not _OLD_LOADER_RE.search(text):
        raise SystemExit(f"fp_seo_enhance: {index_path} にアプリ本体の遅延実行スクリプトがありません")
    app_srcs: list[str] = []
    for i, body in enumerate(blocks, start=1):
        name = f"app-{i}.js"
        (index_path.parent / name).write_text(body.strip("\n") + "\n", encoding="utf-8")
        ver = hashlib.sha1(body.encode("utf-8")).hexdigest()[:10]
        app_srcs.append(f"{name}?v={ver}")
    text = _OLD_LOADER_RE.sub("", text, count=1)
    text = _DEFERRED_BLOCK_RE.sub("", text)
    ga = text.find("<script>window.__GA4_MEASUREMENT_ID__")
    if ga < 0:
        raise SystemExit("fp_seo_enhance: index.html の GA4 設定スクリプトが見つかりません")
    text = text[:ga] + _app_loader_script(app_srcs) + text[ga:]
    index_path.write_text(text, encoding="utf-8")
    return True


# ---------------------------------------------------------------------------
# 2. Google Fonts を描画を止めずに読み込む
# ---------------------------------------------------------------------------

_FONT_LINK_RE = re.compile(
    r'<link href="(https://fonts\.googleapis\.com/css2\?[^"]+)" rel="stylesheet">'
)
_PRECONNECT = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">\n'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
)


def apply_nonblocking_fonts(text: str) -> str:
    has_preconnect = 'rel="preconnect" href="https://fonts.gstatic.com"' in text

    def repl(m: re.Match[str]) -> str:
        nonlocal has_preconnect
        href = m.group(1)
        pre = "" if has_preconnect else _PRECONNECT
        has_preconnect = True
        return (
            pre
            + f'<link rel="stylesheet" href="{href}" media="print" onload="this.media=\'all\'">\n'
            + f'<noscript><link rel="stylesheet" href="{href}"></noscript>'
        )

    return _FONT_LINK_RE.sub(repl, text)


# ---------------------------------------------------------------------------
# 3. 内部リンクを正規 URL の形にそろえる
# ---------------------------------------------------------------------------

_CANON_RE = re.compile(r'<link rel="canonical" href="([^"]+)"')
_HREF_RE = re.compile(r'(<a\b[^>]*?\bhref=")([^"]*)(")')


def _site_origin() -> str:
    cfg = json.loads((ROOT / "site-config.json").read_text(encoding="utf-8"))
    return str(cfg.get("siteOrigin") or "").rstrip("/")


def iter_html(tree: Path):
    for name in HTML_TOP_FILES:
        p = tree / name
        if p.is_file():
            yield p
    for d in HTML_DIRS:
        base = tree / d
        if not base.is_dir():
            continue
        for p in base.rglob("*.html"):
            rel = p.relative_to(tree).parts
            if any(part in SKIP_PARTS for part in rel):
                continue
            yield p


def canonical_paths(tree: Path) -> dict[str, str]:
    """サイト内パス（例: articles/x/index.html）→ 正規 URL のパス（例: /articles/x/）。"""
    origin = _site_origin()
    out: dict[str, str] = {}
    for p in iter_html(tree):
        head = p.read_text(encoding="utf-8", errors="replace")[:8000]
        m = _CANON_RE.search(head)
        if not m or not m.group(1).startswith(origin + "/"):
            continue
        out[p.relative_to(tree).as_posix()] = m.group(1)[len(origin):]
    return out


def canonicalize_links(text: str, page_rel: str, canon: dict[str, str]) -> tuple[str, int]:
    """リンク先の正規 URL が「…/」（ディレクトリ形）なのに「…/index.html」へリンクしている箇所を直す。"""
    page_dir = posixpath.dirname(page_rel)
    changed = 0

    def repl(m: re.Match[str]) -> str:
        nonlocal changed
        href = m.group(2)
        if not href or href.startswith(("#", "mailto:", "tel:", "javascript:", "//")) or "://" in href:
            return m.group(0)
        parts = urlsplit(href)
        path = parts.path
        if not path.endswith("index.html"):
            return m.group(0)
        if path.startswith("/"):
            target = posixpath.normpath(path.lstrip("/"))
        else:
            target = posixpath.normpath(posixpath.join(page_dir, path))
        canon_path = canon.get(target)
        if not canon_path or not canon_path.endswith("/"):
            return m.group(0)
        new_path = path[: -len("index.html")] or "./"
        new_href = new_path + (f"?{parts.query}" if parts.query else "") + (f"#{parts.fragment}" if parts.fragment else "")
        changed += 1
        return m.group(1) + new_href + m.group(3)

    return _HREF_RE.sub(repl, text), changed


# ---------------------------------------------------------------------------
# 4. 404 ページ
# ---------------------------------------------------------------------------

PAGE_404 = """<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>ページが見つかりません｜FPマスター</title>
<meta name="robots" content="noindex, follow">
<link rel="icon" href="/favicon.ico" sizes="48x48">
<meta name="theme-color" content="#0d5c4a">
<style>
body{margin:0;font-family:"Hiragino Sans","Hiragino Kaku Gothic ProN","Noto Sans JP",Meiryo,sans-serif;background:#f0f0f1;color:#111;line-height:1.8}
header{background:#0d5c4a;color:#fff;padding:14px 20px;font-weight:700}
header a{color:#fff;text-decoration:none}
main{max-width:720px;margin:32px auto;background:#fff;border:1px solid rgba(0,0,0,.09);border-radius:10px;padding:28px 24px}
h1{font-size:22px;margin:0 0 12px}
h2{font-size:17px;margin:24px 0 8px}
ul{padding-left:1.2em;margin:0}
li{margin:6px 0}
a{color:#0d5c4a}
</style>
</head>
<body>
<header><a href="/">FPマスター</a></header>
<main>
<h1>お探しのページが見つかりません</h1>
<p>URL が変わったか、ページが削除された可能性があります。下のリンクから目的のページを探してください。</p>
<h2>FP3級</h2>
<ul>
<li><a href="/">FP3級マスター（トップ・アプリで演習）</a></li>
<li><a href="/q/index.html">FP3級 過去問一覧</a></li>
<li><a href="/q/practice/">FP3級 実践演習一覧</a></li>
<li><a href="/terms/index.html">FP3級 用語解説</a></li>
<li><a href="/articles/">FP3級 試験ガイド</a></li>
</ul>
<h2>FP2級</h2>
<ul>
<li><a href="/fp2/">FP2級マスター（トップ・アプリで演習）</a></li>
<li><a href="/fp2/q/index.html">FP2級 過去問一覧</a></li>
<li><a href="/fp2/terms/index.html">FP2級 用語解説</a></li>
<li><a href="/fp2/articles/">FP2級 試験ガイド</a></li>
</ul>
</main>
</body>
</html>
"""


def _link_targets_404() -> list[str]:
    return re.findall(r'href="(/[^"]*)"', PAGE_404)


# ---------------------------------------------------------------------------
# 5. サイトマップの lastmod
# ---------------------------------------------------------------------------

_MAIN_RE = re.compile(r"<main\b.*?</main>", re.S | re.I)
_TITLE_RE = re.compile(r"<title>(.*?)</title>", re.S)
_DESC_RE = re.compile(r'<meta name="description" content="([^"]*)"')
_LOC_BLOCK_RE = re.compile(r"(<url>\s*<loc>)([^<]+)(</loc>\s*<lastmod>)([^<]+)(</lastmod>)")
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def content_hash(html_text: str) -> str:
    """本文（<main> のテキスト）・title・description のハッシュ。ナビやフッターの変更では変わらない。"""
    m = _MAIN_RE.search(html_text)
    body = m.group(0) if m else html_text
    body = _WS_RE.sub(" ", _TAG_RE.sub(" ", re.sub(r"<script\b.*?</script>", " ", body, flags=re.S)))
    t = _TITLE_RE.search(html_text)
    d = _DESC_RE.search(html_text)
    blob = "\n".join([(t.group(1) if t else ""), (d.group(1) if d else ""), body.strip()])
    return hashlib.sha1(blob.encode("utf-8")).hexdigest()[:16]


def loc_to_file(loc: str, origin: str) -> Path | None:
    if not loc.startswith(origin + "/"):
        return None
    rel = loc[len(origin) + 1 :]
    if rel == "" or rel.endswith("/"):
        rel += "index.html"
    p = ROOT / rel
    return p if p.is_file() else None


def git_last_dates() -> dict[str, str]:
    """各ファイルの最終コミット日（YYYY-MM-DD）。lastmod 記録の初期値に使う。"""
    try:
        out = subprocess.run(
            ["git", "log", "--format=@%cs", "--name-only", "--", "q", "articles", "terms", "fp2", "*.html"],
            cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout
    except (subprocess.CalledProcessError, FileNotFoundError):
        return {}
    dates: dict[str, str] = {}
    cur = ""
    for line in out.splitlines():
        if line.startswith("@"):
            cur = line[1:]
        elif line and line not in dates:
            dates[line] = cur
    return dates


def update_sitemap_lastmod(today: str) -> tuple[int, int]:
    origin = _site_origin()
    store: dict[str, dict[str, str]] = {}
    if LASTMOD_JSON.is_file():
        store = json.loads(LASTMOD_JSON.read_text(encoding="utf-8"))
    seed = None if store else git_last_dates()
    changed_pages = 0
    total = 0
    for sm in (ROOT / "sitemap.xml", ROOT / "fp2" / "sitemap.xml"):
        if not sm.is_file():
            continue
        text = sm.read_text(encoding="utf-8")

        def repl(m: re.Match[str]) -> str:
            nonlocal changed_pages, total
            loc = m.group(2).strip()
            f = loc_to_file(loc, origin)
            if f is None:
                return m.group(0)
            total += 1
            h = content_hash(f.read_text(encoding="utf-8", errors="replace"))
            rec = store.get(loc)
            if rec and rec.get("hash") == h:
                date = rec["lastmod"]
            else:
                if rec is None and seed is not None:
                    date = seed.get(f.relative_to(ROOT).as_posix()) or m.group(4)
                else:
                    date = today
                    changed_pages += 1
                store[loc] = {"hash": h, "lastmod": date}
            return m.group(1) + m.group(2) + m.group(3) + date + m.group(5)

        new = _LOC_BLOCK_RE.sub(repl, text)
        if new != text:
            sm.write_text(new, encoding="utf-8")
    LASTMOD_JSON.write_text(
        json.dumps(dict(sorted(store.items())), ensure_ascii=False, indent=0) + "\n", encoding="utf-8"
    )
    return total, changed_pages


# ---------------------------------------------------------------------------
# 7. FP3級・FP2級の同じ用語のページを区別する
# ---------------------------------------------------------------------------
# 同じ用語のページが FP3級（/terms/）と FP2級（/fp2/terms/）に1つずつあり（約110組）、
# 本文の半分以上が共通、title は末尾のサイト名以外が同じだった。検索エンジンからは重複に見え、
# 互いに順位を奪い合う。title・H1 に級を入れて検索意図（「〇〇 FP2級」など）を分け、
# もう一方の級のページへの相互リンクを置いて関係を明示する。

_TERM_TITLE_RE = re.compile(r"<title>(.+?)とは？意味・根拠・試験ポイント｜(FP[23]級)マスター</title>")
GRADE_CROSS_MARK = 'class="related-box term-grade-cross"'


def _is_noindex(text: str) -> bool:
    return bool(re.search(r'<meta name="robots" content="[^"]*noindex', text[:6000]))


def differentiate_term_pages(tree: Path) -> int:
    changed = 0
    for site, other, other_prefix in (("terms", "fp2/terms", "/fp2/terms/"), ("fp2/terms", "terms", "/terms/")):
        d = tree / site
        if not d.is_dir():
            continue
        for p in sorted(d.glob("g-*.html")):
            text = p.read_text(encoding="utf-8")
            new = text
            m = _TERM_TITLE_RE.search(new)
            if m:
                term, grade = m.group(1), m.group(2)
                old_title = f"{term}とは？意味・根拠・試験ポイント｜{grade}マスター"
                new_title = f"{term}とは？{grade}の試験ポイントと意味・根拠｜{grade}マスター"
                new = new.replace(old_title, new_title)
                new = new.replace(
                    f"{term}とは？意味・根拠・試験ポイントを整理</h1>",
                    f"{term}とは？{grade}の試験ポイントと意味・根拠を整理</h1>",
                )
            mt = re.search(r"<title>(.+?)とは？(FP[23]級)の試験ポイント", new)
            q = tree / other / p.name
            if mt and GRADE_CROSS_MARK not in new and q.is_file() and not _is_noindex(new):
                qt = q.read_text(encoding="utf-8")
                if not _is_noindex(qt) and re.search(rf"<title>{re.escape(mt.group(1))}とは", qt):
                    other_grade = "FP2級" if mt.group(2) == "FP3級" else "FP3級"
                    box = (
                        f'<div {GRADE_CROSS_MARK} aria-labelledby="term-grade-cross-title">'
                        f'<div id="term-grade-cross-title" class="related-box-title">{other_grade}での解説</div>'
                        f'<p>{other_grade}の試験で問われる範囲・数値は、{other_grade}向けのページで整理しています。</p>'
                        f'<div class="related-links term-related-links"><a class="related-link" href="{other_prefix}{p.name}">'
                        f"{html_escape(mt.group(1))}（{other_grade}）</a></div></div>\n"
                    )
                    anchor_box = '<div class="related-box" aria-labelledby="term-related-title">'
                    if anchor_box in new:
                        new = new.replace(anchor_box, box + anchor_box, 1)
            if new != text:
                p.write_text(new, encoding="utf-8")
                changed += 1
    return changed


def html_escape(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


# ---------------------------------------------------------------------------
# 8. 問題ページ → 用語ページのリンクと、title への論点名
# ---------------------------------------------------------------------------
# 問題ページ（約1,600件）から個別の用語ページへのリンクがなく、title も分野名しか入っていなかった。
# 問題文・選択肢・解説を用語集（その級の用語ページ）と照合し、
#   - 「この問題に出てくる用語」として用語ページへリンクする
#   - 問題文の中心になっている用語を title・H1 に入れる（例: …第1問 可処分所得（ライフプランニングと資金計画）…）
# 論点名は誤りを避けるため保守的に選び、決めきれない問題では入れない。

# 分野名・制度名に近く、論点名として広すぎる語（リンクはするが title には入れない）
TOPIC_TOO_BROAD = {
    "所得税", "相続税", "贈与税", "住民税", "法人税", "消費税", "所得控除", "税額控除",
    "保険料", "保険金", "給付金", "被相続人", "相続人", "契約者", "受取人", "不動産",
    "金融商品", "投資信託", "生命保険", "損害保険", "社会保険", "公的年金",
    "被保険者", "保険契約者", "保険金受取人", "被保険者等", "保険会社", "相続税評価額", "固定資産税評価額",
}
# 括弧つきの用語（例: PER（株価収益率））の片方として照合に使わない語
_ALIAS_EXCLUDE = {"FP", "保険", "相続", "贈与", "年金", "介護", "民間", "任意", "元本", "利率", "仲値", "底地"}
_COMPOUND_CHAR = re.compile(r"[\u4e00-\u9fff\u30a0-\u30ffー々]")
_TERM_NAME_RE = re.compile(r"<title>(.+?)とは？")
Q_TERMS_MARK = 'class="q-block q-terms'
# 見た目は「関連ページ」と同じ（.q-related .related-box の指定を使う）
Q_TERMS_CLASS = 'class="q-block q-terms q-related"'


def load_term_surfaces(terms_dir: Path) -> tuple[dict[str, str], dict[str, str]]:
    """(用語名 → ファイル名, 照合する表記 → 用語名)。noindex の用語ページは除く。"""
    files: dict[str, str] = {}
    for f in sorted(terms_dir.glob("g-*.html")):
        head = f.read_text(encoding="utf-8")[:6000]
        if _is_noindex(head):
            continue
        m = _TERM_NAME_RE.search(head)
        if m:
            files[_html_unescape(m.group(1))] = f.name
    owners: dict[str, set[str]] = {}
    for t in files:
        owners.setdefault(t, set()).add(t)
        m = re.match(r"^(.+?)（(.+)）$", t)
        # 括弧が限定語（例: 介護保険（民間）・路線価方式（相続））なら、前半を別名にしない
        if m and m.group(2) not in _ALIAS_EXCLUDE:
            for a in (m.group(1), m.group(2)):
                if len(a) >= 2 and a not in _ALIAS_EXCLUDE:
                    owners.setdefault(a, set()).add(t)
    # 複数の用語に当たる表記（例: 基礎控除 → 贈与税／相続税）は、用語名そのもの以外は使わない
    surfaces = {a: (a if a in files else next(iter(ts))) for a, ts in owners.items() if a in files or len(ts) == 1}
    return files, surfaces


def _html_unescape(s: str) -> str:
    import html as _h
    return _h.unescape(s)


# 全角英数（ＰＥＲ・ＮＩＳＡ など）を半角にそろえる（1文字→1文字なので位置はずれない）
_FULLWIDTH = {c: c - 0xFEE0 for c in range(0xFF01, 0xFF5F)}


def _plain(fragment: str) -> str:
    return _html_unescape(re.sub(r"<[^>]+>", " ", fragment)).translate(_FULLWIDTH)


def _block_text(page: str, cls: str) -> str:
    m = re.search(rf'<(div|ol) class="{cls}">(.*?)</\1>\s*</section>', page, re.S)
    if not m:
        return ""
    return _plain(m.group(2))


def _question_sentence(page: str) -> str:
    """問題文のうち、最初の段落の「〈資料〉」より前（＝問いの文）。"""
    m = re.search(r'<div class="q-stem">\s*<p>(.*?)</p>', page, re.S)
    if not m:
        return ""
    return re.split(r"[〈＜<]資料|下記|下表|次の表", _plain(m.group(1)))[0]


_SUBJECT_END = re.compile(r"に関する|について|に係る|は、|は，|は（|は\(")


def subject_topic(sentence: str, surfaces: dict[str, str]) -> str | None:
    """問いの文の主語部分（「〜に関する」「〜は、」より前）で最初に出てくる用語の、title 用の表記。
    複合語の途中にある一致（例: 低解約返戻金型終身保険 の「解約返戻金」）と、広すぎる語は使わない。"""
    m = _SUBJECT_END.search(sentence)
    subject = sentence[: m.start()] if m else ""
    # 「〜である場合、Ａ社のＰＥＲは」の形は、条件の部分ではなく最後の節が問われている。
    # 最後の節に用語が無ければ論点名は付けない（条件の部分の語を付けると誤った論点名になりやすい）
    return _first_term(re.split(r"場合、|場合の|場合に、", subject)[-1], surfaces)


def _first_term(subject: str, surfaces: dict[str, str]) -> str | None:
    if not subject:
        return None
    used = [False] * len(subject)
    hits: list[tuple[int, int, str]] = []
    for a in sorted(surfaces, key=lambda x: (-len(x), x)):
        for mm in re.finditer(re.escape(a), subject):
            if any(used[mm.start() : mm.end()]):
                continue
            for i in range(mm.start(), mm.end()):
                used[i] = True
            before = (
                mm.start() > 0
                and (_COMPOUND_CHAR.match(subject[mm.start() - 1]) or subject[mm.start() - 1].isascii() and subject[mm.start() - 1].isalpha())
                and _COMPOUND_CHAR.match(a[0])
                and not subject[: mm.start()].endswith("公的")
            )
            after = mm.end() < len(subject) and _COMPOUND_CHAR.match(subject[mm.end()]) and _COMPOUND_CHAR.match(a[-1])
            if not before and not after:
                hits.append((mm.start(), -len(a), a))
    for _, _, a in sorted(hits):
        t = surfaces[a]
        if t not in TOPIC_TOO_BROAD and a not in TOPIC_TOO_BROAD and len(t) >= 3:
            # title には問題文と同じ表記を使う（例: 地震保険料控除・消費者物価指数）。正式名＋略称の形なら短いほう
            return a if a != t else topic_label(t)
    return None


def match_terms(text: str, surfaces: dict[str, str]) -> dict[str, float]:
    """長い表記から順に照合（短い語が長い語の一部として数えられないように）。
    直前が漢字・カタカナの一致（複合語の途中。例: 介護医療保険の「医療保険」）は 0.3 として数える。"""
    used = [False] * len(text)
    found: dict[str, float] = {}
    for a in sorted(surfaces, key=lambda x: (-len(x), x)):
        for m in re.finditer(re.escape(a), text):
            if any(used[m.start() : m.end()]):
                continue
            for i in range(m.start(), m.end()):
                used[i] = True
            inner = m.start() > 0 and _COMPOUND_CHAR.match(text[m.start() - 1]) and _COMPOUND_CHAR.match(a[0])
            t = surfaces[a]
            found[t] = found.get(t, 0.0) + (0.3 if inner else 1.0)
    return found


def question_terms(page: str, surfaces: dict[str, str]) -> tuple[str | None, list[str]]:
    """(title に入れる論点名, リンクする用語の並び)。
    論点名は問いの文の主語部分からだけ選ぶ（〈資料〉の項目名や選択肢の語は論点とは限らず、
    誤った論点名を title に入れるより入れないほうがよいため）。"""
    stem = match_terms(_block_text(page, "q-stem"), surfaces)
    opts = match_terms(_block_text(page, "q-opts"), surfaces)
    expl = match_terms(_block_text(page, "q-exp"), surfaces)
    score: dict[str, float] = {}
    for d, w in ((stem, 3), (opts, 2), (expl, 1)):
        for t, c in d.items():
            score[t] = score.get(t, 0.0) + w * c
    ranked = sorted(score, key=lambda t: (-score[t], -len(t), t))
    links = [t for t in ranked if score[t] >= 1][:8]

    topic = subject_topic(_question_sentence(page), surfaces)
    return topic, links


def topic_label(term: str) -> str:
    """title 用の短い表記（例: 労働者災害補償保険（労災保険）→ 労災保険、NISA（少額投資非課税制度）→ NISA）。"""
    m = re.match(r"^(.+?)（(.+)）$", term)
    if not m:
        return term
    a, b = m.group(1), m.group(2)
    return min((x for x in (a, b) if x not in _ALIAS_EXCLUDE and len(x) >= 2), key=len, default=term)


# 問題番号は「第1問」（実践演習など）と公式番号の「問31」（過去問）の両方がある
_Q_TITLE_RE = re.compile(r"(<title>[^<]*? (?:第\d+問|問\d+))（")
_Q_H1_RE = re.compile(r'(<h1 class="q-h1">[^<]*? (?:第\d+問|問\d+))（')


def enhance_question_pages(tree: Path) -> tuple[int, int]:
    """問題ページに用語リンクと論点名を入れる。戻り値: (用語リンクを入れたページ数, 論点名を入れたページ数)"""
    n_links = n_topic = 0
    for site in ("", "fp2"):
        sdir = tree / site if site else tree
        terms_dir, qdir = sdir / "terms", sdir / "q"
        if not terms_dir.is_dir() or not qdir.is_dir():
            continue
        files, surfaces = load_term_surfaces(terms_dir)
        prefix = f"/{site}/terms/" if site else "/terms/"
        for p in sorted(qdir.glob("*/*/index.html")) + sorted(qdir.glob("*/*/*/index.html")):
            page = p.read_text(encoding="utf-8")
            if '<div class="q-stem">' not in page or Q_TERMS_MARK in page:
                continue
            topic, links = question_terms(page, surfaces)
            new = page
            if links:
                items = "".join(
                    f'<a class="related-link" href="{prefix}{files[t]}">{html_escape(t)}</a>' for t in links
                )
                box = (
                    f'<section {Q_TERMS_CLASS} aria-labelledby="q-terms-h"><h2 id="q-terms-h" class="q-h2">'
                    f"この問題に出てくる用語</h2>"
                    f'<p class="q-similar-lead">用語の意味・数値・よくある誤りは、用語解説で確認できます。</p>'
                    f'<div class="related-box"><div class="related-links">{items}</div></div></section>\n  '
                )
                for anchor in ('<section class="q-block q-similar"', '<section class="q-block q-related"'):
                    if anchor in new:
                        new = new.replace(anchor, box + anchor, 1)
                        n_links += 1
                        break
            if topic and not _is_noindex(page):
                label = html_escape(topic)
                m = _Q_TITLE_RE.search(new)
                if m:
                    old_title = re.search(r"<title>([^<]*)</title>", new).group(1)
                    new_title = old_title.replace(m.group(1)[len("<title>"):] + "（", m.group(1)[len("<title>"):] + f" {label}（", 1)
                    new = new.replace(old_title, new_title)
                    new = _Q_H1_RE.sub(lambda mm: f"{mm.group(1)} {label}（", new, count=1)
                    n_topic += 1
            if new != page:
                p.write_text(new, encoding="utf-8")
    return n_links, n_topic


# ---------------------------------------------------------------------------
# 5b. 2027年6月以降の試験で数値が変わる論点の問題ページに注記を入れる
# ---------------------------------------------------------------------------
# 令和8年度税制改正（2026年12月1日施行）の基礎控除・給与所得控除・扶養などの所得要件は、
# 法令基準日2027年4月1日の試験（2027年6月以降）から出題に反映される。
# 解説の正本（data/fp3_past_explanations/ など）はビルドで CSV に書き戻されるため、ここで差し込む。
# 判定: タックスプランニングの問題で、同じ文に論点の語と「改正で変わる金額」がある（贈与・相続・住民税の文は除く）。
# 2027年4月の切り替え（docs/law-update-procedure.md）のときに、文言と対象を見直すこと。

Q_LAW_MARK = 'class="q-block q-law-note"'
_AMT = r"(?<![\d,.])"
LAW_NOTE_TOPICS: list[tuple[str, re.Pattern[str], re.Pattern[str]]] = [
    ("基礎控除の額", re.compile(r"基礎控除"), re.compile(_AMT + r"(48|58|62|63|67|68|88|95|104)万円")),
    ("給与所得控除の最低額", re.compile(r"給与所得控除"), re.compile(_AMT + r"(55|65|69|74)万円")),
    (
        "配偶者・扶養親族などの所得要件",
        re.compile(
            r"(扶養|配偶者|勤労学生|特定親族).*(合計所得|所得金額|所得要件|給与収入|年収)"
            r"|(合計所得|所得金額|所得要件|給与収入|年収).*(扶養|配偶者|勤労学生|特定親族)"
        ),
        re.compile(_AMT + r"(48|58|62|85|89|95|103|123|133|136|150|160)万円"),
    ),
]
_LAW_NOTE_EXCL = re.compile(r"贈与|相続|住民税")
LAW_NOTE_ARTICLE = {
    "": ("/articles/reform-fp3-2027-changes/", "2027年6月以降のFP3級で変わる数値"),
    "fp2": ("/fp2/articles/reform-fp2-2027-changes/", "2027年6月以降のFP2級で変わる数値"),
}


def _q_body_text(page: str) -> str:
    """問題・選択肢・正答・解説の本文（用語・類似問題・関連ページの欄は除く）。"""
    body = page.split("<main", 1)[-1]
    for a in ('<section class="q-block q-terms', '<section class="q-block q-similar', '<section class="q-block q-related'):
        body = body.split(a, 1)[0]
    return re.sub(r"\s+", " ", _plain(body))


def law_note_topics(page: str) -> list[str]:
    m = re.search(r"<title>([^<]*)</title>", page)
    if not m or "タックスプランニング" not in m.group(1):
        return []
    sentences = _q_body_text(page).split("。")
    out = []
    for name, word, amount in LAW_NOTE_TOPICS:
        if any(word.search(x) and amount.search(x) and not _LAW_NOTE_EXCL.search(x) for x in sentences):
            out.append(name)
    return out


def add_law_change_notes(tree: Path) -> int:
    n = 0
    for site in ("", "fp2"):
        qdir = (tree / site if site else tree) / "q"
        if not qdir.is_dir():
            continue
        href, label = LAW_NOTE_ARTICLE[site]
        for p in sorted(qdir.glob("*/*/index.html")) + sorted(qdir.glob("*/*/*/index.html")):
            page = p.read_text(encoding="utf-8")
            if '<div class="q-exp">' not in page or Q_LAW_MARK in page:
                continue
            topics = law_note_topics(page)
            if not topics:
                continue
            box = (
                f'<section {Q_LAW_MARK} aria-labelledby="q-law-h"><h2 id="q-law-h" class="q-h2">'
                f"2027年6月以降に受検する方へ</h2>"
                f'<p class="q-similar-lead">この問題で扱う{"・".join(topics)}は、令和8年度税制改正により、'
                f"2027年6月以降の試験（法令基準日2027年4月1日）で数値が変わります。"
                f"2027年5月までの試験（法令基準日2026年4月1日）とは控除額などの数値が異なるため、変わる数値の一覧を確認してください。</p>"
                f'<div class="related-box"><div class="related-links"><a class="related-link" href="{href}">{label}</a></div></div></section>\n  '
            )
            for a in ('<section class="q-block q-terms', '<section class="q-block q-similar', '<section class="q-block q-related'):
                if a in page:
                    p.write_text(page.replace(a, box + a, 1), encoding="utf-8")
                    n += 1
                    break
    return n


# ---------------------------------------------------------------------------
# 5c. 過去問の出典表記（日本FP協会の公表問題）
# ---------------------------------------------------------------------------
# 日本FP協会「FP技能検定の試験問題の利用について」では、試験問題の利用に申請は不要だが、
# 出典を明記し、加工した場合はその旨を明記することとされている。
# 過去問・一問一答（正誤式の公表問題）の各ページと過去問一覧に、出典と加工の旨を入れる。
# 文言を変えるときは利用ルールの原文（https://www.jafp.or.jp/exam/mohan/）を確認すること。

Q_SOURCE_MARK = 'class="q-source-note"'
_SOURCE_STYLE = 'style="font-size:.82rem;line-height:1.6;color:#5b6470;margin:.35rem 0 1rem"'
SITE_GRADE = {"": "3級", "fp2": "2級"}
_META_WAREKI_RE = re.compile(r'<p class="q-meta-line">(\d{4}年\d{1,2}月公表)（([^）]+)）[^<]*</p>')
_META_ICHIMON_RE = re.compile(r'<p class="q-meta-line">(\d{4}年\d{1,2}月公表)分</p>')


def exam_source_title(grade: str, kind: str) -> str:
    if kind.startswith("学科"):
        return f"{grade}ファイナンシャル・プランニング技能検定 学科試験"
    return f"{grade}ファイナンシャル・プランニング技能検定 実技試験（資産設計提案業務）"


def source_note_html(grade: str, published: str, kind: str) -> str:
    extra = ""
    if "正誤式" in kind:
        extra = "選択肢の（1）○・（2）×は、本番の「正しいもの・適切なものは①、誤っているもの・不適切なものは②」に当たります。"
    text = (
        f"出典：日本FP協会「{exam_source_title(grade, kind)}」{published}問題。"
        "Webで読みやすいよう、改行・記号・資料（表・図）の体裁を一部変更しています。"
        f"{extra}解説は当サイトが作成したものです。"
    )
    return f'<p {Q_SOURCE_MARK} {_SOURCE_STYLE}>{html_escape(text)}</p>'


_TF_WRONG_RE = re.compile(
    r'<section class="q-exp-section" aria-labelledby="q-exp-wrong-h">.*?'
    r'<p class="q-exp-choice-note">(.*?)</p></li></ul></section>',
    re.S,
)


def add_source_notes(tree: Path) -> int:
    """過去問・一問一答（公表問題）の各ページと過去問一覧に出典を入れる。戻り値: 入れたページ数。"""
    n = 0
    for site in ("", "fp2"):
        qdir = (tree / site if site else tree) / "q"
        if not qdir.is_dir():
            continue
        grade = SITE_GRADE[site]
        for p in sorted(qdir.glob("past/y*/q*/index.html")) + sorted(qdir.glob("ichimon/y*/*/index.html")):
            page = p.read_text(encoding="utf-8")
            if Q_SOURCE_MARK in page:
                continue
            m = _META_WAREKI_RE.search(page)
            if m:
                published, kind = m.group(1), m.group(2)
            else:
                m = _META_ICHIMON_RE.search(page)
                if not m:
                    continue
                published, kind = m.group(1), "学科・正誤式"
            new = page[: m.end()] + "\n  " + source_note_html(grade, published, kind) + page[m.end() :]
            if "正誤式" in kind and "/past/" in p.as_posix():
                # 正答の番号に ○・× を添える（例: （2）×（誤り・不適切））
                new = re.sub(
                    r"(<p>正答は <strong>)（([12])）(</strong>)",
                    lambda mm: f"{mm.group(1)}（{mm.group(2)}）{'○（正しい・適切）' if mm.group(2) == '1' else '×（誤り・不適切）'}{mm.group(3)}",
                    new,
                    count=1,
                )
                # 正誤式は選択肢が○×の2つだけなので、「ほかの選択肢」欄を「間違えやすいポイント」として見せる
                new = _TF_WRONG_RE.sub(
                    lambda mm: (
                        '<section class="q-exp-section" aria-labelledby="q-exp-wrong-h">'
                        '<h3 id="q-exp-wrong-h" class="q-exp-h3">間違えやすいポイント</h3>'
                        f"<p>{mm.group(1)}</p></section>"
                    ),
                    new,
                    count=1,
                )
            p.write_text(new, encoding="utf-8")
            n += 1
        # 過去問一覧と入口ページ（年度別・学科／実技別・分野別：tools/past_question_seo.py）
        for hub in [qdir / "index.html", *sorted(qdir.glob("past/*/index.html")), *sorted(qdir.glob("past/field/*/index.html"))]:
            if not hub.is_file():
                continue
            page = hub.read_text(encoding="utf-8")
            if "noindex" in page[:3000]:
                continue
            # 「年度・区分・分野から選ぶ」と「関連ページ」にはほかの年度も出るので、それより前の本文で判定する
            own = page.split('<section class="q-block q-related', 1)[0]
            years = sorted(set(re.findall(r"(\d{4}年\d{1,2}月)公表", own)))
            lead_end = page.find("</p>", page.find('<p class="site-page-lead">'))
            exams = {"gakka": "学科試験", "jitsugi": "実技試験（資産設計提案業務）"}.get(
                hub.parent.name, "学科試験・実技試験（資産設計提案業務）"
            )
            if Q_SOURCE_MARK not in page and years and lead_end > 0:
                text = (
                    f"掲載している過去問の出典：日本FP協会「{grade}ファイナンシャル・プランニング技能検定」"
                    f"{exams}の公表問題（{'・'.join(years)}公表）。"
                    "Webで読みやすいよう、改行・記号・資料（表・図）の体裁を一部変更しています。解説は当サイトが作成したものです。"
                )
                note = f'\n  <p {Q_SOURCE_MARK} {_SOURCE_STYLE}>{html_escape(text)}</p>'
                hub.write_text(page[: lead_end + 4] + note + page[lead_end + 4 :], encoding="utf-8")
                n += 1
    return n


# ---------------------------------------------------------------------------
# 5d. 有料模試（note）への案内を過去問ページに入れる
# ---------------------------------------------------------------------------
# アプリ（index.html）の 05番・結果画面と同じく、site-config.json の paidMockExam を正本にする
# （docs/paid-mock-exam.md）。url が空なら入れない。
# 検索から来る人は過去問の個別ページ・入口ページに着地するため、アプリだけでは案内が届かない。
#   個別ページ：解説の直後（用語・類似の問題より前）
#   年度別ページ：「この回を通しで解く」の直後
#   過去問一覧・学科／実技別・分野別：「年度・区分・分野から選ぶ」の直前
# 文字の色は有料模試の共通色（--paid-mock-accent: #c0392b）。サイトの theme.accent は使わない。
# 埋もれないよう、枠の左端に赤い帯、「詳細 ↗」は赤地に白文字のボタンにする（2026-12）。
# ページ種類別 CSS の未使用ルール削除の影響を受けないよう、見た目は style 属性で持たせる。

Q_PAID_MARK = 'class="q-paid-mock"'
_PAID_BLOCK_RE = re.compile(r'<aside class="q-paid-mock".*?</aside>\n  ', re.S)
PAID_ACCENT = "#c0392b"


def paid_mock_config(site: str) -> dict[str, str] | None:
    path = ROOT / site / "site-config.json" if site else ROOT / "site-config.json"
    try:
        raw = json.loads(path.read_text(encoding="utf-8")).get("paidMockExam")
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict) or not str(raw.get("url") or "").strip():
        return None
    cfg = {k: str(v).strip() for k, v in raw.items() if isinstance(v, str) and not k.startswith("_")}
    cfg.setdefault("modeTitle", "予想模試")
    cfg.setdefault("scoreLead", "本番形式の予想模試")
    return cfg


def paid_mock_html(cfg: dict[str, str], lead: str) -> str:
    # 記事の本文 CSS（seo-editorial）は strong を青くするため、リンクと誤認されないよう色を固定する
    lead = lead.replace("<strong>", '<strong style="color:#1f2328;font-weight:700">')
    meta = " · ".join(html_escape(x) for x in (cfg.get("scoreMeta"), cfg.get("priceLabel"), "note") if x)
    label = f"{cfg['modeTitle']}（有料・note{'・' + cfg['priceLabel'] if cfg.get('priceLabel') else ''}）"
    return (
        f'<aside {Q_PAID_MARK} aria-label="有料の予想模試のご案内" '
        'style="margin:1.75rem 0;padding:1rem 1.1rem 1rem 1.25rem;border:1px solid #e0a39c;border-left:4px solid #c0392b;'
        'border-radius:10px;background:#fcf1f0">'
        f'<p style="margin:0 0 .6rem;font-size:.92rem;line-height:1.7;color:#1f2328">{lead}</p>'
        f'<a href="{html_escape(cfg["url"])}" target="_blank" rel="noopener noreferrer" aria-label="{html_escape(label)}" '
        'style="display:flex;align-items:center;gap:.7rem;flex-wrap:wrap;padding:.75rem .9rem;border:1px solid #e0a39c;'
        'border-radius:8px;background:#fff;text-decoration:none;color:inherit">'
        f'<span style="font-size:.72rem;font-weight:700;background:{PAID_ACCENT};color:#fff;padding:.15rem .5rem;'
        f'border-radius:4px;letter-spacing:.04em">有料</span>'
        '<span style="flex:1;min-width:10rem">'
        f'<span style="display:block;font-weight:700;color:#1f2328;line-height:1.4">{html_escape(cfg["modeTitle"])}</span>'
        f'<span style="display:block;font-size:.8rem;color:#5b6470">{meta}</span></span>'
        f'<span style="font-size:.88rem;font-weight:700;color:#fff;background:{PAID_ACCENT};padding:.4rem .9rem;'
        'border-radius:999px;white-space:nowrap">詳細 ↗</span></a>'
        + (
            f'<p style="margin:.55rem 0 0;font-size:.78rem;line-height:1.6;color:#5b6470">{html_escape(cfg["footnote"])}</p>'
            if cfg.get("footnote")
            else ""
        )
        + "</aside>\n  "
    )


def add_paid_mock_promos(tree: Path) -> int:
    """過去問の個別ページと入口ページに有料模試の案内を入れる。戻り値: 入れたページ数。"""
    n = 0
    for site in ("", "fp2"):
        qdir = (tree / site if site else tree) / "q"
        cfg = paid_mock_config(site)
        if not qdir.is_dir():
            continue
        lead_q = lead_hub = ""
        if cfg:
            sl = html_escape(cfg["scoreLead"])
            lead_q = f"この問題の解き方を確認したら、<strong>{sl}</strong>で本番前の仕上がりを確かめませんか？"
            lead_hub = f"公表された過去問を解き終えたら、<strong>{sl}</strong>で本番前の仕上がりを確かめませんか？"
        pages = sorted(qdir.glob("past/y*/q*/index.html"))
        hubs = [qdir / "index.html", *sorted(qdir.glob("past/*/index.html")), *sorted(qdir.glob("past/field/*/index.html"))]
        for p in pages + hubs:
            if not p.is_file():
                continue
            page = p.read_text(encoding="utf-8")
            base = _PAID_BLOCK_RE.sub("", page) if Q_PAID_MARK in page else page
            new = base
            if cfg and "noindex" not in base[:3000]:
                if p in pages:
                    anchors = (f"<section {Q_TERMS_CLASS}", '<section class="q-block q-similar"', '<section class="q-block q-related"')
                    pos = min((i for i in (base.find(a) for a in anchors) if i >= 0), default=-1)
                    lead = lead_q
                else:
                    play = base.find('<section class="q-block q-related q-past-play"')
                    if play >= 0:
                        end = base.find("</section>", play)
                        pos = end + len("</section>") if end >= 0 else -1
                    else:
                        pos = base.find('<section class="q-block q-related q-past-nav"')
                        if pos < 0:
                            pos = base.find('<section class="q-block q-related"')
                    lead = lead_hub
                if pos >= 0:
                    new = base[:pos] + paid_mock_html(cfg, lead) + base[pos:]
            if new != page:
                p.write_text(new, encoding="utf-8")
            if Q_PAID_MARK in new:
                n += 1
    return n


# ---------------------------------------------------------------------------
# 5e. 問題ページの解説を「一文の説明＋詳しい解説（折りたたみ）」にする
# ---------------------------------------------------------------------------
# 正答の下の解説は、まず「正解の理由」の最初の一文だけを見せ、残り（正解の理由の続き・ほかの選択肢・
# 覚え方など）は <details> に折りたたむ。アプリの解答後の表示（index.html の buildPlainExp）と同じ考え方。
# 本文は HTML に残るので検索エンジンには従来どおり読まれる。

Q_EXP_SUMMARY_MARK = 'class="q-exp-summary"'
_EXP_BLOCK_RE = re.compile(
    r'(<div class="q-exp">\n    )'
    r'<section class="q-exp-section" aria-labelledby="q-exp-correct-h">'
    r'(<h3 id="q-exp-correct-h" class="q-exp-h3">[^<]*</h3>)'
    r'((?:<p class="q-exp-correct-opt">(?:(?!</p>).)*</p>)?)'
    r'<p>((?:(?!</?p>).)*)</p></section>'
    r'(.*?)(\n    </div>\n  </section>)',
    re.S,
)
# 「本問は『不適切なもの』を選びます。」のような前置きは、答えたあとの一文としては意味がないので次の文を一文にする
_EXP_INTRO_RE = re.compile(r"^本問は「[^」]*」を選びます。$")
_EXP_LINE_LABEL_RE = re.compile(r"^（[ア-オ]）")
_EXP_SUMMARY_STYLE = 'style="font-size:1.05rem;font-weight:700;line-height:1.8;margin:0 0 .6rem"'
_EXP_MORE_STYLE = 'style="margin:.25rem 0 0"'
_EXP_MORE_SUMMARY_STYLE = 'style="cursor:pointer;color:#5b6470;font-size:.92rem;font-weight:600;padding:.35rem 0"'


def _exp_text(fragment: str) -> str:
    return _html_unescape(re.sub(r"<[^>]+>", "", fragment)).strip()


def split_first_sentence_html(s: str) -> tuple[str, str]:
    """HTML 断片を最初の「。」（かっこの中は除く）で二つに分ける。タグの中は数えない。"""
    s = s.strip()
    depth = 0
    i = 0
    while i < len(s):
        ch = s[i]
        if ch == "<":
            j = s.find(">", i)
            i = len(s) if j < 0 else j + 1
            continue
        if ch in "（(「『":
            depth += 1
        elif ch in "）)」』":
            depth = max(0, depth - 1)
        elif ch == "。" and depth == 0:
            head, tail = s[: i + 1].strip(), s[i + 1 :].strip()
            if head.count("<a ") != head.count("</a>") or head.count("<strong") != head.count("</strong>"):
                break  # リンクなどの途中で切れる場合は分けない
            tail = re.sub(r"^(?:<br>\s*)+", "", tail)
            return head, tail
        i += 1
    return s, ""


def explanation_summary(body: str) -> tuple[str, str]:
    """「正解の理由」の本文から（一文の説明, 残り）を返す。"""
    lines = [ln.strip() for ln in re.split(r"<br>\s*", body) if ln.strip()]
    if len(lines) >= 2 and all(_EXP_LINE_LABEL_RE.match(_exp_text(ln)) for ln in lines):
        # （ア）（イ）…ごとに正誤を説明している問題は、各行の最初の一文
        heads, rests = [], []
        for ln in lines:
            h, r = split_first_sentence_html(ln)
            heads.append(h)
            if r:
                rests.append(_EXP_LINE_LABEL_RE.match(_exp_text(ln)).group(0) + r)
        return "<br>\n".join(heads), "<br>\n".join(rests)
    head, rest = split_first_sentence_html(body)
    if _EXP_INTRO_RE.match(_exp_text(head)) and rest:
        intro = head
        head, rest = split_first_sentence_html(rest)
        rest = f"{intro}{rest}"  # 前置きは詳しい解説の先頭に残す
    return head, rest


def fold_question_explanations(tree: Path) -> int:
    """問題ページ（過去問・実践演習・一問一答）の解説を一文＋折りたたみにする。戻り値: 処理済みのページ数。"""
    n = 0
    for site in ("", "fp2"):
        qdir = (tree / site if site else tree) / "q"
        if not qdir.is_dir():
            continue
        for p in sorted(qdir.glob("*/*/*/index.html")) + sorted(qdir.glob("*/*/index.html")):
            page = p.read_text(encoding="utf-8")
            if Q_EXP_SUMMARY_MARK in page:
                n += 1
                continue
            m = _EXP_BLOCK_RE.search(page)
            if not m:
                continue
            open_div, h3, correct_opt, body, others, close = m.groups()
            head, rest = explanation_summary(body)
            if not _exp_text(head).strip():
                continue
            reason = (
                f'<section class="q-exp-section" aria-labelledby="q-exp-correct-h">{h3}<p>{rest}</p></section>'
                if rest
                else ""
            )
            new = (
                f"{open_div}{correct_opt}<p {Q_EXP_SUMMARY_MARK} {_EXP_SUMMARY_STYLE}>{head}</p>\n    "
                f'<details class="q-exp-more" {_EXP_MORE_STYLE}><summary {_EXP_MORE_SUMMARY_STYLE}>詳しい解説を見る</summary>'
                f"{reason}{others}\n    </details>{close}"
            )
            p.write_text(page[: m.start()] + new + page[m.end() :], encoding="utf-8")
            n += 1
    return n


# 試験ガイドの記事にも同じ案内を入れる（FAQ の直前＝本文を読み終えた位置）。
# 合格後の進路を扱う記事（after-pass-*）は読者が受検前ではないため入れない。
ARTICLE_PAID_EXCLUDE_PREFIX = ("after-pass-",)
_ARTICLE_INFO_ANCHOR = '<section class="seo-article-section" aria-labelledby="article-info-title">'
# 試験ガイドの記事と用語ページ：（種類, フォルダ, ファイル, 「よくある質問」の見出し id, リード文の書き出し）
PAID_EDITORIAL_KINDS = (
    ("articles", "articles", "*/index.html", "article-sec-faq", "記事で要点を押さえたら、"),
    ("terms", "terms", "g-*.html", "term-sec-faq", "用語を確認したら、"),
)


def _paid_excluded(kind: str, p: Path) -> bool:
    return kind == "articles" and p.parent.name.startswith(ARTICLE_PAID_EXCLUDE_PREFIX)


def add_paid_mock_article_promos(tree: Path) -> dict[str, int]:
    """試験ガイドの個別記事・用語ページに有料模試の案内を入れる。戻り値: 種類ごとの入れたページ数。

    位置は「よくある質問」の直前（本文を読み終えた位置）。noindex のページには入れない。
    """
    counts = {kind: 0 for kind, *_ in PAID_EDITORIAL_KINDS}
    for site in ("", "fp2"):
        sdir = tree / site if site else tree
        cfg = paid_mock_config(site)
        for kind, folder, pattern, faq_id, opener in PAID_EDITORIAL_KINDS:
            d = sdir / folder
            if not d.is_dir():
                continue
            lead = ""
            if cfg:
                lead = f"{opener}<strong>{html_escape(cfg['scoreLead'])}</strong>で本番前の仕上がりを確かめませんか？"
            anchors = (f'<section class="seo-article-section" aria-labelledby="{faq_id}">', _ARTICLE_INFO_ANCHOR, "</article>")
            for p in sorted(d.glob(pattern)):
                page = p.read_text(encoding="utf-8")
                base = _PAID_BLOCK_RE.sub("", page) if Q_PAID_MARK in page else page
                new = base
                if cfg and not _paid_excluded(kind, p) and not _is_noindex(base):
                    pos = next((i for i in (base.find(a) for a in anchors) if i >= 0), -1)
                    if pos >= 0:
                        new = base[:pos] + paid_mock_html(cfg, lead) + base[pos:]
                if new != page:
                    p.write_text(new, encoding="utf-8")
                if Q_PAID_MARK in new:
                    counts[kind] += 1
    return counts


# ---------------------------------------------------------------------------
# 6. 共通 CSS をページの種類ごとに軽くする（公開用だけ）
# ---------------------------------------------------------------------------
# site-pages.css（約150KB）・seo-editorial.css は全ページ共通で、描画前に全部読み込む必要がある。
# ページの種類（問題・用語・記事・その他）ごとに、その種類のページと JS のどこにも出てこない
# クラス名・ID を使うルールだけを除いた版を作る。判定は保守的（どこかに文字列があれば残す）。

PURGE_CSS = ("site-pages.css", "seo-editorial.css")
_CSS_COMMENT_RE = re.compile(r"/\*.*?\*/", re.S)
_WORD_RE = re.compile(r"[A-Za-z0-9_-]+")
_SEL_TOKEN_RE = re.compile(r"[.#]([A-Za-z_][A-Za-z0-9_-]*)")
_PSEUDO_FN_RE = re.compile(r":(?:not|is|where)\((?:[^()]|\([^()]*\))*\)")


def _page_group(rel: str) -> str | None:
    parts = rel.split("/")
    if parts[0] == "fp2":
        parts = parts[1:]
    if len(parts) == 1:
        return "static"
    return parts[0] if parts[0] in ("q", "terms", "articles") else None


def _split_css(css: str) -> list[tuple[str, str]]:
    """トップレベルの（前置き, 中身）の並び。@media は中身をそのまま返す。"""
    out: list[tuple[str, str]] = []
    i, n = 0, len(css)
    while i < n:
        j = css.find("{", i)
        if j < 0:
            break
        prelude = css[i:j].strip()
        depth, k, quote = 1, j + 1, ""
        while k < n and depth:
            c = css[k]
            if quote:
                if c == quote and css[k - 1] != "\\":
                    quote = ""
            elif c in "\"'":
                quote = c
            elif c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
            k += 1
        out.append((prelude, css[j + 1 : k - 1]))
        i = k
    return out


def _selector_used(sel: str, words: set[str]) -> bool:
    core = _PSEUDO_FN_RE.sub("", sel)
    return all(tok in words for tok in _SEL_TOKEN_RE.findall(core))


def purge_css(css: str, words: set[str]) -> str:
    css = _CSS_COMMENT_RE.sub("", css)
    parts: list[str] = []
    for prelude, body in _split_css(css):
        if prelude.startswith("@media") or prelude.startswith("@supports"):
            inner = purge_css(body, words)
            if inner.strip():
                parts.append(f"{prelude}{{{inner}}}")
        elif prelude.startswith("@"):
            parts.append(f"{prelude}{{{body}}}")
        else:
            sels = [x.strip() for x in prelude.split(",")]
            kept = [x for x in sels if _selector_used(x, words)]
            if kept:
                parts.append(f"{','.join(kept)}{{{body.strip()}}}")
    return "\n".join(parts)


_CSS_HREF_RE = re.compile(r'href="([^"]*?)(site-pages|seo-editorial)\.css(?:\?[^"]*)?"')


def split_css_by_group(tree: Path) -> dict[str, int]:
    """公開用フォルダで、ページの種類ごとに軽くした CSS を作り、各ページの読み込みを差し替える。"""
    stats: dict[str, int] = {}
    js_words: dict[str, set[str]] = {}
    for site in ("", "fp2"):
        sdir = tree / site if site else tree
        words: set[str] = set()
        for js in sdir.glob("*.js"):
            if js.name.startswith("exam-site-data-"):
                continue
            words |= set(_WORD_RE.findall(js.read_text(encoding="utf-8", errors="replace")))
        js_words[site] = words
    pages: dict[tuple[str, str], list[Path]] = {}
    for p in iter_html(tree):
        rel = p.relative_to(tree).as_posix()
        g = _page_group(rel)
        if g is None:
            continue
        site = "fp2" if rel.startswith("fp2/") else ""
        pages.setdefault((site, g), []).append(p)
    for (site, g), plist in sorted(pages.items()):
        sdir = tree / site if site else tree
        words = set(js_words[site])
        texts = {p: p.read_text(encoding="utf-8") for p in plist}
        for t in texts.values():
            words |= set(_WORD_RE.findall(t))
        for name in PURGE_CSS:
            src = sdir / name
            if not src.is_file():
                continue
            out = purge_css(src.read_text(encoding="utf-8"), words) + "\n"
            ver = hashlib.sha1(out.encode("utf-8")).hexdigest()[:10]
            out_name = name.replace(".css", f"-{g}.css")
            (sdir / out_name).write_text(out, encoding="utf-8")
            stats[f"{site or 'fp3'}/{out_name}"] = len(out.encode("utf-8"))
            base = name[: -len(".css")]
            for p in plist:
                texts[p] = re.sub(
                    rf'href="([^"]*?){re.escape(base)}(?:-{g})?\.css(?:\?[^"]*)?"',
                    lambda m: f'href="{m.group(1)}{base}-{g}.css?v={ver}"',
                    texts[p],
                )
        for p, t in texts.items():
            p.write_text(t, encoding="utf-8")
    return stats


# ---------------------------------------------------------------------------


def process_tree(tree: Path) -> dict[str, int]:
    stats = {"fonts": 0, "links": 0, "spa": 0}
    for spa in SPA_FILES:
        p = tree / spa
        if p.is_file():
            t = p.read_text(encoding="utf-8")
            n = t if APP_LOADER_MARKER in t else apply_async_data(t)
            n = fix_spa_markup(n, "/fp2/" if spa.startswith("fp2/") else "/")
            if n != t:
                p.write_text(n, encoding="utf-8")
                stats["spa"] += 1
            if tree == PUBLIC:
                externalize_app_scripts(p)
    stats["terms"] = differentiate_term_pages(tree)
    stats["q_links"], stats["q_topic"] = enhance_question_pages(tree)
    stats["q_law"] = add_law_change_notes(tree)
    stats["q_source"] = add_source_notes(tree)
    stats["q_paid"] = add_paid_mock_promos(tree)
    stats["q_fold"] = fold_question_explanations(tree)
    paid = add_paid_mock_article_promos(tree)
    stats["a_paid"], stats["t_paid"] = paid["articles"], paid["terms"]
    canon = canonical_paths(tree)
    for p in iter_html(tree):
        t = p.read_text(encoding="utf-8")
        n = apply_nonblocking_fonts(t)
        if n != t:
            stats["fonts"] += 1
        n, k = canonicalize_links(n, p.relative_to(tree).as_posix(), canon)
        stats["links"] += k
        if n != t:
            p.write_text(n, encoding="utf-8")
    return stats


def apply_all() -> None:
    (ROOT / "404.html").write_text(PAGE_404, encoding="utf-8")
    today = _dt.datetime.now(JST).date().isoformat()
    for tree in (ROOT, PUBLIC):
        if not tree.is_dir():
            continue
        if tree == PUBLIC:
            # lastmod は、この後処理を終えたリポジトリ直下のページの本文で判定する（後処理の変更も更新として数える）
            total, changed = update_sitemap_lastmod(today)
            print(f"  サイトマップの lastmod: {total} URL（本文が変わったページ {changed} 件を {today} に更新）")
            for name in ("404.html", "sitemap.xml"):
                (PUBLIC / name).write_bytes((ROOT / name).read_bytes())
            (PUBLIC / "fp2").mkdir(exist_ok=True)
            if (ROOT / "fp2" / "sitemap.xml").is_file():
                (PUBLIC / "fp2" / "sitemap.xml").write_bytes((ROOT / "fp2" / "sitemap.xml").read_bytes())
        s = process_tree(tree)
        label = "public_site" if tree == PUBLIC else "リポジトリ直下"
        print(
            f"  {label}: アプリ {s['spa']} 件・用語 {s['terms']} ページ・問題（用語リンク {s['q_links']}／論点名 {s['q_topic']}／法改正の注記 {s['q_law']}／出典 {s['q_source']}／有料模試の案内 {s['q_paid']}／解説の折りたたみ {s['q_fold']}）・有料模試の案内（記事 {s['a_paid']}／用語 {s['t_paid']} ページ）"
            f"・フォント {s['fonts']} ページ・内部リンク {s['links']} 箇所を処理"
        )
        if tree == PUBLIC:
            sizes = split_css_by_group(tree)
            print("  ページ種類別の CSS: " + "、".join(f"{k} {v // 1024}KB" for k, v in sizes.items()))


def check() -> list[str]:
    errors: list[str] = []
    tree = PUBLIC if PUBLIC.is_dir() else ROOT
    for spa in SPA_FILES:
        p = tree / spa
        if not p.is_file():
            continue
        t = p.read_text(encoding="utf-8")
        if _SPA_DUP_CRUMB_RE.search(t) or '<a onclick="sendPasswordReset()">' in t:
            errors.append(f"{spa}: パンくずの重複または href のないリンクが残っています")
        home = "/fp2/" if spa.startswith("fp2/") else "/"
        if home != "/":
            js_text = t
            for name in re.findall(r"'(app-\d+\.js)\?v=", t):
                if (p.parent / name).is_file():
                    js_text += (p.parent / name).read_text(encoding="utf-8")
            if "SITE_CONFIG.siteOrigin) || 'https://fp-master.jp').replace(/\\/$/, '') + '/fp2';" not in js_text:
                errors.append(f"{spa}: canonical を書き換える処理に /fp2 が付いていません（FP3級トップの重複扱いになります）")
            if "+ '/fp2/';" not in js_text:
                errors.append(f"{spa}: SNS 共有の URL が FP2級のトップになっていません")
        if f'<a href="{home}" onclick="event.preventDefault();gotoPage(' not in t:
            errors.append(f"{spa}: パンくずの「トップ」がその級のトップ（{home}）を指していません")
        if not is_async_data_applied(t):
            errors.append(f"{spa}: 問題データの非同期読み込みが適用されていません")
        if tree == PUBLIC:
            if APP_LOADER_MARKER not in t:
                errors.append(f"public_site/{spa}: アプリ本体が外部ファイルに切り出されていません")
            for name in re.findall(r"'(app-\d+\.js)\?v=", t):
                if not (p.parent / name).is_file():
                    errors.append(f"public_site/{spa}: {name} がありません")
    if not (tree / "404.html").is_file():
        errors.append("404.html がありません")
    else:
        for href in _link_targets_404():
            path = href.lstrip("/")
            f = tree / (path + "index.html" if (path == "" or path.endswith("/")) else path)
            if not f.is_file():
                errors.append(f"404.html のリンク切れ: {href}")
    canon = canonical_paths(tree)
    blocking = 0
    noncanon = 0
    for p in iter_html(tree):
        t = p.read_text(encoding="utf-8")
        if _FONT_LINK_RE.search(t):
            blocking += 1
        _, k = canonicalize_links(t, p.relative_to(tree).as_posix(), canon)
        noncanon += k
    if tree == PUBLIC:
        whole = 0
        for p in iter_html(tree):
            rel = p.relative_to(tree).as_posix()
            if _page_group(rel) and re.search(r'href="[^"]*(site-pages|seo-editorial)\.css', p.read_text(encoding="utf-8")[:12000]):
                whole += 1
        if whole:
            errors.append(f"ページ種類別の CSS に差し替わっていないページが {whole} 件あります")
    same_title = 0
    for p in (tree / "terms").glob("g-*.html"):
        if "とは？意味・根拠・試験ポイント｜" in p.read_text(encoding="utf-8")[:6000]:
            same_title += 1
    if same_title:
        errors.append(f"級を含まない用語ページの title が {same_title} 件あります（FP2級の同じ用語と重複）")
    sample = tree / "q/past/y2025/q01/index.html"
    if sample.is_file() and Q_TERMS_MARK not in sample.read_text(encoding="utf-8"):
        errors.append("q/past/y2025/q01: 「この問題に出てくる用語」がありません")
    law_sample = tree / "q/past/y2024/q45/index.html"
    if law_sample.is_file() and Q_LAW_MARK not in law_sample.read_text(encoding="utf-8"):
        errors.append("q/past/y2024/q45: 「2027年6月以降に受検する方へ」の注記がありません")
    no_source = []
    for site in ("", "fp2"):
        qdir = (tree / site if site else tree) / "q"
        # 過去問の入口ページ（tools/past_question_seo.py）。読み込みに失敗すると黙って作られないため確認する
        for hub in ("past/gakka/index.html", "past/jitsugi/index.html", "past/field/tax/index.html", "past/y2026/index.html"):
            if not (qdir / hub).is_file():
                errors.append(f"過去問の入口ページがありません: {(qdir / hub).relative_to(tree).as_posix()}")
        if (qdir / "past/index.html").is_file() and "noindex" not in (qdir / "past/index.html").read_text(encoding="utf-8"):
            errors.append(f"{(qdir / 'past/index.html').relative_to(tree).as_posix()}: 転送ページに noindex がありません")
        for p in sorted(qdir.glob("past/y*/q*/index.html")) + ([qdir / "index.html"] if (qdir / "index.html").is_file() else []):
            if Q_SOURCE_MARK not in p.read_text(encoding="utf-8"):
                no_source.append(p.relative_to(tree).as_posix())
    if no_source:
        errors.append(f"出典の表記がない過去問ページが {len(no_source)} 件あります（例：{no_source[0]}）")
    # 有料模試（note）の案内：設定があるサイトだけ、個別ページと入口ページに入っていること
    for site in ("", "fp2"):
        qdir = (tree / site if site else tree) / "q"
        cfg = paid_mock_config(site)
        for rel in ("past/y2025/q01/index.html", "past/y2025/index.html", "past/gakka/index.html", "index.html"):
            f = qdir / rel
            if not f.is_file():
                continue
            t = f.read_text(encoding="utf-8")
            name = f.relative_to(tree).as_posix()
            if cfg and Q_PAID_MARK not in t:
                errors.append(f"{name}: 有料模試の案内がありません（site-config.json の paidMockExam を確認）")
            elif not cfg and Q_PAID_MARK in t:
                errors.append(f"{name}: paidMockExam が未設定なのに有料模試の案内が残っています")
            elif cfg and 'target="_blank" rel="noopener noreferrer"' not in _PAID_BLOCK_RE.search(t).group(0):
                errors.append(f"{name}: 有料模試の案内のリンクに target/rel がありません")
        for kind, folder, pattern, _faq, _op in PAID_EDITORIAL_KINDS:
            d = (tree / site if site else tree) / folder
            if not d.is_dir():
                continue
            missing = []
            for f in sorted(d.glob(pattern)):
                t = f.read_text(encoding="utf-8")
                want = bool(cfg) and not _paid_excluded(kind, f) and not _is_noindex(t)
                if want != (Q_PAID_MARK in t):
                    missing.append(f.relative_to(tree).as_posix())
            if missing:
                label = "記事" if kind == "articles" else "用語ページ"
                errors.append(f"有料模試の案内の有無が設定と合わない{label}が {len(missing)} 件あります（例：{missing[0]}）")
    if blocking:
        errors.append(f"描画を止める Google Fonts の読み込みが {blocking} ページに残っています")
    if noncanon:
        errors.append(f"正規 URL でない内部リンク（…/index.html）が {noncanon} 箇所に残っています")
    return errors


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[1])
    ap.add_argument("--check", action="store_true", help="適用済みかどうかだけ検査する")
    args = ap.parse_args()
    if args.check:
        errs = check()
        for e in errs:
            print("error:", e, file=sys.stderr)
        if not errs:
            print("SEO 仕上げの検査: OK")
        return 1 if errs else 0
    apply_all()
    errs = check()
    for e in errs:
        print("error:", e, file=sys.stderr)
    return 1 if errs else 0


if __name__ == "__main__":
    raise SystemExit(main())
