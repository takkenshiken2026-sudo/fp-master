# -*- coding: utf-8 -*-
"""法改正で変わる数値の一覧（年1回の見直し用）。

使い方（毎年の見直し手順は docs/law-update-procedure.md）:
  python3 tools/check_law_parameters.py           # 古い数値が残っていないか検査し、使用箇所の一覧を書き出す
  python3 tools/check_law_parameters.py --strict  # 見直し期限切れも失敗扱いにする

各項目:
  id        … 識別子
  name      … 項目名
  current   … 現行の値（法令基準日時点）。確信のない値は「要確認」と書く（推測で埋めない）
  since     … 適用開始
  previous  … 改正前の値
  stale     … 改正前の値を「現行の値として」書いている記述を見つける正規表現のリスト
  history   … stale に一致しても、前後にこの語があれば「改正前の説明」とみなして除外する
  keywords  … 使用箇所の一覧に出す語（正規表現。改正時にどの解説を見直すかの目安）
  review_by … 次に見直す期限（YYYY-MM-DD）。過ぎると警告
  source    … 根拠・確認先
"""

# FP試験の法令基準日：その年度の4月1日（2026年度試験は2026年4月1日現在の法令）。
LAW_BASE_DATE = "2026-04-01"

# 改正前の説明であることを示す語（stale の除外に使う共通の語）
COMMON_HISTORY = (
    "2024年分", "2023年分", "まで", "改正前", "出題時点", "当時", "以前", "旧", "従来",
)

PARAMS = [
    dict(
        id="income_tax_basic_deduction",
        name="所得税の基礎控除（合計所得金額2,350万円以下）",
        current="58万円（合計所得金額655万円以下は2025・2026年分の特例加算あり、最高95万円）",
        since="2025年分",
        previous="48万円（2024年分まで）",
        stale=[r"(所得税の)?基礎控除(額|の額)?(は|＝|：|が)?\s*48万円"],
        history=(),
        keywords=[r"基礎控除.{0,8}(48|58|95|88|68|63)万円", r"所得税の基礎控除"],
        review_by="2026-12-31",
        source="所得税法86条、租税特別措置法41条の16の2（令和7年度税制改正）",
    ),
    dict(
        id="employment_income_deduction_min",
        name="給与所得控除の最低額",
        current="65万円",
        since="2025年分",
        previous="55万円（2024年分まで）",
        stale=[r"給与所得控除(額)?(の最低(額|保障額)?)?(は|＝|：)?\s*55万円", r"給与所得控除.{0,30}最低\s*55万円"],
        history=(),
        keywords=["給与所得控除"],
        review_by="2026-12-31",
        source="所得税法28条（令和7年度税制改正）",
    ),
    dict(
        id="dependent_income_requirement",
        name="同一生計配偶者・扶養親族の合計所得金額の要件",
        current="58万円以下（給与収入のみなら123万円以下）",
        since="2025年分",
        previous="48万円以下（給与収入のみなら103万円以下。2024年分まで）",
        stale=[r"合計所得(金額)?(が|は)?\s*48万円以下", r"48万円以下の(配偶者|扶養親族|親族)", r"給与収入(が|は)?\s*103万円以下"],
        history=(),
        keywords=["扶養親族", "配偶者控除", "123万円", "103万円"],
        review_by="2026-12-31",
        source="所得税法2条1項33号・34号（令和7年度税制改正）",
    ),
    dict(
        id="lifetime_gift_addback",
        name="相続開始前の贈与の加算期間（暦年課税）",
        current="7年以内（2024年1月1日以後の贈与から段階的に延長）",
        since="2024年1月1日以後の贈与",
        previous="3年以内",
        stale=[r"(生前贈与加算|相続開始前).{0,12}3年以内"],
        history=("2023年",),
        keywords=["生前贈与加算", "7年以内"],
        review_by="2026-12-31",
        source="相続税法19条（令和5年度税制改正）",
    ),
    dict(
        id="pension_split_deadline",
        name="離婚時の年金分割の請求期限",
        current="離婚等をした日の翌日から5年以内（2026年4月1日以後の離婚等）。それより前の離婚等は2年以内",
        since="2026年4月1日以後の離婚等",
        previous="2年以内",
        stale=[r"年金分割.{0,40}2年以内"],
        history=("2026年4月",),
        keywords=["年金分割"],
        review_by="2027-04-01",
        source="令和7年年金制度改正法・令和8年厚生労働省令第38号、日本年金機構",
    ),
    dict(
        id="employment_insurance_hours",
        name="雇用保険の適用要件（週の所定労働時間）",
        current="20時間以上（2028年10月から10時間以上に拡大予定）",
        since="—",
        previous="—",
        stale=[],
        history=(),
        keywords=["週の所定労働時間", "20時間以上"],
        review_by="2028-10-01",
        source="雇用保険法（令和6年改正、2028年10月施行予定）",
    ),
    dict(
        id="nisa_limits",
        name="ＮＩＳＡの投資枠",
        current="つみたて投資枠 年120万円・成長投資枠 年240万円・生涯1,800万円（成長は1,200万円まで）",
        since="2024年1月",
        previous="一般ＮＩＳＡ年120万円・つみたてＮＩＳＡ年40万円（2023年まで）",
        stale=[r"つみたてＮＩＳＡ.{0,10}年40万円"],
        history=("2023年",),
        keywords=["ＮＩＳＡ", "NISA", "成長投資枠", "つみたて投資枠"],
        review_by="2026-12-31",
        source="租税特別措置法37条の14",
    ),
    dict(
        id="old_age_basic_pension_full",
        name="老齢基礎年金の満額（年額）",
        current="要確認（毎年4月に改定。2025年度は831,700円（昭和31年4月2日以後生まれ））",
        since="毎年度",
        previous="—",
        stale=[],
        history=(),
        keywords=[r"老齢基礎年金.{0,12}満額", r"満額.{0,12}老齢基礎年金"],
        review_by="2026-04-30",
        source="日本年金機構（年金額の改定）",
    ),
    dict(
        id="working_pension_threshold",
        name="在職老齢年金の支給停止調整額",
        current="要確認（2025年度は51万円。2026年4月から62万円に引き上げる改正あり）",
        since="毎年度",
        previous="50万円（2024年度）、51万円（2025年度）",
        stale=[],
        history=(),
        keywords=["在職老齢年金", "支給停止調整額"],
        review_by="2026-04-30",
        source="日本年金機構、令和7年年金制度改正法",
    ),
    dict(
        id="high_cost_medical",
        name="高額療養費の自己負担限度額（70歳未満）",
        current="要確認（区分ウ：80,100円＋（総医療費－267,000円）×1％。見直しの議論が続いている）",
        since="—",
        previous="—",
        stale=[],
        history=(),
        keywords=["高額療養費", "自己負担限度額"],
        review_by="2026-08-31",
        source="厚生労働省（高額療養費制度）",
    ),
    dict(
        id="housing_loan_deduction",
        name="住宅ローン控除（控除率・借入限度額・控除期間）",
        current="要確認（控除率0.7％。2026年以後の入居分の借入限度額などは税制改正で確認）",
        since="—",
        previous="控除率1％（2021年入居まで）",
        stale=[r"住宅(ローン|借入金等特別)控除.{0,20}控除率(は)?\s*1％"],
        history=("2021年",),
        keywords=["住宅ローン控除", "住宅借入金等特別控除"],
        review_by="2026-12-31",
        source="租税特別措置法41条",
    ),
    dict(
        id="ideco_limits",
        name="iDeCo の拠出限度額",
        current="要確認（2025年度税制改正で限度額の引上げが決まっており、施行日以後は数値が変わる）",
        since="—",
        previous="—",
        stale=[],
        history=(),
        keywords=["iDeCo", "ｉＤｅＣｏ", "個人型確定拠出年金"],
        review_by="2026-12-31",
        source="確定拠出年金法施行令、厚生労働省",
    ),
]
