"""기본 양식 PSST (FR-PLN-13): 창업 분야 공고가 양식을 주지 않을 때 쓴다.

예비·초기창업패키지 서식의 일반 구성을 따른다. 공식 배점이 없으므로 official_criteria는 비우고
루브릭으로만 평가한다. 블라인드 여부는 공고마다 달라 기본 양식에서는 검사하지 않는다.
"""

from schemas.analysis_v1 import BudgetRule, RequiredInput, TemplateSection


def _input(key: str, label: str) -> RequiredInput:
    return RequiredInput(key=key, label=label, scope="profile")


PSST: list[TemplateSection] = [
    TemplateSection(
        key="s1",
        title="창업 아이템 개요",
        guidance="아이템 이름, 한 줄 소개, 핵심 기능, 목표 고객을 요약",
        max_chars=800,
        required_inputs=[
            _input("item_name", "창업 아이템명"),
            _input("item_summary", "아이템 한 줄 소개"),
        ],
    ),
    TemplateSection(
        key="s2",
        title="문제 인식 (Problem)",
        guidance="목표 고객이 겪는 문제와 현재 대안의 한계, 이 아이템이 필요한 이유",
        max_chars=1500,
        required_inputs=[
            _input("target_customer", "목표 고객"),
            _input("problem", "고객이 겪는 문제"),
        ],
    ),
    TemplateSection(
        key="s3",
        title="실현 가능성 (Solution)",
        guidance="해결 방법과 개발·사업화 일정, 사업비 집행 계획 (항목별 금액은 표로)",
        max_chars=2000,
        budget=BudgetRule(total_key="budget_total"),
        required_inputs=[
            _input("solution", "해결 방법과 핵심 기능"),
            _input("budget_total", "총 사업비"),
            _input("budget", "사업비 항목별 금액"),
        ],
    ),
    TemplateSection(
        key="s4",
        title="성장 전략 (Scale-up)",
        guidance="수익 모델, 목표 시장 진입·확장 전략, 자금 조달 계획",
        max_chars=1500,
        required_inputs=[_input("business_model", "수익 모델")],
    ),
    TemplateSection(
        key="s5",
        title="팀 구성 (Team)",
        guidance="대표자와 팀원의 역량, 협약 기간 내 채용 계획",
        max_chars=1000,
        required_inputs=[_input("founder_career", "대표자 주요 경력")],
    ),
]
