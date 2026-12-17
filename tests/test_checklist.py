"""Tests for the deterministic statute checklist."""

from __future__ import annotations

from contractguard.checklist import run_checklist
from contractguard.models import AnalysisResult, ContractType, StatuteStatus


def _checks(text: str, contract_type: str = "employment", lang: str = "zh"):
    return {c.rule_id: c for c in run_checklist(text, contract_type, lang)}


def _result_with_checks(text: str) -> AnalysisResult:
    result = AnalysisResult(
        contract_type=ContractType.EMPLOYMENT,
        summary="s",
        fairness_score=50,
        fairness_grade="C",
    )
    result.statute_checks = run_checklist(text, "employment", "zh")
    return result


# ---------------------------------------------------------------------------
# Probation duration cap (LCL art. 19)
# ---------------------------------------------------------------------------


def test_probation_over_cap_is_violation():
    text = "劳动合同期限三年，试用期八个月，月工资一万元。"
    check = _checks(text)["cn_probation_duration_cap"]
    assert check.status == StatuteStatus.VIOLATION
    assert "6" in check.detail


def test_probation_within_cap_is_ok():
    text = "劳动合同期限三年，试用期六个月，月工资一万元。"
    check = _checks(text)["cn_probation_duration_cap"]
    assert check.status == StatuteStatus.OK


def test_probation_on_short_term_is_violation():
    text = "本合同期限二个月，试用期一个月。"
    check = _checks(text)["cn_probation_duration_cap"]
    assert check.status == StatuteStatus.VIOLATION
    assert "不得约定试用期" in check.detail


def test_probation_unknown_when_no_clause():
    text = "劳动合同期限三年，月工资一万元。"
    check = _checks(text)["cn_probation_duration_cap"]
    assert check.status == StatuteStatus.UNKNOWN


def test_probation_not_misread_as_term():
    # 试用期六个月 must not be parsed as the contract term.
    text = "劳动合同期限三年，试用期六个月。"
    check = _checks(text)["cn_probation_duration_cap"]
    assert check.status == StatuteStatus.OK


# ---------------------------------------------------------------------------
# Probation wage floor (LCL art. 20)
# ---------------------------------------------------------------------------


def test_probation_wage_below_floor_is_violation():
    check = _checks("试用期六个月，试用期工资为转正工资的 60%。")["cn_probation_wage_floor"]
    assert check.status == StatuteStatus.VIOLATION
    assert "60%" in check.detail


def test_probation_wage_at_floor_is_ok():
    check = _checks("试用期六个月，试用期工资为转正工资的 80%。")["cn_probation_wage_floor"]
    assert check.status == StatuteStatus.OK


# ---------------------------------------------------------------------------
# Non-compete (LCL art. 23/24)
# ---------------------------------------------------------------------------


def test_noncompete_over_two_years_is_violation():
    check = _checks("竞业限制期限为三年，公司每月支付经济补偿 3000 元。")[
        "cn_noncompete_term_and_compensation"
    ]
    assert check.status == StatuteStatus.VIOLATION


def test_noncompete_without_compensation_is_violation():
    check = _checks("离职后一年内不得从事同行业工作，竞业限制期内应遵守保密义务。")[
        "cn_noncompete_term_and_compensation"
    ]
    assert check.status == StatuteStatus.VIOLATION
    assert "经济补偿" in check.detail or "compensation" in check.detail


def test_noncompete_compliant_is_ok():
    check = _checks("竞业限制期限一年，公司每月给予经济补偿 5000 元。")[
        "cn_noncompete_term_and_compensation"
    ]
    assert check.status == StatuteStatus.OK


# ---------------------------------------------------------------------------
# Penalty scope (LCL art. 22/23/25)
# ---------------------------------------------------------------------------


def test_penalty_untied_clause_is_violation():
    text = "劳动者提前离职的，应向公司支付违约金五万元。"
    check = _checks(text)["cn_penalty_scope_limit"]
    assert check.status == StatuteStatus.VIOLATION
    assert "五万元" in check.quote or "无效" in check.detail


def test_penalty_tied_to_training_is_ok():
    text = "公司提供专项培训，服务期三年；提前离职的，按未履行部分支付培训违约金。"
    check = _checks(text)["cn_penalty_scope_limit"]
    assert check.status == StatuteStatus.OK


def test_penalty_unknown_when_absent():
    check = _checks("劳动合同期限三年，月工资一万元。")["cn_penalty_scope_limit"]
    assert check.status == StatuteStatus.UNKNOWN


# ---------------------------------------------------------------------------
# Training penalty cap (LCL art. 22)
# ---------------------------------------------------------------------------


def test_training_penalty_over_cost_is_violation():
    text = "公司为本岗位提供专项技术培训，培训费用共计 20000 元。服务期三年；提前离职的，应支付培训违约金 5 万元。"
    check = _checks(text)["cn_training_penalty_cap"]
    assert check.status == StatuteStatus.VIOLATION
    assert "50,000" in check.detail and "20,000" in check.detail


def test_training_penalty_within_cost_is_ok():
    text = "公司提供专项培训，培训费用为 5 万元。服务期两年；提前离职的，按约定支付违约金 30000 元。"
    check = _checks(text)["cn_training_penalty_cap"]
    assert check.status == StatuteStatus.OK


def test_training_penalty_unknown_without_cost():
    text = "公司提供专项培训，服务期两年；提前离职的，应支付违约金 3 万元。"
    check = _checks(text)["cn_training_penalty_cap"]
    assert check.status == StatuteStatus.UNKNOWN
    assert "培训费用" in check.detail


def test_training_penalty_unknown_when_absent():
    check = _checks("劳动合同期限三年，月工资一万元。")["cn_training_penalty_cap"]
    assert check.status == StatuteStatus.UNKNOWN


# ---------------------------------------------------------------------------
# Earnest money cap (Civil Code art. 586)
# ---------------------------------------------------------------------------


def test_earnest_money_over_cap_is_violation():
    text = "合同总金额 100000 元，承租方支付定金 30000 元。"
    check = _checks(text, "lease")["cn_earnest_money_cap"]
    assert check.status == StatuteStatus.VIOLATION


def test_earnest_money_within_cap_is_ok():
    text = "合同总金额 100000 元，承租方支付定金 10000 元。"
    check = _checks(text, "lease")["cn_earnest_money_cap"]
    assert check.status == StatuteStatus.OK


def test_earnest_money_derives_total_from_monthly_rent():
    text = "租赁期限一年，月租金 5000 元，定金 20000 元。"
    check = _checks(text, "lease")["cn_earnest_money_cap"]
    assert check.status == StatuteStatus.VIOLATION  # 20000 > 5000*12*0.2 = 12000


# ---------------------------------------------------------------------------
# Lease term cap (Civil Code art. 705)
# ---------------------------------------------------------------------------


def test_lease_term_over_20_years_is_violation():
    check = _checks("租赁期限二十五年，月租金 3000 元。", "lease")["cn_lease_term_cap"]
    assert check.status == StatuteStatus.VIOLATION


def test_lease_term_within_cap_is_ok():
    check = _checks("租赁期限五年，月租金 3000 元。", "lease")["cn_lease_term_cap"]
    assert check.status == StatuteStatus.OK


# ---------------------------------------------------------------------------
# Type self-selection and report plumbing
# ---------------------------------------------------------------------------


def test_unknown_type_self_selects_by_topic():
    checks = run_checklist("劳动合同期限三年，试用期八个月。", "unknown", "zh")
    rule_ids = {c.rule_id for c in checks}
    assert "cn_probation_duration_cap" in rule_ids
    assert "cn_lease_term_cap" not in rule_ids


def test_checks_flow_into_markdown_and_html():
    from contractguard.html import generate_html_report
    from contractguard.report import generate_markdown_report

    result = _result_with_checks("劳动合同期限三年，试用期八个月。")
    md = generate_markdown_report(result)
    html = generate_html_report(result)
    assert "## Statute Checks" in md
    assert "试用期上限" in md
    assert "Statute Checks" in html
    assert "VIOLATION" in html


# ---------------------------------------------------------------------------
# Overtime pay floor (Labor Law art. 44)
# ---------------------------------------------------------------------------


def test_overtime_flat_rate_is_violation():
    text = "加班工资按正常工资的100%计发，不再另行支付其他补贴。"
    check = _checks(text)["cn_overtime_pay_floor"]
    assert check.status == StatuteStatus.VIOLATION
    assert "150%" in check.detail


def test_overtime_below_holiday_floor_is_violation():
    text = "法定节假日安排加班的，按正常工资的200%支付加班费。"
    check = _checks(text)["cn_overtime_pay_floor"]
    assert check.status == StatuteStatus.VIOLATION
    assert "300%" in check.detail


def test_overtime_weekday_at_floor_is_ok():
    text = "工作日延时加班的，按不低于正常工资的150%支付加班工资。"
    check = _checks(text)["cn_overtime_pay_floor"]
    assert check.status == StatuteStatus.OK


def test_overtime_rest_day_above_floor_is_ok():
    text = "休息日安排加班又不能补休的，按正常工资的200%支付报酬。"
    check = _checks(text)["cn_overtime_pay_floor"]
    assert check.status == StatuteStatus.OK


def test_overtime_waiver_is_violation():
    text = "员工自愿放弃加班费，公司无需支付任何形式的加班补偿。"
    check = _checks(text)["cn_overtime_pay_floor"]
    assert check.status == StatuteStatus.VIOLATION


def test_overtime_bundled_salary_is_unknown_not_ok():
    text = "双方确认月工资已包含加班工资，具体工作时长由公司安排。"
    check = _checks(text)["cn_overtime_pay_floor"]
    assert check.status == StatuteStatus.UNKNOWN


def test_overtime_no_clause_is_unknown():
    text = "劳动合同期限三年，月工资一万元，试用期六个月。"
    check = _checks(text)["cn_overtime_pay_floor"]
    assert check.status == StatuteStatus.UNKNOWN


# ---------------------------------------------------------------------------
# Social insurance opt-out is void (Labor Law art. 72)
# ---------------------------------------------------------------------------


def test_social_waiver_clause_is_violation():
    text = "乙方自愿放弃缴纳社会保险，甲方不再为其缴纳，双方互不追究。"
    check = _checks(text)["cn_social_insurance_waiver"]
    assert check.status == StatuteStatus.VIOLATION
    assert "无效" in check.detail


def test_social_cash_substitute_is_violation():
    text = "甲方每月随工资支付社保补贴 800 元，以补贴形式代替社保，乙方认可。"
    check = _checks(text)["cn_social_insurance_waiver"]
    assert check.status == StatuteStatus.VIOLATION


def test_social_no_waiver_is_ok():
    text = "甲乙双方签订劳动合同，期限三年，月工资一万元，甲方依法为乙方缴纳社会保险。"
    check = _checks(text)["cn_social_insurance_waiver"]
    assert check.status == StatuteStatus.OK


def test_social_check_present_in_result():
    result = _result_with_checks("乙方自愿放弃社保。")
    assert any(c.rule_id == "cn_social_insurance_waiver" for c in result.statute_checks)


# ---------------------------------------------------------------------------
# Private-lending rate cap (SPC interpretation art. 25) and Civil Code 670
# ---------------------------------------------------------------------------


def _loan_checks(text: str):
    return {c.rule_id: c for c in run_checklist(text, "loan", "zh")}


def test_loan_annual_rate_over_cap_is_violation():
    check = _loan_checks("借款本金 100000 元，年利率 24%。")["cn_loan_interest_cap"]
    assert check.status == StatuteStatus.VIOLATION


def test_loan_annual_rate_within_cap_is_ok():
    check = _loan_checks("借款本金 100000 元，年利率 10%。")["cn_loan_interest_cap"]
    assert check.status == StatuteStatus.OK


def test_loan_monthly_fen_over_cap_is_violation():
    # 月息 2 分 = 2%/month = 24%/year, over the ~12% cap
    check = _loan_checks("借款本金 50000 元，月息 2 分。")["cn_loan_interest_cap"]
    assert check.status == StatuteStatus.VIOLATION


def test_loan_daily_rate_over_cap_is_violation():
    # 日息万分之五 = 0.05%/day = 18.25%/year
    check = _loan_checks("借款 30000 元，日息万分之五。")["cn_loan_interest_cap"]
    assert check.status == StatuteStatus.VIOLATION


def test_loan_daily_rate_within_cap_is_ok():
    # 日息万分之二 = 0.02%/day = 7.3%/year
    check = _loan_checks("借款 30000 元，日息万分之二。")["cn_loan_interest_cap"]
    assert check.status == StatuteStatus.OK


def test_loan_no_rate_clause_is_unknown():
    check = _loan_checks("甲方出借 10000 元给乙方，借期六个月。")["cn_loan_interest_cap"]
    assert check.status == StatuteStatus.UNKNOWN


def test_loan_prededucted_interest_is_violation():
    check = _loan_checks("借款 100000 元，利息预先在本金中扣除，实际交付 90000 元。")[
        "cn_loan_no_prededucted_interest"
    ]
    assert check.status == StatuteStatus.VIOLATION


def test_loan_explicit_no_prededuction_is_ok():
    check = _loan_checks("借款 100000 元，利息不预先在本金中扣除，全额支付本金。")[
        "cn_loan_no_prededucted_interest"
    ]
    assert check.status == StatuteStatus.OK


def test_loan_silent_on_prededuction_is_unknown():
    check = _loan_checks("借款 100000 元，年利率 10%，借期一年。")[
        "cn_loan_no_prededucted_interest"
    ]
    assert check.status == StatuteStatus.UNKNOWN


def test_loan_rules_do_not_fire_on_employment_text():
    checks = run_checklist("试用期六个月，试用期工资为转正后工资的 70%。", "employment", "zh")
    assert "cn_loan_interest_cap" not in {c.rule_id for c in checks}


def test_loan_overdue_annual_rate_over_cap_is_violation():
    check = _loan_checks("借款 100000 元，年利率 10%，逾期年利率 36%。")[
        "cn_loan_overdue_rate_cap"
    ]
    assert check.status == StatuteStatus.VIOLATION


def test_loan_overdue_rate_within_cap_is_ok():
    check = _loan_checks("借款 100000 元，年利率 10%，逾期年利率 8%。")[
        "cn_loan_overdue_rate_cap"
    ]
    assert check.status == StatuteStatus.OK


def test_loan_overdue_monthly_rate_is_annualized():
    # 逾期月息 1.5% = 18%/year, over the ~12% cap
    check = _loan_checks("借款 50000 元，逾期利息按月息 1.5% 计收。")[
        "cn_loan_overdue_rate_cap"
    ]
    assert check.status == StatuteStatus.VIOLATION


def test_loan_overdue_rule_reads_the_overdue_clause_not_the_loan_rate():
    # loan rate is fine; the overdue clause is what must be judged
    checks = _loan_checks("借款 100000 元，年利率 10%，逾期年利率 30%。")
    assert checks["cn_loan_interest_cap"].status == StatuteStatus.OK
    assert checks["cn_loan_overdue_rate_cap"].status == StatuteStatus.VIOLATION


def test_loan_no_overdue_clause_is_unknown():
    check = _loan_checks("借款 100000 元，年利率 10%，借期一年。")[
        "cn_loan_overdue_rate_cap"
    ]
    assert check.status == StatuteStatus.UNKNOWN


def test_noncompete_severance_compensation_does_not_count():
    # LCL 46/47 severance wording in a separate sentence must not satisfy the
    # non-compete compensation requirement — it used to report OK.
    text = "竞业限制期限两年，乙方离职后不得入职同行业竞争企业。合同解除时，甲方应当向乙方支付经济补偿。"
    check = _checks(text)["cn_noncompete_term_and_compensation"]
    assert check.status == StatuteStatus.VIOLATION


def test_noncompete_split_compensation_sentence_still_counts():
    text = "竞业限制期限为两年。甲方应按月支付竞业补偿金 3000 元。"
    check = _checks(text)["cn_noncompete_term_and_compensation"]
    assert check.status == StatuteStatus.OK


def test_earnest_money_wan_format_over_cap_is_violation():
    text = "合同总金额 10 万元，承租方支付定金 5 万元。"
    check = _checks(text, "lease")["cn_earnest_money_cap"]
    assert check.status == StatuteStatus.VIOLATION
    assert "50,000" in check.detail


def test_earnest_money_wan_format_within_cap_is_ok():
    text = "合同总金额 10 万元，承租方支付定金 1.5 万元。"
    check = _checks(text, "lease")["cn_earnest_money_cap"]
    assert check.status == StatuteStatus.OK


def test_earnest_money_wan_rent_total_derivation():
    text = "月租金 1.2 万元，租赁期限一年，承租方支付定金 4 万元。"
    check = _checks(text, "lease")["cn_earnest_money_cap"]
    # 12000*12 = 144000, 20% cap 28800 < 40000
    assert check.status == StatuteStatus.VIOLATION


def _freelance_checks(text: str):
    return {c.rule_id: c for c in run_checklist(text, "freelance", "zh")}


def test_freelance_stripped_termination_comp_is_violation():
    check = _freelance_checks("甲方可随时解除本合同，且无需承担任何赔偿责任。")[
        "cn_freelance_termination_comp"
    ]
    assert check.status == StatuteStatus.VIOLATION


def test_freelance_termination_with_comp_is_ok():
    check = _freelance_checks("甲方中途解除本合同的，应赔偿乙方因此遭受的实际损失。")[
        "cn_freelance_termination_comp"
    ]
    assert check.status == StatuteStatus.OK


def test_freelance_silent_termination_is_unknown_with_default():
    check = _freelance_checks("乙方应按期完成开发工作并交付成果。")[
        "cn_freelance_termination_comp"
    ]
    assert check.status == StatuteStatus.UNKNOWN
    assert "默认" in check.detail


def test_freelance_payment_stall_without_deadline_is_flagged():
    check = _freelance_checks("甲方于项目验收合格后向乙方支付全部报酬。")[
        "cn_freelance_payment_schedule"
    ]
    assert check.status == StatuteStatus.UNKNOWN
    assert "拖延验收" in check.detail or "合理期限" in check.detail


def test_freelance_payment_stall_with_acceptance_deadline_is_ok():
    text = "甲方于项目验收合格后十五个工作日内支付报酬。甲方应在收到交付物后十个工作日内完成验收。"
    check = _freelance_checks(text)["cn_freelance_payment_schedule"]
    assert check.status == StatuteStatus.OK


def test_freelance_no_payment_schedule_is_unknown_with_default():
    check = _freelance_checks("本项目报酬共计人民币壹拾贰万元整。")[
        "cn_freelance_payment_schedule"
    ]
    assert check.status == StatuteStatus.UNKNOWN
    assert "交付" in check.detail


def test_freelance_attribution_waiver_is_violation():
    check = _freelance_checks("本项目全部成果归甲方所有，乙方承诺不署名、不主张署名权。")[
        "cn_freelance_ip_scope"
    ]
    assert check.status == StatuteStatus.VIOLATION


def test_freelance_background_ip_sweep_is_flagged():
    check = _freelance_checks("本项目成果（含乙方既有的组件与背景知识产权）均归甲方所有。")[
        "cn_freelance_ip_scope"
    ]
    assert check.status == StatuteStatus.UNKNOWN
    assert "背景" in check.detail or "从严" in check.detail


def test_freelance_clean_assignment_is_ok():
    check = _freelance_checks("本项目新开发成果的知识产权归甲方所有。")[
        "cn_freelance_ip_scope"
    ]
    assert check.status == StatuteStatus.OK


def test_freelance_silent_ip_is_unknown_with_creator_default():
    check = _freelance_checks("乙方按需求说明书完成系统开发。")["cn_freelance_ip_scope"]
    assert check.status == StatuteStatus.UNKNOWN
    assert "受托人" in check.detail


def test_freelance_rules_do_not_fire_on_loan_text():
    checks = run_checklist("借款 100000 元，年利率 10%。", "loan", "zh")
    assert "cn_freelance_termination_comp" not in {c.rule_id for c in checks}


# ---------------------------------------------------------------------------
# SaaS terms: auto-renewal, unilateral change, liability disclaimer
# ---------------------------------------------------------------------------


def test_saas_auto_renewal_violation_when_cancel_blocked():
    text = "订阅到期后自动续费，无需另行通知，且不支持取消，费用概不退款。"
    check = _checks(text, "saas_tos")["cn_saas_auto_renewal_notice"]
    assert check.status == StatuteStatus.VIOLATION
    assert "取消" in check.detail


def test_saas_auto_renewal_ok_with_notice_and_cancel():
    text = "自动续费日期前五日以显著方式提醒用户，用户可自主选择并随时取消自动续费。"
    check = _checks(text, "saas_tos")["cn_saas_auto_renewal_notice"]
    assert check.status == StatuteStatus.OK


def test_saas_auto_renewal_unknown_when_clause_incomplete():
    text = "本服务到期后自动续费。"
    check = _checks(text, "saas_tos")["cn_saas_auto_renewal_notice"]
    assert check.status == StatuteStatus.UNKNOWN


def test_saas_auto_renewal_prominent_notice_without_advance_days_is_unknown():
    text = "自动续费将显著提醒用户，用户可随时取消自动续费。"
    check = _checks(text, "saas_tos")["cn_saas_auto_renewal_notice"]
    assert check.status == StatuteStatus.UNKNOWN


def test_saas_unilateral_change_violation_without_notice():
    text = "平台有权随时单方面变更本协议及收费标准，无需通知用户，用户继续使用即视为同意。"
    check = _checks(text, "saas_tos")["cn_saas_unilateral_change"]
    assert check.status == StatuteStatus.VIOLATION
    assert "格式条款" in check.detail


def test_saas_unilateral_change_ok_with_notice_and_exit():
    text = "平台变更本协议应提前三十日通知用户；用户不同意的，有权终止服务并申请退款。"
    check = _checks(text, "saas_tos")["cn_saas_unilateral_change"]
    assert check.status == StatuteStatus.OK


def test_saas_unilateral_change_unknown_without_clause():
    check = _checks("本服务提供在线库存管理功能。", "saas_tos")["cn_saas_unilateral_change"]
    assert check.status == StatuteStatus.UNKNOWN


def test_saas_liability_blanket_disclaimer_is_violation():
    text = "无论何种原因，平台对服务中断、数据丢失概不负责，且不承担任何责任。"
    check = _checks(text, "saas_tos")["cn_saas_liability_disclaimer"]
    assert check.status == StatuteStatus.VIOLATION
    assert "人身损害" in check.detail


def test_saas_liability_ok_with_statutory_carveout():
    text = "因不可抗力导致服务中断，平台不承担赔偿责任；但平台因故意或重大过失造成用户财产损失的，应依法承担赔偿责任。"
    check = _checks(text, "saas_tos")["cn_saas_liability_disclaimer"]
    assert check.status == StatuteStatus.OK


def test_saas_liability_unknown_without_carveout():
    text = "平台对因第三方原因导致的服务中断不承担赔偿责任。"
    check = _checks(text, "saas_tos")["cn_saas_liability_disclaimer"]
    assert check.status == StatuteStatus.UNKNOWN


def test_saas_liability_user_intent_carveout_is_not_provider_carveout():
    text = "平台不承担赔偿责任；因用户故意造成的损失除外。"
    check = _checks(text, "saas_tos")["cn_saas_liability_disclaimer"]
    assert check.status == StatuteStatus.UNKNOWN


def test_saas_rules_also_self_select_for_unknown_type():
    text = "会员服务到期后自动续费，无需另行通知，且不支持取消。"
    check = _checks(text, "unknown")["cn_saas_auto_renewal_notice"]
    assert check.status == StatuteStatus.VIOLATION
