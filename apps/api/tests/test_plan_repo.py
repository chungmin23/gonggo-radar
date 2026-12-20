"""실제 저장소 클래스가 PlanStore·PlanRepo 메서드를 모두 갖는지.

테스트는 가짜 저장소를 써서, 실제 클래스에서 메서드가 빠져도 놓치기 쉽다.
"""

import inspect

import pytest

from plans.repo import PlanRepo, PlanStore, SupabasePlanRepo, SupabasePlanStore


def _methods(protocol) -> list[str]:
    return [n for n, v in vars(protocol).items() if inspect.isfunction(v) and not n.startswith("_")]


@pytest.mark.parametrize(
    ("impl", "protocol"), [(SupabasePlanStore, PlanStore), (SupabasePlanRepo, PlanRepo)]
)
def test_supabase_classes_implement_protocol(impl, protocol):
    missing = [n for n in _methods(protocol) if not callable(getattr(impl, n, None))]
    assert missing == []
