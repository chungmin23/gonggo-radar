"""소유 확인: 남의 것·없는 것은 404로 숨기고, 샘플(owner_id null)은 읽기만 허용."""

from types import SimpleNamespace
from uuid import uuid4

import pytest

from auth.deps import CurrentUser
from auth.ownership import get_owned_company, get_owned_plan, get_readable_company
from shared.errors import ApiError

ME = CurrentUser(id=uuid4(), is_anonymous=True)
OTHER = str(uuid4())


class FakeQuery:
    def __init__(self, rows):
        self.rows = rows
        self.row_id = None

    def select(self, _cols):
        return self

    def eq(self, _col, value):
        self.row_id = value
        return self

    def limit(self, _n):
        return self

    def execute(self):
        return SimpleNamespace(data=[r for r in self.rows if r["id"] == self.row_id])


class FakeDB:
    def __init__(self, tables):
        self.tables = tables

    def table(self, name):
        return FakeQuery(self.tables.get(name, []))


DB = FakeDB(
    {
        "company_profiles": [
            {"id": 1, "owner_id": None, "name": "A사"},
            {"id": 2, "owner_id": str(ME.id), "name": "내 기업"},
            {"id": 3, "owner_id": OTHER, "name": "남의 기업"},
        ],
        "business_plans": [
            {"id": 10, "owner_id": str(ME.id)},
            {"id": 11, "owner_id": OTHER},
        ],
    }
)


def _assert_404(fn, *args):
    with pytest.raises(ApiError) as e:
        fn(DB, ME, *args)
    assert e.value.status_code == 404 and e.value.code == "NOT_FOUND"


def test_readable_company():
    assert get_readable_company(DB, ME, 1)["name"] == "A사"
    assert get_readable_company(DB, ME, 2)["name"] == "내 기업"
    _assert_404(get_readable_company, 3)
    _assert_404(get_readable_company, 999)


def test_owned_company_excludes_sample():
    assert get_owned_company(DB, ME, 2)["id"] == 2
    _assert_404(get_owned_company, 1)
    _assert_404(get_owned_company, 3)


def test_owned_plan():
    assert get_owned_plan(DB, ME, 10)["id"] == 10
    _assert_404(get_owned_plan, 11)
    _assert_404(get_owned_plan, 999)
