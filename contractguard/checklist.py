"""Deterministic statute checklist, scoped by jurisdiction.

The LLM analysis is good at judgment calls, but a few statute rules are
hard lines with numeric caps, and a wrong answer there is not an
opinion, it is a violation. Those are checkable without a model.

Rules are grouped by jurisdiction:

- ``cn``: PRC labor and civil law. Probation length, probation pay,
  penalty scope, non-compete duration and compensation, overtime pay
  floors, earnest-money ratio, lease term, social insurance, private-
  lending rate cap, pre-deducted interest.
- ``us-ca``: California residential leases. Security-deposit cap and
  refundability, landlord-entry notice, deposit-return deadline.

Each rule returns one of three statuses:

- ``violation``: the contract breaks the rule, with the clause quoted.
- ``ok``: the relevant clause exists and stays within the cap.
- ``unknown``: the contract does not say enough to judge. We never claim
  "ok" when the clause is missing or unparseable; silence is not
  compliance.
"""

from __future__ import annotations

import re

from contractguard import us_ca
from contractguard.models import StatuteCheck, StatuteStatus
from contractguard.parser import rule_text

_CN_NUM = {
    "零": 0,
    "一": 1,
    "二": 2,
    "两": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
    "十一": 11,
    "十二": 12,
}


def _cn_int(token: str) -> int | None:
    """Parse an integer written as digits or simple Chinese numerals."""
    token = token.strip()
    if token.isdigit():
        return int(token)
    if token in _CN_NUM:
        return _CN_NUM[token]
    if "十" in token:
        left, _, right = token.partition("十")
        tens = _CN_NUM.get(left, 1 if left == "" else -1)
        ones = _CN_NUM.get(right, 0 if right == "" else -1)
        if tens > 0 and ones >= 0:
            return tens * 10 + ones
    return None


def _search_number(
    patterns: list[str], text: str, skip_if_contains: str | None = None
) -> tuple[int, str] | tuple[None, None]:
    """Return (value, matched_excerpt) for the first usable match."""
    for pattern in patterns:
        for m in re.finditer(pattern, text):
            if skip_if_contains and skip_if_contains in m.group(0):
                continue
            value = _cn_int(m.group(1))
            if value is not None:
                return value, m.group(0)
    return None, None


def _excerpt(text: str, needle: str, span: int = 60) -> str:
    """Clip a readable excerpt around a matched phrase."""
    idx = text.find(needle)
    if idx < 0:
        return needle
    start = max(0, idx - 10)
    end = min(len(text), idx + len(needle) + span)
    return text[start:end].strip()


_PROBATION_MONTHS = [
    r"试用期[^。；;]{0,12}?([0-9]+|[一二两三四五六七八九十]+)\s*个?月",
    r"[Pp]robation[^.]{0,40}?([0-9]+)\s*months?",
]
_CONTRACT_YEARS = [
    r"(?:合同|劳动合?同|本合同|租赁(?:合同|期限)?)[^。；;]{0,16}?([0-9]+|[一二两三四五六七八九十]+)\s*年",
    r"(?:fixed[- ]term|term|lease)[^.]{0,40}?([0-9]+)\s*years?",
]
_CONTRACT_MONTHS_ONLY = [
    r"(?:合同|本合同|期限)[^。；;]{0,16}?([0-9]+|[一二两三四五六七八九十]+)\s*个?月",
    r"(?:fixed[- ]term|term)[^.]{0,40}?([0-9]+)\s*months?",
]
_OPEN_ENDED = ["无固定期限", "open-ended", "open ended"]


def _probation_cap_months(term_months: int | None) -> int | None:
    """Statutory probation cap by contract term (LCL art. 19)."""
    if term_months is None:
        return None
    if term_months < 3:
        return 0
    if term_months < 12:
        return 1
    if term_months < 36:
        return 2
    return 6


def check_probation_duration(text: str, lang: str) -> StatuteCheck:
    """Probation period must not exceed the statutory cap for the term."""
    basis = "《劳动合同法》第十九条 / PRC Labor Contract Law, Art. 19"
    probation, probation_quote = _search_number(_PROBATION_MONTHS, text)
    if probation is None:
        return StatuteCheck(
            rule_id="cn_probation_duration_cap",
            title="试用期上限 / Probation cap",
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="未找到明确的试用期月数，无法判断 / No explicit probation length found.",
        )
    open_ended = any(marker in text for marker in _OPEN_ENDED)
    years, _ = _search_number(_CONTRACT_YEARS, text, skip_if_contains="试用")
    months, _ = _search_number(_CONTRACT_MONTHS_ONLY, text, skip_if_contains="试用")
    term_months = 120 if open_ended else (years * 12 if years is not None else months)
    cap = _probation_cap_months(term_months)
    if cap is None:
        return StatuteCheck(
            rule_id="cn_probation_duration_cap",
            title="试用期上限 / Probation cap",
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail=f"试用期 {probation} 个月，但合同期限无法解析，无法核对上限 / "
            f"Probation is {probation} months, but the contract term is unparseable.",
            quote=probation_quote,
        )
    excerpt = _excerpt(text, probation_quote)
    if cap == 0:
        return StatuteCheck(
            rule_id="cn_probation_duration_cap",
            title="试用期上限 / Probation cap",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail=f"合同期限不足 3 个月，依法不得约定试用期，却写了 {probation} 个月 / "
            f"Term under 3 months may not carry any probation, but {probation} months is stated.",
            quote=excerpt,
        )
    if probation > cap:
        return StatuteCheck(
            rule_id="cn_probation_duration_cap",
            title="试用期上限 / Probation cap",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail=f"试用期 {probation} 个月超出法定上限 {cap} 个月 / "
            f"Probation of {probation} months exceeds the statutory cap of {cap}.",
            quote=excerpt,
        )
    return StatuteCheck(
        rule_id="cn_probation_duration_cap",
        title="试用期上限 / Probation cap",
        basis=basis,
        status=StatuteStatus.OK,
        detail=f"试用期 {probation} 个月在上限 {cap} 个月之内 / "
        f"Probation of {probation} months is within the {cap}-month cap.",
        quote=excerpt,
    )


def check_probation_wage(text: str, lang: str) -> StatuteCheck:
    """Probation pay must be at least 80% of the agreed wage (LCL art. 20)."""
    basis = "《劳动合同法》第二十条 / PRC Labor Contract Law, Art. 20"
    m = re.search(r"试用期工资[^。；;]{0,20}?([0-9]+)\s*%", text)
    if not m:
        m = re.search(r"[Pp]robation[^.]{0,40}?([0-9]+)\s*%[^.]{0,20}(?:wage|salary|pay)", text)
    if not m:
        m = re.search(r"试用期工资[^。；;]{0,10}?(八|九)折", text)
        if m:
            ratio = 80 if m.group(1) == "八" else 90
            return _wage_verdict(ratio, basis, m.group(0), text)
        return StatuteCheck(
            rule_id="cn_probation_wage_floor",
            title="试用期工资底线 / Probation wage floor",
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="未找到试用期工资的比例或金额，无法判断 / No probation wage ratio or figure found.",
        )
    return _wage_verdict(int(m.group(1)), basis, m.group(0), text)


def _wage_verdict(ratio: int, basis: str, needle: str, text: str) -> StatuteCheck:
    if ratio < 80:
        return StatuteCheck(
            rule_id="cn_probation_wage_floor",
            title="试用期工资底线 / Probation wage floor",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail=f"试用期工资仅为约定工资的 {ratio}%，低于法定 80% 底线 / "
            f"Probation pay is {ratio}% of the agreed wage, below the 80% floor.",
            quote=_excerpt(text, needle),
        )
    return StatuteCheck(
        rule_id="cn_probation_wage_floor",
        title="试用期工资底线 / Probation wage floor",
        basis=basis,
        status=StatuteStatus.OK,
        detail=f"试用期工资为约定工资的 {ratio}%，不低于 80% / "
        f"Probation pay is {ratio}% of the agreed wage, at or above 80%.",
        quote=_excerpt(text, needle),
    )


def check_noncompete(text: str, lang: str) -> StatuteCheck:
    """Non-compete must stay within 2 years and carry compensation (LCL art. 23/24)."""
    basis = "《劳动合同法》第二十三、二十四条 / PRC Labor Contract Law, Arts. 23-24"
    anchor = re.search(r"竞业限制|竞业禁止|[Nn]on-?compete", text)
    if not anchor:
        return StatuteCheck(
            rule_id="cn_noncompete_term_and_compensation",
            title="竞业限制期限与补偿 / Non-compete term & compensation",
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="未发现竞业限制条款 / No non-compete clause found.",
        )
    years, years_quote = _search_number([r"竞业[限禁]制[^。；;]{0,20}?([0-9]+|[一二两三四五六七八九十]+)\s*年"], text)
    months, months_quote = _search_number(
        [
            r"竞业[限禁]制[^。；;]{0,20}?([0-9]+|[一二两三四五六七八九十]+)\s*个?月",
            r"[Nn]on-?compete[^.]{0,40}?([0-9]+)\s*(?:years?|months?)",
        ],
        text,
    )
    term_months = years * 12 if years is not None else months
    quote = _excerpt(text, years_quote or months_quote or anchor.group(0))
    # Compensation must be tied to the non-compete clause itself. A bare
    # 经济补偿 anywhere in the contract is the LCL 46/47 severance term,
    # not non-compete compensation — reading it as one used to report
    # illegal no-compensation clauses as OK. Require the two to share a
    # sentence; split clauses ("…竞业补偿金。") still match.
    sentences = re.split(r"(?<=[。；;.!？?])\s*", text)
    has_compensation = any(
        "补偿" in s for s in sentences if re.search(r"竞业|同业竞争|[Nn]on-?compete", s)
    )
    if term_months is not None and term_months > 24:
        return StatuteCheck(
            rule_id="cn_noncompete_term_and_compensation",
            title="竞业限制期限与补偿 / Non-compete term & compensation",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail=f"竞业限制期限 {term_months} 个月超过法定 2 年上限 / "
            f"Non-compete term of {term_months} months exceeds the 2-year cap.",
            quote=quote,
        )
    if not has_compensation:
        return StatuteCheck(
            rule_id="cn_noncompete_term_and_compensation",
            title="竞业限制期限与补偿 / Non-compete term & compensation",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail="约定了竞业限制义务，但全文未见按月经济补偿，条款效力存疑 / "
            "A non-compete duty is imposed but no monthly compensation appears anywhere.",
            quote=quote,
        )
    if term_months is None:
        return StatuteCheck(
            rule_id="cn_noncompete_term_and_compensation",
            title="竞业限制期限与补偿 / Non-compete term & compensation",
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="有竞业限制与补偿安排，但期限无法解析 / "
            "Non-compete with compensation found, but the term is unparseable.",
            quote=quote,
        )
    return StatuteCheck(
        rule_id="cn_noncompete_term_and_compensation",
        title="竞业限制期限与补偿 / Non-compete term & compensation",
        basis=basis,
        status=StatuteStatus.OK,
        detail=f"竞业限制 {term_months} 个月且有经济补偿，符合 2 年上限 / "
        f"Non-compete of {term_months} months with compensation, within the 2-year cap.",
        quote=quote,
    )


def check_penalty_scope(text: str, lang: str) -> StatuteCheck:
    """Worker penalties are only lawful for training service periods and
    non-competes; anything broader is void (LCL art. 22, 23, 25)."""
    basis = "《劳动合同法》第二十二、二十三、二十五条 / PRC Labor Contract Law, Arts. 22-25"
    sentences = re.split(r"(?<=[。；;.!？?])\s*", text)
    allowed = ("培训", "服务期", "竞业", "training", "non-?compete")
    offenders: list[str] = []
    for sentence in sentences:
        if "违约金" not in sentence and "liquidated damages" not in sentence.lower():
            continue
        window = sentence
        if not any(re.search(anchor, window, re.IGNORECASE) for anchor in allowed):
            offenders.append(sentence.strip())
    if offenders:
        return StatuteCheck(
            rule_id="cn_penalty_scope_limit",
            title="违约金适用范围 / Penalty scope",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail=f"发现 {len(offenders)} 处与培训服务期或竞业限制无关的违约金约定，依法无效 / "
            f"Found {len(offenders)} penalty clause(s) untied to training or non-compete, void by law.",
            quote=offenders[0][:120],
        )
    if re.search(r"违约金|liquidated damages", text, re.IGNORECASE):
        return StatuteCheck(
            rule_id="cn_penalty_scope_limit",
            title="违约金适用范围 / Penalty scope",
            basis=basis,
            status=StatuteStatus.OK,
            detail="违约金均挂在培训服务期或竞业限制语境下，未越界 / "
            "Penalty clauses are all anchored to training or non-compete contexts.",
            quote=_excerpt(text, "违约金"),
        )
    return StatuteCheck(
        rule_id="cn_penalty_scope_limit",
        title="违约金适用范围 / Penalty scope",
        basis=basis,
        status=StatuteStatus.UNKNOWN,
        detail="未发现违约金条款 / No penalty clause found.",
    )


_MONEY_RE = r"([0-9]+(?:\.[0-9]+)?)\s*(万)?\s*(?:元|块)"


def _money_amount(sentence: str) -> float | None:
    m = re.search(_MONEY_RE, sentence)
    if not m:
        return None
    value = float(m.group(1))
    return value * 10000 if m.group(2) else value


def check_training_penalty(text: str, lang: str) -> StatuteCheck:
    """A training-service-period penalty may not exceed the training cost the
    employer actually provided; the excess is void (LCL art. 22)."""
    basis = "《劳动合同法》第二十二条 / PRC Labor Contract Law, Art. 22"
    title = "培训违约金上限 / Training penalty cap"
    sentences = re.split(r"(?<=[。；;.!？?])\s*", text)
    penalty_sentences = []
    for i, s in enumerate(sentences):
        if "违约金" not in s and "liquidated damages" not in s.lower():
            continue
        # the anchor can sit in the preceding sentence ("公司提供专项培训，服务期两年。提前离职的，应支付违约金...")
        context = s if i == 0 else sentences[i - 1] + s
        if re.search(r"培训|服务期|training", context, re.IGNORECASE):
            penalty_sentences.append(s)
    if not penalty_sentences:
        return StatuteCheck(
            rule_id="cn_training_penalty_cap",
            title=title,
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="未发现培训服务期违约金条款 / No training-tied penalty clause found.",
        )

    penalty = _money_amount(penalty_sentences[0])
    cost_sentence = next(
        (s for s in sentences if re.search(r"培训费[用]?|training (?:cost|fee)", s, re.IGNORECASE)),
        None,
    )
    cost = _money_amount(cost_sentence) if cost_sentence else None

    quote = _excerpt(text, penalty_sentences[0][:24])
    if penalty is None:
        return StatuteCheck(
            rule_id="cn_training_penalty_cap",
            title=title,
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="有培训违约金条款但金额无法解析 / Training penalty clause found, amount unparseable.",
            quote=quote,
        )
    if cost is None:
        return StatuteCheck(
            rule_id="cn_training_penalty_cap",
            title=title,
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail=f"违约金 {penalty:,.0f} 元，但全文未写明培训费用，上限无从核验 / "
            f"Penalty of {penalty:,.0f} found, but no training cost is stated, so the cap cannot be checked.",
            quote=quote,
        )
    if penalty > cost:
        return StatuteCheck(
            rule_id="cn_training_penalty_cap",
            title=title,
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail=f"违约金 {penalty:,.0f} 元超过培训费用 {cost:,.0f} 元，超出部分依法无效 / "
            f"Penalty {penalty:,.0f} exceeds the stated training cost {cost:,.0f}; the excess is void.",
            quote=quote,
        )
    return StatuteCheck(
        rule_id="cn_training_penalty_cap",
        title=title,
        basis=basis,
        status=StatuteStatus.OK,
        detail=f"违约金 {penalty:,.0f} 元未超过培训费用 {cost:,.0f} 元 / "
        f"Penalty {penalty:,.0f} stays within the stated training cost {cost:,.0f}.",
        quote=quote,
    )


def check_earnest_money(text: str, lang: str) -> StatuteCheck:
    """Earnest money (定金) must not exceed 20% of the contract value
    (Civil Code art. 586)."""
    basis = "《民法典》第五百八十六条 / PRC Civil Code, Art. 586"
    deposit_m = re.search(r"定金[^。；;]{0,12}?([0-9][0-9,]*(?:\.[0-9]+)?)\s*(万)?\s*(?:元|块)", text)
    if not deposit_m:
        return StatuteCheck(
            rule_id="cn_earnest_money_cap",
            title="定金比例上限 / Earnest-money cap",
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="未发现明确定金金额（押金不在本条约束范围）/ "
            "No explicit earnest-money amount found (ordinary deposits are outside this rule).",
        )
    deposit = float(deposit_m.group(1).replace(",", "")) * (10000 if deposit_m.group(2) else 1)
    total_m = re.search(
        r"(?:合同总金额|合同总额|租金总额)"
        r"[^。；;]{0,10}?([0-9][0-9,]*(?:\.[0-9]+)?)\s*(万)?\s*元",
        text,
    )
    if not total_m:
        rent_m = re.search(r"(?:月租金|租金)[^。；;]{0,10}?([0-9][0-9,]*(?:\.[0-9]+)?)\s*(万)?\s*元", text)
        months, _ = _search_number(_CONTRACT_MONTHS_ONLY, text)
        years, _ = _search_number(_CONTRACT_YEARS, text)
        term = years * 12 if years is not None else months
        if rent_m and term:
            total = float(rent_m.group(1).replace(",", "")) * (10000 if rent_m.group(2) else 1) * term
        else:
            return StatuteCheck(
                rule_id="cn_earnest_money_cap",
                title="定金比例上限 / Earnest-money cap",
                basis=basis,
                status=StatuteStatus.UNKNOWN,
                detail=f"定金 {deposit:,.0f} 元，但合同总额无法推算 / "
                f"Earnest money is {deposit:,.0f}, but the contract total cannot be derived.",
                quote=_excerpt(text, deposit_m.group(0)),
            )
    else:
        total = float(total_m.group(1).replace(",", "")) * (10000 if total_m.group(2) else 1)
    cap = total * 0.2
    if deposit > cap:
        return StatuteCheck(
            rule_id="cn_earnest_money_cap",
            title="定金比例上限 / Earnest-money cap",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail=f"定金 {deposit:,.0f} 元超出合同总额 20%（{cap:,.0f} 元），超出部分无效 / "
            f"Earnest money {deposit:,.0f} exceeds 20% of the contract value ({cap:,.0f}); the excess is void.",
            quote=_excerpt(text, deposit_m.group(0)),
        )
    return StatuteCheck(
        rule_id="cn_earnest_money_cap",
        title="定金比例上限 / Earnest-money cap",
        basis=basis,
        status=StatuteStatus.OK,
        detail=f"定金 {deposit:,.0f} 元未超合同总额 20% / "
        f"Earnest money {deposit:,.0f} stays within 20% of the contract value.",
        quote=_excerpt(text, deposit_m.group(0)),
    )


def check_lease_term(text: str, lang: str) -> StatuteCheck:
    """A lease term may not exceed 20 years (Civil Code art. 705)."""
    basis = "《民法典》第七百零五条 / PRC Civil Code, Art. 705"
    years, years_quote = _search_number(
        [
            r"租赁期限[^。；;]{0,12}?([0-9]+|[一二两三四五六七八九十]+)\s*年",
            r"[Ll]ease term[^.]{0,30}?([0-9]+)\s*years?",
        ],
        text,
    )
    if years is None:
        return StatuteCheck(
            rule_id="cn_lease_term_cap",
            title="租赁期限上限 / Lease-term cap",
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="未找到明确的租赁年限 / No explicit lease term in years found.",
        )
    if years > 20:
        return StatuteCheck(
            rule_id="cn_lease_term_cap",
            title="租赁期限上限 / Lease-term cap",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail=f"租赁期限 {years} 年超过 20 年上限，超出部分无效 / "
            f"Lease term of {years} years exceeds the 20-year cap; the excess is void.",
            quote=_excerpt(text, years_quote),
        )
    return StatuteCheck(
        rule_id="cn_lease_term_cap",
        title="租赁期限上限 / Lease-term cap",
        basis=basis,
        status=StatuteStatus.OK,
        detail=f"租赁期限 {years} 年在 20 年上限之内 / Lease term of {years} years is within the 20-year cap.",
        quote=_excerpt(text, years_quote),
    )


# 《劳动法》第四十四条的三档加班费率下限
_OVERTIME_DAY_TYPES = [
    (("法定节假日", "节假日", "法定假日", "public holiday"), 300),
    (("休息日", "周末", "rest day", "weekend"), 200),
    (("工作日", "延时", "延长工作时间", "weekday", "overtime"), 150),
]
_OVERTIME_PAY_PCT = [
    r"加班[^。；;]{0,24}?(?:工资|报酬|费用|加班费)[^。；;]{0,16}?([0-9]+)\s*%",
    r"(?:加班工资|加班费)[^。；;]{0,16}?按?([0-9]+)\s*%",
    r"[Oo]vertime[^.]{0,40}?([0-9]+)\s*%",
]
_OVERTIME_WAIVER = [
    "自愿放弃加班费",
    "放弃加班工资",
    "不再另行支付加班费",
    "不再支付加班工资",
    "无需支付加班费",
    "不支付加班费",
    "waive any overtime pay",
    "no overtime pay",
]
_OVERTIME_BUNDLED = [
    "工资已包含加班",
    "薪资已包含加班",
    "包薪",
    "工资中已含加班",
    "salary already includes overtime",
    "overtime is included in the salary",
]


def _overtime_floor(context: str) -> int:
    """Statutory floor for the day type mentioned nearest the rate."""
    for markers, floor in _OVERTIME_DAY_TYPES:
        if any(marker in context for marker in markers):
            return floor
    return 150  # no day type named: the weekday rate is the minimum


def check_overtime_pay(text: str, lang: str) -> StatuteCheck:
    """Overtime pay must meet the statutory 150/200/300% floors."""
    basis = "《劳动法》第四十四条 / PRC Labor Law, Art. 44"
    rule_id = "cn_overtime_pay_floor"
    title = "加班费下限 / Overtime pay floor"

    for marker in _OVERTIME_WAIVER:
        if marker in text:
            return StatuteCheck(
                rule_id=rule_id,
                title=title,
                basis=basis,
                status=StatuteStatus.VIOLATION,
                detail="约定免除加班费，法定费率不得以约定排除 / "
                "The contract waives overtime pay, which the statutory floors forbid.",
                quote=_excerpt(text, marker),
            )

    rate, rate_quote = _search_number(_OVERTIME_PAY_PCT, text)
    if rate is None:
        for marker in _OVERTIME_BUNDLED:
            if marker in text:
                return StatuteCheck(
                    rule_id=rule_id,
                    title=title,
                    basis=basis,
                    status=StatuteStatus.UNKNOWN,
                    detail="约定工资已含加班费（包薪）：是否达标取决于工资拆分会否仍达法定费率，"
                    "文本无法判断 / Salary stated to include overtime; compliance "
                    "depends on the split, which the text does not show.",
                    quote=_excerpt(text, marker),
                )
        return StatuteCheck(
            rule_id=rule_id,
            title=title,
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="未找到明确的加班费率，无法判断 / No explicit overtime rate found.",
        )

    context = _excerpt(text, rate_quote, span=80)
    floor = _overtime_floor(context)
    if rate < floor:
        return StatuteCheck(
            rule_id=rule_id,
            title=title,
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail=f"加班费率 {rate}% 低于该类时段法定下限 {floor}% / "
            f"Overtime rate of {rate}% is below the {floor}% statutory floor for that day type.",
            quote=context,
        )
    return StatuteCheck(
        rule_id=rule_id,
        title=title,
        basis=basis,
        status=StatuteStatus.OK,
        detail=f"加班费率 {rate}% 达到下限 {floor}% / Overtime rate of {rate}% meets the {floor}% floor.",
        quote=context,
    )


_SOCIAL_WAIVER = [
    "自愿放弃社保",
    "自愿放弃缴纳社保",
    "自愿放弃社会保险",
    "放弃社保",
    "放弃缴纳社会保险",
    "不再缴纳社会保险",
    "不缴纳社会保险",
    "不予缴纳社保",
    "无需缴纳社保",
    "社保补贴代替缴纳",
    "社保补贴替代",
    "以补贴形式代替社保",
    "waive social insurance",
    "social insurance subsidy in lieu",
]


def check_social_insurance(text: str, lang: str) -> StatuteCheck:
    """Social insurance participation is statutory; opt-out clauses are void."""
    basis = "《劳动法》第七十二条 / PRC Labor Law, Art. 72"
    rule_id = "cn_social_insurance_waiver"
    title = "社保强制参保 / Mandatory social insurance"

    for marker in _SOCIAL_WAIVER:
        if marker in text:
            return StatuteCheck(
                rule_id=rule_id,
                title=title,
                basis=basis,
                status=StatuteStatus.VIOLATION,
                detail="约定放弃或以补贴替代社保缴纳，依法无效 / The contract waives or "
                "substitutes social insurance with cash, which is void by statute.",
                quote=_excerpt(text, marker),
            )
    return StatuteCheck(
        rule_id=rule_id,
        title=title,
        basis=basis,
        status=StatuteStatus.OK,
        detail="未发现放弃或替代社保的约定 / No waiver or cash-substitution clause found.",
    )


_EMPLOYMENT_RULES = [
    check_probation_duration,
    check_probation_wage,
    check_noncompete,
    check_penalty_scope,
    check_training_penalty,
    check_overtime_pay,
    check_social_insurance,
]
_LPR_1Y_REF = 3.0  # 1-year LPR as of 2026-08 (3.0%); the statutory cap floats with it
_LOAN_RATE_CAP = _LPR_1Y_REF * 4  # 民间借贷司法保护上限：合同成立时一年期 LPR 的四倍

_LOAN_HINTS = ("借款", "借贷", "贷款", "出借", "loan", "lend")


def _annualized_rate(text: str) -> tuple[float, str] | None:
    """Parse the stated lending rate and annualize it.

    Handles the shapes private-lending contracts actually use: 年利率/年化
    X%, 月利率/月息 X% or X 分/X 厘 (1 分 = 1%/month), and 日息万分之 X.
    Returns (annual_percent, matched_text) or None when nothing parses.
    """
    m = re.search(r"(?:年利率|年化利率|年息|年化)[^。；;]{0,8}?([0-9]+(?:\.[0-9]+)?)\s*%", text)
    if m:
        return float(m.group(1)), m.group(0)
    m = re.search(r"(?:月利率|月息)[^。；;]{0,8}?([0-9]+(?:\.[0-9]+)?)\s*%", text)
    if m:
        return float(m.group(1)) * 12, m.group(0)
    m = re.search(r"月息[^。；;]{0,8}?([0-9]+(?:\.[0-9]+)?)\s*分", text)
    if m:
        return float(m.group(1)) * 12, m.group(0)
    m = re.search(r"月息[^。；;]{0,8}?([0-9]+(?:\.[0-9]+)?)\s*厘", text)
    if m:
        return float(m.group(1)) * 1.2, m.group(0)
    m = re.search(r"日息[^。；;]{0,8}?万分之\s*([0-9]+(?:\.[0-9]+)?|[零一二两三四五六七八九十]+)", text)
    if m:
        value = _cn_int(m.group(1))
        if value is None:
            try:
                value = float(m.group(1))
            except ValueError:
                return None
        return value / 10000 * 365 * 100, m.group(0)
    return None


def check_loan_interest_cap(text: str, lang: str) -> StatuteCheck:
    """Private-lending annual rate is enforceable only up to 4x the 1-year
    LPR at contract signing (SPC private-lending interpretation art. 25)."""
    basis = "最高法民间借贷司法解释第二十五条（合同成立时一年期 LPR 四倍）/ SPC private-lending interpretation, Art. 25"
    parsed = _annualized_rate(text)
    if not parsed:
        return StatuteCheck(
            rule_id="cn_loan_interest_cap",
            title="民间借贷利率上限 / Private-lending rate cap",
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="未发现可解析的利率条款 / No parseable interest-rate clause found.",
        )
    rate, needle = parsed
    cap = _LOAN_RATE_CAP
    if rate > cap:
        return StatuteCheck(
            rule_id="cn_loan_interest_cap",
            title="民间借贷利率上限 / Private-lending rate cap",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail=f"约定年化约 {rate:.2f}%，超出司法保护上限（当前一年期 LPR 3.0% 的四倍，约 {cap:.1f}%；"
            f"上限随 LPR 浮动，以签约时为准），超出部分法院不予保护 / "
            f"The stated rate annualizes to about {rate:.2f}%, above the enforceable cap "
            f"(4x the 1-year LPR, about {cap:.1f}% at the current 3.0% LPR; the cap floats "
            f"with the LPR at signing). The excess is unenforceable.",
            quote=_excerpt(text, needle),
        )
    return StatuteCheck(
        rule_id="cn_loan_interest_cap",
        title="民间借贷利率上限 / Private-lending rate cap",
        basis=basis,
        status=StatuteStatus.OK,
        detail=f"约定年化约 {rate:.2f}%，未超司法保护上限（约 {cap:.1f}%，随 LPR 浮动）/ "
        f"The stated rate annualizes to about {rate:.2f}%, within the enforceable cap "
        f"(about {cap:.1f}%, floating with the LPR).",
        quote=_excerpt(text, needle),
    )


_PREDEDUCT_BAD = re.compile(
    r"(?:预先|提前|事先)在本金中扣除|砍头息|利息.{0,6}(?:预先|提前)扣除|"
    r"(?:预先|提前)扣除.{0,6}利息"
)
_PREDEDUCT_OK = re.compile(r"利息不(?:得|会|可)?预先|不预先在本金中扣除|全额(?:支付|交付|出借)本金")


def check_loan_prededucted_interest(text: str, lang: str) -> StatuteCheck:
    """Interest must not be deducted from the principal up front; when it is,
    the principal is the amount actually delivered (Civil Code art. 670)."""
    basis = "《民法典》第六百七十条 / PRC Civil Code, Art. 670"
    ok_m = _PREDEDUCT_OK.search(text)
    if ok_m:
        return StatuteCheck(
            rule_id="cn_loan_no_prededucted_interest",
            title="禁止预扣利息 / No pre-deducted interest",
            basis=basis,
            status=StatuteStatus.OK,
            detail="合同明确利息不预扣或本金全额交付 / The contract states interest is not "
            "pre-deducted or the principal is delivered in full.",
            quote=_excerpt(text, ok_m.group(0)),
        )
    bad_m = _PREDEDUCT_BAD.search(text)
    if bad_m:
        return StatuteCheck(
            rule_id="cn_loan_no_prededucted_interest",
            title="禁止预扣利息 / No pre-deducted interest",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail="存在从本金中预扣利息的安排（砍头息）；本金应按实际出借金额认定 / "
            "Interest is deducted from the principal up front; the principal must be the amount actually delivered.",
            quote=_excerpt(text, bad_m.group(0)),
        )
    return StatuteCheck(
        rule_id="cn_loan_no_prededucted_interest",
        title="禁止预扣利息 / No pre-deducted interest",
        basis=basis,
        status=StatuteStatus.UNKNOWN,
        detail="未发现预扣或明确不预扣的表述 / No pre-deduction clause found, "
        "and no explicit no-prededuction statement either.",
    )


def check_loan_overdue_rate_cap(text: str, lang: str) -> StatuteCheck:
    """The overdue (default) interest rate is enforceable only up to the same
    4x 1-year LPR cap as the loan rate itself (SPC private-lending
    interpretation, Art. 28)."""
    basis = (
        "最高法民间借贷司法解释第二十八条（逾期利率同样以一年期 LPR 四倍为限）/ "
        "SPC private-lending interpretation, Art. 28"
    )
    parsed = _overdue_annualized_rate(text)
    if not parsed:
        return StatuteCheck(
            rule_id="cn_loan_overdue_rate_cap",
            title="逾期利率上限 / Overdue-interest rate cap",
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="未发现可解析的逾期利率条款 / No parseable overdue-rate clause found.",
        )
    rate, needle = parsed
    cap = _LOAN_RATE_CAP
    if rate > cap:
        return StatuteCheck(
            rule_id="cn_loan_overdue_rate_cap",
            title="逾期利率上限 / Overdue-interest rate cap",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail=f"逾期利率年化约 {rate:.2f}%，超出司法保护上限（约 {cap:.1f}%，随 LPR 浮动），"
            f"超出部分法院不予保护 / The overdue rate annualizes to about {rate:.2f}%, above "
            f"the enforceable cap (about {cap:.1f}%, floating with the LPR). "
            "The excess is unenforceable.",
            quote=_excerpt(text, needle),
        )
    return StatuteCheck(
        rule_id="cn_loan_overdue_rate_cap",
        title="逾期利率上限 / Overdue-interest rate cap",
        basis=basis,
        status=StatuteStatus.OK,
        detail=f"逾期利率年化约 {rate:.2f}%，未超司法保护上限（约 {cap:.1f}%，随 LPR 浮动）/ "
        f"The overdue rate annualizes to about {rate:.2f}%, within the enforceable cap "
        f"(about {cap:.1f}%, floating with the LPR).",
        quote=_excerpt(text, needle),
    )


def _overdue_annualized_rate(text: str) -> tuple[float, str] | None:
    """Parse the *overdue* rate and annualize it.

    Looks for the rate keyword carrying a 逾期/违约 marker: 逾期年利率 X%,
    逾期利息按月息 X% 计, 逾期违约金年化 X%. Returns (annual_percent,
    matched_text) or None when no overdue clause parses.
    """
    m = re.search(
        r"(?:逾期|违约)[^。；;]{0,12}?(?:年利率|年化利率|年息|年化)[^。；;]{0,8}?([0-9]+(?:\.[0-9]+)?)\s*%",
        text,
    )
    if m:
        return float(m.group(1)), m.group(0)
    m = re.search(
        r"(?:逾期|违约)[^。；;]{0,12}?(?:月利率|月息)[^。；;]{0,8}?([0-9]+(?:\.[0-9]+)?)\s*%",
        text,
    )
    if m:
        return float(m.group(1)) * 12, m.group(0)
    m = re.search(
        r"(?:年利率|年化利率|年息|年化)[^。；;]{0,12}?逾期[^。；;]{0,8}?([0-9]+(?:\.[0-9]+)?)\s*%",
        text,
    )
    if m:
        return float(m.group(1)), m.group(0)
    return None


_LOAN_RULES = [
    check_loan_interest_cap,
    check_loan_prededucted_interest,
    check_loan_overdue_rate_cap,
]

_LEASE_RULES = [check_earnest_money, check_lease_term]


# --- freelance / 承揽（委托开发、外包）rules --------------------------------

_TERMINATION_STRIP_RE = re.compile(
    r"可随时解除.{0,20}?(?:无需|无须|不需|不承担|不负).{0,10}?(?:赔偿|补偿|违约责任|责任)|"
    r"解除.{0,10}?(?:无需|无须|不需|不承担|不负).{0,10}?(?:赔偿|补偿|违约责任)"
)
_TERMINATION_COMP_OK_RE = re.compile(
    r"解除.{0,20}?(?:赔偿|补偿).{0,16}损失|赔偿.{0,16}(?:损失|费用)"
)


def check_freelance_termination_comp(text: str, lang: str) -> StatuteCheck:
    """The commissioning party may cancel mid-project, but must compensate the
    contractor's losses (Civil Code art. 787). A clause stripping that duty is
    the classic freelance trap; the duty still applies by default."""
    basis = "《民法典》第七百八十七条（定作人中途解除应赔偿承揽人损失）/ PRC Civil Code, Art. 787"
    bad_m = _TERMINATION_STRIP_RE.search(text)
    if bad_m:
        return StatuteCheck(
            rule_id="cn_freelance_termination_comp",
            title="中途解除的补偿义务 / Compensation on mid-project cancellation",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail="条款允许定作人随时解除合同且明示不承担赔偿/补偿责任；该补偿义务是法定的，"
            "即使条款照写也不能真正免除，但会显著增加争议成本，应当删改 / "
            "The clause lets the client cancel at will while disclaiming compensation; "
            "the statutory duty applies anyway, but litigating it is expensive. Strike it.",
            quote=_excerpt(text, bad_m.group(0)),
        )
    ok_m = _TERMINATION_COMP_OK_RE.search(text)
    if ok_m:
        return StatuteCheck(
            rule_id="cn_freelance_termination_comp",
            title="中途解除的补偿义务 / Compensation on mid-project cancellation",
            basis=basis,
            status=StatuteStatus.OK,
            detail="解除条款带损失赔偿/补偿安排 / The termination clause carries a compensation arrangement.",
            quote=_excerpt(text, ok_m.group(0)),
        )
    return StatuteCheck(
        rule_id="cn_freelance_termination_comp",
        title="中途解除的补偿义务 / Compensation on mid-project cancellation",
        basis=basis,
        status=StatuteStatus.UNKNOWN,
        detail="未见解除条款；未约定时定作人中途解除仍应赔偿承揽人损失（法定默认）/ "
        "No termination clause found; the statutory compensation duty applies by default.",
    )


_PAYMENT_STALL_RE = re.compile(
    r"(?:验收|验收合格)后.{0,12}?(?:支付|付款|结算)|(?:支付|付款).{0,12}?验收合格"
)
_ACCEPTANCE_DEADLINE_RE = re.compile(
    r"验收.{0,8}?(?:期限|天内|日内|个工作日|内完成)|(?:收到|交付).{0,12}?(?:天内|日内|个工作日).{0,8}?验收"
)
_PAYMENT_SCHEDULE_RE = re.compile(
    r"(?:日内|天内|个工作日|日前).{0,10}?(?:支付|付款|结算)|(?:支付|付款|结算).{0,10}?(?:日内|天内|个工作日|日前)"
)


def check_freelance_payment_schedule(text: str, lang: str) -> StatuteCheck:
    """Without an agreed payment schedule the price falls due on delivery
    (Civil Code art. 782). 'Pay after acceptance' with no acceptance deadline
    is the other classic trap: the client can stall acceptance forever."""
    basis = "《民法典》第七百八十二条（报酬支付期限，无约定则交付时支付）/ PRC Civil Code, Art. 782"
    stall_m = _PAYMENT_STALL_RE.search(text)
    if stall_m and not _ACCEPTANCE_DEADLINE_RE.search(text):
        return StatuteCheck(
            rule_id="cn_freelance_payment_schedule",
            title="报酬支付期限 / Payment schedule",
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="约定验收合格后付款但未给验收期限：定作人可借拖延验收无限期压款；"
            "法律上会按合理期限/催告处理，但应直接在合同里写死验收天数 / "
            "Payment is gated on acceptance with no acceptance deadline, so the client "
            "can stall forever; courts imply a reasonable period, but write the days in.",
            quote=_excerpt(text, stall_m.group(0)),
        )
    sched_m = _PAYMENT_SCHEDULE_RE.search(text)
    if sched_m:
        return StatuteCheck(
            rule_id="cn_freelance_payment_schedule",
            title="报酬支付期限 / Payment schedule",
            basis=basis,
            status=StatuteStatus.OK,
            detail="付款带明确期限 / The payment terms carry an explicit deadline.",
            quote=_excerpt(text, sched_m.group(0)),
        )
    return StatuteCheck(
        rule_id="cn_freelance_payment_schedule",
        title="报酬支付期限 / Payment schedule",
        basis=basis,
        status=StatuteStatus.UNKNOWN,
        detail="未见付款期限；未约定时定作人应在承揽人交付工作成果时支付（法定默认）/ "
        "No payment deadline found; payment falls due on delivery by default.",
    )


_ATTRIBUTION_WAIVER_RE = re.compile(
    r"放弃署名权|不署名|不得署名|不享有署名权|署名权归"
)
_IP_ASSIGN_RE = re.compile(
    r"(?:知识产权|著作权).{0,16}归(?:甲方|委托方|定作人)|(?:知识产权|著作权).{0,8}由(?:甲方|委托方)享有"
)
_BACKGROUND_SWEEP_RE = re.compile(
    r"(?:已有的|既有的|背景的|先前的|原有的).{0,12}(?:知识产权|成果|作品).{0,12}归(?:甲方|委托方)|"
    r"归(?:甲方|委托方).{0,16}(?:已有的|既有的|背景的|先前的).{0,12}(?:知识产权|成果|作品)"
)


def check_freelance_ip_scope(text: str, lang: str) -> StatuteCheck:
    """Commissioned-work copyright defaults to the contractor (Copyright Law
    art. 17). Attribution right (署名权) is a moral right that cannot be
    assigned or waived; background IP should be carved out explicitly."""
    basis = (
        "《著作权法》第十条（署名权等人身权不得转让）、第十七条（委托作品默认归受托人）/ "
        "PRC Copyright Law, Arts. 10 & 17"
    )
    waiver_m = _ATTRIBUTION_WAIVER_RE.search(text)
    if waiver_m:
        return StatuteCheck(
            rule_id="cn_freelance_ip_scope",
            title="署名权与知识产权归属 / Attribution and IP ownership",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail="条款要求承揽人放弃署名权或不署名：署名权是著作人身权，依法不得转让或放弃，"
            "该约定无效且不应签署 / The clause waives the attribution right, which is a "
            "moral right that cannot be assigned or waived. Unenforceable; do not sign as-is.",
            quote=_excerpt(text, waiver_m.group(0)),
        )
    sweep_m = _BACKGROUND_SWEEP_RE.search(text)
    if sweep_m:
        return StatuteCheck(
            rule_id="cn_freelance_ip_scope",
            title="署名权与知识产权归属 / Attribution and IP ownership",
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="条款把承揽人已有/背景知识产权一并划给甲方：委托作品的归属约定有效，"
            "但已有成果的概括让渡法院会从严解释，建议改为列举式并保留通用工具与技能积累 / "
            "The clause sweeps the contractor's pre-existing/background IP to the client; "
            "courts read blanket background assignments narrowly. Enumerate instead, and "
            "carve out general-purpose tools and know-how.",
            quote=_excerpt(text, sweep_m.group(0)),
        )
    assign_m = _IP_ASSIGN_RE.search(text)
    if assign_m:
        return StatuteCheck(
            rule_id="cn_freelance_ip_scope",
            title="署名权与知识产权归属 / Attribution and IP ownership",
            basis=basis,
            status=StatuteStatus.OK,
            detail="委托作品知识产权明确归甲方（合法有效）；建议另行豁免背景知识产权与通用工具 / "
            "Commissioned-work IP is explicitly assigned to the client (valid); a "
            "background-IP carve-out is still recommended.",
            quote=_excerpt(text, assign_m.group(0)),
        )
    return StatuteCheck(
        rule_id="cn_freelance_ip_scope",
        title="署名权与知识产权归属 / Attribution and IP ownership",
        basis=basis,
        status=StatuteStatus.UNKNOWN,
        detail="未见知识产权条款；未约定时委托作品著作权属于受托人（法定默认，对承揽人有利）/ "
        "No IP clause found; commissioned-work copyright belongs to the contractor by default.",
    )


_FREELANCE_RULES = [
    check_freelance_termination_comp,
    check_freelance_payment_schedule,
    check_freelance_ip_scope,
]
_AUTO_RENEW_RE = re.compile(r"自动续费|自动展期|自动续订|自动续约|自动扣费|自动扣款")
_AUTO_RENEW_BAD_RE = re.compile(
    r"(?:不可|不得|不能|无法|不支持)(?:取消|退订|解除)|不予(?:退款|退还)|概不退款|"
    r"无需(?:另行)?(?:通知|提醒)|(?:默认|视为)(?:同意|接受)?自动续费|"
    r"(?:到期(?:后)?)?自动(?:续费|续订|续约)[^。；;]{0,24}?(?:无需|不可|不得|不能|不退)"
)
_AUTO_RENEW_TIMING_RE = re.compile(
    r"(?:提前|到期前|续费日前|续费日期前|日期前)[^。；;]{0,12}?"
    r"(?:五日|5\s*日|七天|7\s*日|五个工作日|5\s*个工作日|不少于[^。；;]{0,6}?(?:日|天|个工作日))"
)
_AUTO_RENEW_NOTICE_RE = re.compile(
    r"(?:显著方式|显著)[^。；;]{0,16}?(?:提醒|通知|提示)|(?:提醒|通知|提示)[^。；;]{0,16}?(?:显著方式|显著)"
)
_AUTO_RENEW_CANCEL_RE = re.compile(r"随时取消|自主选择|取消或变更|取消或者变更|便捷取消|便捷地取消|退订|取消续费")


def check_saas_auto_renewal(text: str, lang: str) -> StatuteCheck:
    """Auto-renewal must be highlighted before charging and easy to cancel
    (Network Transaction Supervision Measures art. 18)."""
    basis = (
        "《网络交易监督管理办法》第十八条（自动展期/续费提示与便捷取消）/ "
        "Network Transaction Supervision Measures, Art. 18"
    )
    anchor = _AUTO_RENEW_RE.search(text)
    if not anchor:
        return StatuteCheck(
            rule_id="cn_saas_auto_renewal_notice",
            title="自动续费提示与取消 / Auto-renewal notice and cancellation",
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="未发现自动续费条款，无法判断 / No auto-renewal clause found.",
        )
    bad = _AUTO_RENEW_BAD_RE.search(text)
    if bad:
        return StatuteCheck(
            rule_id="cn_saas_auto_renewal_notice",
            title="自动续费提示与取消 / Auto-renewal notice and cancellation",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail="自动续费条款排除取消/退款或省略提前显著提示：应在续费日前五日以显著方式提醒，"
            "并允许消费者自主选择、随时便捷取消 / The auto-renewal clause blocks cancellation or "
            "omits prior prominent notice; notice is required five days before renewal with an easy opt-out.",
            quote=_excerpt(text, bad.group(0)),
        )
    if (
        _AUTO_RENEW_TIMING_RE.search(text)
        and _AUTO_RENEW_NOTICE_RE.search(text)
        and _AUTO_RENEW_CANCEL_RE.search(text)
    ):
        return StatuteCheck(
            rule_id="cn_saas_auto_renewal_notice",
            title="自动续费提示与取消 / Auto-renewal notice and cancellation",
            basis=basis,
            status=StatuteStatus.OK,
            detail="自动续费前有显著提示，且提供随时取消/变更选项 / Auto-renewal carries prominent prior notice "
            "and an easy cancellation/change option.",
            quote=_excerpt(text, anchor.group(0)),
        )
    return StatuteCheck(
        rule_id="cn_saas_auto_renewal_notice",
        title="自动续费提示与取消 / Auto-renewal notice and cancellation",
        basis=basis,
        status=StatuteStatus.UNKNOWN,
        detail="发现自动续费条款，但未同时写明提前五日（或更早）显著提示和随时取消/变更选项 / "
        "Auto-renewal found, but the clause does not state both advance prominent notice and a clear opt-out.",
        quote=_excerpt(text, anchor.group(0)),
    )


_CHANGE_ANCHOR_RE = re.compile(r"(?:修改|变更|调整)[^。；;]{0,24}?(?:本协议|协议|服务条款|收费标准|服务价格|服务内容)")
_CHANGE_BAD_RE = re.compile(
    r"(?:无需|无须|不需|不需要)(?:另行)?(?:通知|提醒|取得|征得)|"
    r"(?:无需|无须|不需).{0,10}?同意|(?:继续使用|继续接受).{0,10}?视为(?:同意|接受)|视为(?:接受|同意)"
)
_CHANGE_NOTICE_RE = re.compile(
    r"(?:提前|不少于)[^。；;]{0,12}?(?:日|天|个工作日|三十日|30日)[^。；;]{0,18}?(?:通知|公告)"
)
_CHANGE_EXIT_RE = re.compile(r"(?:不同意|不接受)[^。；;]{0,24}?(?:终止|解除|停止使用|退款)")


def check_saas_unilateral_change(text: str, lang: str) -> StatuteCheck:
    """Standard terms cannot let the provider rewrite the contract without
    notice and an exit (Civil Code arts. 496-497)."""
    basis = "《民法典》第四百九十六条、第四百九十七条（格式条款提示说明义务与无效情形）/ PRC Civil Code, Arts. 496-497"
    anchor = _CHANGE_ANCHOR_RE.search(text)
    if not anchor:
        return StatuteCheck(
            rule_id="cn_saas_unilateral_change",
            title="单方变更条款 / Unilateral change",
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="未发现单方变更协议或收费标准的条款 / No unilateral change clause found.",
        )
    bad = _CHANGE_BAD_RE.search(text)
    if bad:
        return StatuteCheck(
            rule_id="cn_saas_unilateral_change",
            title="单方变更条款 / Unilateral change",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail="变更协议或收费标准无需通知/同意，或以继续使用视为同意：属于排除用户主要权利的格式条款，"
            "应提前通知并允许用户拒绝后终止 / Changing terms or fees without notice/consent, or deeming "
            "continued use as acceptance, is an unfair standard term; give advance notice and an exit.",
            quote=_excerpt(text, bad.group(0)),
        )
    if _CHANGE_NOTICE_RE.search(text) and _CHANGE_EXIT_RE.search(text):
        return StatuteCheck(
            rule_id="cn_saas_unilateral_change",
            title="单方变更条款 / Unilateral change",
            basis=basis,
            status=StatuteStatus.OK,
            detail="变更条款要求提前通知，并允许不同意者终止 / Changes require advance notice and an exit "
            "for users who do not agree.",
            quote=_excerpt(text, anchor.group(0)),
        )
    return StatuteCheck(
        rule_id="cn_saas_unilateral_change",
        title="单方变更条款 / Unilateral change",
        basis=basis,
        status=StatuteStatus.UNKNOWN,
        detail="发现变更条款，但未同时写明提前通知和用户终止/退款选择 / Change clause found, but its advance "
        "notice and user exit are incomplete.",
        quote=_excerpt(text, anchor.group(0)),
    )


_LIABILITY_ANCHOR_RE = re.compile(r"免责|不承担[^。；;]{0,12}?(?:任何)?(?:责任|赔偿)|概不负责|免除[^。；;]{0,12}?责任")
_LIABILITY_BROAD_RE = re.compile(
    r"(?:无论(?:何种|任何)原因|在任何情况下|在任何情形下)[^。；;]{0,32}?(?:不承担|概不负责|免除|不负责)|"
    r"不承担任何(?:直接|间接|法律|赔偿)?(?:责任|损失|赔偿)|概不负责|全部(?:损失|责任)[^。；;]{0,12}?不承担"
)
_LIABILITY_CARVEOUT_RE = re.compile(
    r"(?:故意|重大过失)[^。；;]{0,24}?(?:承担|赔偿|负责)|"
    r"人身损害[^。；;]{0,16}?(?:承担|赔偿|负责)|"
    r"(?:承担|赔偿|负责)[^。；;]{0,16}?(?:故意|重大过失|人身损害)"
)


def check_saas_liability_disclaimer(text: str, lang: str) -> StatuteCheck:
    """Exculpatory clauses cannot cover personal injury or intentional/grossly
    negligent property loss (Civil Code art. 506)."""
    basis = "《民法典》第五百零六条（人身损害及故意/重大过失财产损失的免责条款无效）/ PRC Civil Code, Art. 506"
    anchor = _LIABILITY_ANCHOR_RE.search(text)
    if not anchor:
        return StatuteCheck(
            rule_id="cn_saas_liability_disclaimer",
            title="责任限制与免责 / Liability disclaimer",
            basis=basis,
            status=StatuteStatus.UNKNOWN,
            detail="未发现免责或责任限制条款 / No liability disclaimer clause found.",
        )
    broad = _LIABILITY_BROAD_RE.search(text)
    if broad:
        return StatuteCheck(
            rule_id="cn_saas_liability_disclaimer",
            title="责任限制与免责 / Liability disclaimer",
            basis=basis,
            status=StatuteStatus.VIOLATION,
            detail="概括免除全部责任：造成人身损害或因故意/重大过失造成财产损失的免责条款依法无效 / "
            "A blanket disclaimer cannot exclude personal injury or property loss caused intentionally "
            "or by gross negligence.",
            quote=_excerpt(text, broad.group(0)),
        )
    if _LIABILITY_CARVEOUT_RE.search(text):
        return StatuteCheck(
            rule_id="cn_saas_liability_disclaimer",
            title="责任限制与免责 / Liability disclaimer",
            basis=basis,
            status=StatuteStatus.OK,
            detail="责任限制保留了人身损害与故意/重大过失的法定责任边界 / The liability limit keeps "
            "liability for personal injury and intentional/gross negligence.",
            quote=_excerpt(text, anchor.group(0)),
        )
    return StatuteCheck(
        rule_id="cn_saas_liability_disclaimer",
        title="责任限制与免责 / Liability disclaimer",
        basis=basis,
        status=StatuteStatus.UNKNOWN,
        detail="发现免责表述，但未写明故意/重大过失或人身损害的例外，无法确认责任边界 / Disclaimer "
        "found, but its carve-out for intent/gross negligence or personal injury is not stated.",
        quote=_excerpt(text, anchor.group(0)),
    )


_SAAS_RULES = [
    check_saas_auto_renewal,
    check_saas_unilateral_change,
    check_saas_liability_disclaimer,
]


_CA_LEASE_RULES = us_ca.RULES

_EMPLOYMENT_HINTS = ("劳动", "聘用", "雇佣", "employ", "probation", "试用期")
_LEASE_HINTS = ("租赁", "出租", "承租", "lease", "rent", "tenan")
_FREELANCE_HINTS = ("承揽", "委托开发", "外包", "freelance", "居间服务")
_SAAS_HINTS = ("saas", "软件服务", "会员服务", "订阅服务", "服务条款", "自动续费", "云端服务")

# Anchors strong enough to pin a contract to California: governing law, a
# statute citation, or a California mailing address for the premises.
_CA_ANCHORS = [
    r"state of california",
    r"california civil code",
    r"laws of (?:the state of )?california",
    r"governed by[^.]{0,60}california",
    r",\s*ca\s+9\d{4}(?:-\d{4})?\b",
]


def detect_jurisdiction(text: str) -> str:
    """Anchor the contract to "cn", "us-ca", or "unknown".

    Only clear anchors count: a Chinese-language contract is PRC territory,
    and a California governing-law clause or premises address pins us-ca.
    Anything else stays unknown rather than getting guessed at.
    """
    effective = rule_text(text)
    if re.search(r"[\u4e00-\u9fff]", effective):
        return "cn"
    for pattern in _CA_ANCHORS:
        if re.search(pattern, effective, re.IGNORECASE):
            return "us-ca"
    return "unknown"


def _jurisdiction_unknown_check() -> StatuteCheck:
    return StatuteCheck(
        rule_id="jurisdiction_detection",
        title="Statute-check jurisdiction / 法条核查法域",
        basis="Jurisdiction auto-detection",
        status=StatuteStatus.UNKNOWN,
        detail="文本没有明确的法域锚点，只运行了主题匹配到的中国法规则；用 --jurisdiction cn 或 "
        "us-ca 可显式指定 / No clear jurisdiction anchor found, so only the topic-matched PRC "
        "rules ran. Pass --jurisdiction cn or us-ca to choose a jurisdiction explicitly.",
    )


def known_rule_ids() -> tuple[str, ...]:
    """Return every statute rule ID known to the deterministic checklist."""
    ids: list[str] = []
    for group in (
        _EMPLOYMENT_RULES,
        _LEASE_RULES,
        _LOAN_RULES,
        _FREELANCE_RULES,
        _SAAS_RULES,
        _CA_LEASE_RULES,
    ):
        for rule in group:
            rule_id = rule("", "en").rule_id
            if rule_id not in ids:
                ids.append(rule_id)
    return tuple(ids)


def run_checklist(
    contract_text: str,
    contract_type: str = "unknown",
    lang: str = "zh",
    jurisdiction: str = "auto",
    only_rules: frozenset[str] | None = None,
) -> list[StatuteCheck]:
    """Evaluate every applicable statute rule against the contract text.

    When the type is known, only that type's rules run. When it is not,
    rules self-select by topic hints in the text, so an unclassified
    employment contract still gets its probation checked.

    ``jurisdiction`` is "auto", "cn", or "us-ca". Auto anchors from the
    text; when nothing anchors it, only the topic-matched PRC rules run
    and the uncertainty is reported as its own unknown check instead of
    silently picking a legal system. ``only_rules`` keeps just the named
    rule IDs after the normal applicability selection.
    """
    effective_text = rule_text(contract_text)
    resolved = detect_jurisdiction(effective_text) if jurisdiction == "auto" else jurisdiction
    if resolved not in ("cn", "us-ca"):
        resolved = "unknown"
    text_l = effective_text.lower()
    employment = contract_type == "employment" or (
        contract_type == "unknown" and any(h in text_l or h in effective_text for h in _EMPLOYMENT_HINTS)
    )
    lease = contract_type == "lease" or (
        contract_type == "unknown" and any(h in text_l or h in effective_text for h in _LEASE_HINTS)
    )
    loan = contract_type == "loan" or (
        contract_type == "unknown" and any(h in text_l or h in effective_text for h in _LOAN_HINTS)
    )
    freelance = contract_type == "freelance" or (
        contract_type == "unknown" and any(h in text_l or h in effective_text for h in _FREELANCE_HINTS)
    )
    saas = contract_type in ("saas_tos", "saas") or (
        contract_type == "unknown" and any(h in text_l or h in effective_text for h in _SAAS_HINTS)
    )
    checks: list[StatuteCheck] = []
    if resolved in ("cn", "unknown"):
        if employment:
            checks.extend(rule(effective_text, lang) for rule in _EMPLOYMENT_RULES)
        if lease:
            checks.extend(rule(effective_text, lang) for rule in _LEASE_RULES)
        if loan:
            checks.extend(rule(effective_text, lang) for rule in _LOAN_RULES)
        if freelance:
            checks.extend(rule(effective_text, lang) for rule in _FREELANCE_RULES)
        if saas:
            checks.extend(rule(effective_text, lang) for rule in _SAAS_RULES)
    elif lease:
        checks.extend(rule(effective_text, lang) for rule in _CA_LEASE_RULES)
    if jurisdiction == "auto" and resolved == "unknown":
        checks.append(_jurisdiction_unknown_check())
    if only_rules is not None:
        checks = [check for check in checks if check.rule_id in only_rules]
    return checks
