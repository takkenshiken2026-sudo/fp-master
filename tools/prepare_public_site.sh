#!/usr/bin/env bash
# GitHub Pages 用: SPA（index.html）＋生成済みデータ・静的ページを public_site/ に配置する。
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
OUT="$ROOT/public_site"
rm -rf "$OUT"
mkdir -p "$OUT"
cd "$ROOT"
for f in \
  index.html \
  about.html \
  privacy.html \
  contact.html \
  related-sites.html \
  site-config.json \
  site-config.js \
  site-pages.css \
  site-theme.css \
  q-materials.css \
  seo-editorial.css \
  site-q-index.js \
  site-terms-index.js \
  site-compare-index.js \
  site-knowledge-hub-index.js \
  site-priority-index.js \
  site-analytics.js \
  CNAME \
  robots.txt \
  sitemap.xml \
  .nojekyll \
  favicon.ico \
  exam-site-data-past.js \
  exam-site-data-practice.js \
  exam-site-data-ichimondou.js
do
  if [[ ! -e "$f" ]]; then
    echo "prepare_public_site.sh: 必須ファイルがありません: $f" >&2
    echo "先に python3 tools/csv_to_exam_site_past_js.py と各生成スクリプトを実行してください。" >&2
    exit 1
  fi
  cp "$f" "$OUT/"
done
# AdSense: adsenseClientId があるサイトは ads.txt を必須（ドメインルートで 200 配信）
ADSENSE_CLIENT="$(python3 - <<'PY'
import json
from pathlib import Path
cfg = json.loads(Path("site-config.json").read_text(encoding="utf-8"))
print(str(cfg.get("adsenseClientId") or "").strip())
PY
)"
if [[ -n "$ADSENSE_CLIENT" ]]; then
  if [[ ! -f "$ROOT/ads.txt" ]]; then
    echo "prepare_public_site.sh: adsenseClientId 設定時は ads.txt が必須です（tools/write_ads_txt.py を実行）。" >&2
    exit 1
  fi
  cp "$ROOT/ads.txt" "$OUT/"
  if [[ ! -f "$OUT/ads.txt" ]]; then
    echo "prepare_public_site.sh: public_site/ads.txt の配置に失敗しました。" >&2
    exit 1
  fi
elif [[ -f "$ROOT/ads.txt" ]]; then
  cp "$ROOT/ads.txt" "$OUT/"
fi
for d in articles q terms; do
  if [[ -d "$ROOT/$d" ]]; then
    cp -R "$ROOT/$d" "$OUT/"
  fi
done
# サイト固有 SPA データ（eisei1 / eisei2 など）。無ければスキップ。
for f in eisei1-*.js eisei2-*.js; do
  if [[ -f "$ROOT/$f" ]]; then
    cp "$ROOT/$f" "$OUT/"
  fi
done
if [[ -f "$ROOT/privacy-terms.html" ]]; then
  cp "$ROOT/privacy-terms.html" "$OUT/"
fi
# SPA トップ（index.html）用。CSS/JS を index から分離したサイト向け。
for f in site-spa.css site-spa-fields.js site-app.css; do
  if [[ -f "$ROOT/$f" ]]; then
    cp "$ROOT/$f" "$OUT/"
  fi
done
if [[ -f "$ROOT/docs/glossary-article-slugs.json" ]]; then
  mkdir -p "$OUT/docs"
  cp "$ROOT/docs/glossary-article-slugs.json" "$OUT/docs/"
fi
if [[ -d "$ROOT/assets/brand" ]]; then
  mkdir -p "$OUT/assets"
  cp -R "$ROOT/assets/brand" "$OUT/assets/"
fi
# FP2級の資料画像（実技・学科の問題 PDF から切り出したもの。/assets/q-diagrams/ で参照）
if compgen -G "$ROOT/assets/q-diagrams/fp2-*.png" > /dev/null; then
  mkdir -p "$OUT/assets/q-diagrams"
  cp "$ROOT"/assets/q-diagrams/fp2-*.png "$OUT/assets/q-diagrams/"
fi
if [[ -d "$ROOT/images/affiliate" ]]; then
  mkdir -p "$OUT/images"
  cp -R "$ROOT/images/affiliate" "$OUT/images/"
fi
if [[ -d "$ROOT/fp2" ]] && [[ -f "$ROOT/fp2/index.html" ]]; then
  mkdir -p "$OUT/fp2"
  cp -R "$ROOT/fp2/." "$OUT/fp2/"
fi
if [[ -f "$ROOT/favicon.ico" ]]; then
  cp "$ROOT/favicon.ico" "$OUT/favicon.ico"
fi
n="$(find "$OUT" -type f | wc -l | tr -d ' ')"
if grep -q 'site-spa.css' "$OUT/index.html" 2>/dev/null && [[ ! -f "$OUT/site-spa.css" ]]; then
  echo "prepare_public_site.sh: index.html が site-spa.css を参照していますが public_site にありません。" >&2
  exit 1
fi
if grep -q 'site-spa-fields.js' "$OUT/index.html" 2>/dev/null && [[ ! -f "$OUT/site-spa-fields.js" ]]; then
  echo "prepare_public_site.sh: index.html が site-spa-fields.js を参照していますが public_site にありません。" >&2
  exit 1
fi
if grep -q 'site-app.css' "$OUT/index.html" 2>/dev/null && [[ ! -f "$OUT/site-app.css" ]]; then
  echo "prepare_public_site.sh: index.html が site-app.css を参照していますが public_site にありません。" >&2
  exit 1
fi
if grep -rq 'seo-editorial.css' "$OUT/terms" "$OUT/articles" 2>/dev/null && [[ ! -f "$OUT/seo-editorial.css" ]]; then
  echo "prepare_public_site.sh: 用語・ガイドが seo-editorial.css を参照していますが public_site にありません。" >&2
  exit 1
fi
echo "prepare_public_site.sh: $OUT に $n ファイルを配置しました。"
