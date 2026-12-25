"""시연·화면 확인용 가짜 LLM (PLAN_DEMO_LLM=true). OpenAI를 부르지 않고 비용이 들지 않는다.

- 생성: 섹션 제목과 허용 사실(아이템명·사업비)로 짧은 초안. 허용 사실에 없는 숫자는 쓰지 않는다.
- 평가: 첫 초안은 구체성 등급 2로 매겨 개선 1회가 일어나게 하고, 개선본은 모두 4.
- 성장 전략 섹션에는 '추가 정보 필요' 질문을 하나 낸다.
운영에서는 켜지 않는다. llm_calls도 남기지 않는다.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

from plans.rubric import RUBRIC_POINTS
from schemas.plans import EvaluateOut, NeedsInfoOut, OfficialGradeOut, RubricGradeOut, WriteOut

IMPROVED_MARK = "대상 고객과 일정, 확인 방법을 구체적으로 보완했다."


def _block(text: str, heading: str) -> str:
    """'## 제목\\n…' 블록의 본문 (다음 '## ' 전까지)."""
    after = text.split(f"## {heading}\n", 1)[1]
    return after.split("\n\n## ", 1)[0]


class DemoLLM:
    def __init__(self, delay: float = 0.6):
        self.delay = delay  # 진행 단계가 화면에 보이도록

    async def chat_structured(
        self, *, purpose: str, messages: list[dict[str, str]], **_: Any
    ) -> Any:
        await asyncio.sleep(self.delay)
        user = messages[1]["content"]
        if purpose == "plan_evaluate":
            return self._evaluate(user)
        spec = json.loads(_block(user, "섹션"))
        facts = json.loads(_block(user, "허용 사실"))
        return self._write(spec, facts, improve=purpose == "plan_improve")

    def _write(self, spec: dict[str, Any], facts: dict[str, Any], improve: bool) -> WriteOut:
        info = facts.get("plan_info") or {}
        item = info.get("item_name") or "본 아이템"
        title = spec["title"]
        lines = [f"본 기업은 {item}을 바탕으로 '{title}' 항목을 다음과 같이 계획한다."]
        if info.get("target_customer"):
            lines.append(f"목표 고객은 {info['target_customer']}이다.")
        if improve:
            lines.append(IMPROVED_MARK)
        if spec.get("budget") and isinstance(info.get("budget"), list):
            lines.append("| 항목 | 금액 |\n|---|---|")
            lines += [f"| {b['item']} | {b['amount']:,}원 |" for b in info["budget"]]
            lines.append(f"| 합계 | {sum(b['amount'] for b in info['budget']):,}원 |")
        needs = []
        # 시장 규모는 입력이 없으면 개선해도 계속 없으므로 개선본도 같은 질문을 낸다
        # (질문은 섹션의 최신 버전 기준)
        if "성장" in title:
            needs.append(
                NeedsInfoOut(
                    key="target_market_evidence",
                    label="목표 시장 규모와 출처",
                    reason="성장 전략에 시장 규모 수치가 필요하지만 입력된 정보에 없음",
                )
            )
        return WriteOut(text="\n".join(lines), needs_info=needs)

    def _evaluate(self, user: str) -> EvaluateOut:
        body = user.split("## 섹션 본문\n", 1)[1]
        quote = body.splitlines()[0]
        improved = IMPROVED_MARK in body
        grade = 4 if improved else 3
        official_text = _block(user, "공식 평가 기준")
        criteria = json.loads(official_text) if official_text.startswith("[") else []
        return EvaluateOut(
            official=[
                OfficialGradeOut(
                    criterion_id=c["criterion_id"], grade=grade, quote=quote, reason="시연용 평가"
                )
                for c in criteria
            ],
            rubric=[
                RubricGradeOut(
                    item=item,
                    grade=(2 if item == "specificity" and not improved else grade),
                    quote=quote,
                    reason="시연용 평가",
                    suggestion="대상 고객·일정·확인 방법을 구체적으로 쓰세요",
                )
                for item in RUBRIC_POINTS
            ],
            needs_info=[],
        )
