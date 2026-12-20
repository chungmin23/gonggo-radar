"""계획서 테스트용 가짜 LLM. purpose별로 준비한 응답을 차례로 돌려주고 호출을 기록한다."""

from collections import defaultdict

from plans.rubric import RUBRIC_POINTS
from schemas.plans import EvaluateOut, OfficialGradeOut, RubricGradeOut, WriteOut


class FakeLLM:
    def __init__(self, responses: dict[str, list] | None = None, default=None):
        self.responses = defaultdict(list, {k: list(v) for k, v in (responses or {}).items()})
        self.default = default or {}
        self.calls: list[dict] = []

    async def chat_structured(self, *, purpose, model, messages, response_model, ctx=None, **kw):
        self.calls.append({"purpose": purpose, "model": model, "messages": messages, "kw": kw})
        queue = self.responses[purpose]
        if queue:
            item = queue.pop(0)
        else:
            item = self.default[purpose]
        resp = item(messages) if callable(item) else item
        if isinstance(resp, Exception):
            raise resp
        return resp

    def count(self, purpose: str) -> int:
        return sum(1 for c in self.calls if c["purpose"] == purpose)


def current_section(messages) -> str:
    """작성·개선 요청에서 지금 쓰는 섹션 부분만 (목차에는 모든 섹션 제목이 있으므로)."""
    return messages[1]["content"].split("## 섹션\n", 1)[1]


def write(text: str, needs_info=()) -> WriteOut:
    return WriteOut(text=text, needs_info=list(needs_info))


def evaluation(quote: str, grades: dict[str, int] | None = None, official=()) -> EvaluateOut:
    grades = {**dict.fromkeys(RUBRIC_POINTS, 4), **(grades or {})}
    return EvaluateOut(
        official=[
            OfficialGradeOut(criterion_id=cid, grade=g, quote=quote, reason="r")
            for cid, g in official
        ],
        rubric=[
            RubricGradeOut(item=k, grade=g, quote=quote, reason="r", suggestion=f"{k} 보완")
            for k, g in grades.items()
        ],
        needs_info=[],
    )
