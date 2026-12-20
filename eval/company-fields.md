# 기업 입력 칸 정리 (12/19 21시 회의 안건)

- 읽은 곳: `supabase/migrations/20261216000900_company_profiles.sql`, `supabase/seed.sql`(A사·B사), `apps/web/lib/companies.ts`, `apps/api/schemas/analysis_v1.py`(`RuleField`·`CustomKey`), `schemas/eligibility.py`, `schemas/plans.py`, DATA_MODEL 3-9·6-7·6-8
- "판정에서 쓰는 곳"은 조건 형식(`Rule.field`·`custom_key`)과, main에 머지된 판정 엔진(`apps/api/eligibility/compare.py`·`derive.py`·`engine.py`·`remedy.py`)이 실제로 읽는 칸을 대조해 적었습니다 (12/19 merge 후 확인, 표와 일치).
- 빈 값 = null(모름). `false`·`0`을 기본값으로 넣지 않는 것이 규칙입니다.

## 1. 지금 있는 칸

| 칸 | 타입 | 필수 | A사 예시 값 (seed) | 판정에서 쓰는 곳 |
|---|---|---|---|---|
| `name` | text | ✅ (유일한 필수) | `A사` | — (표시용) |
| `is_pre_founder` | boolean | | `true` | `field=is_pre_founder` |
| `founded_at` | date | | null (등록 전) | `field=business_age_years` (기준일로 업력 계산) |
| `founder_birth` | date | | `1997-03-10` | `field=founder_age` (기준일로 나이 계산) |
| `business_status` | text: operating/suspended/closed | | null | `field=business_status` |
| `is_registered` | boolean | | `false` | ❗ 미리보기 요청(`eligibility/router.py`)으로 받기만 하고 비교에는 안 씀 (대응하는 `RuleField` 없음, `is_pre_founder`와 겹침) |
| `region` | text (시도 1개) | | `경기` | `field=region` |
| `annual_revenue` | bigint (원) | | `0` | `field=annual_revenue` |
| `employee_count` | int (명) | | `1` | `field=employee_count` |
| `industry_ksic` | text `A`~`U` | | `J` | `field=industry` (KSIC 대분류) |
| `industry_text` | text | | `소프트웨어 개발` | 판정에 안 씀 (계획서용) |
| `extra_fields` | jsonb (정해진 키) | | `{}` (체납 여부 모름) | `field=custom` + `custom_key` 8개: `business_type`, `tax_delinquent`, `participation_restricted`, `prior_support`, `certifications`, `founder_gender`, `is_restart`, `ip_count` |
| `planned_changes` | jsonb `[{field,value,by}]` | | `[{"field":"region","value":"서울","by":"2027-02-28"}]` | 보완 가능 판정 (`ConditionRemediation.plan`) |
| `answers` | jsonb | | `{}` | `custom_key=null` 조건의 사용자 답 (공고·조건별) |
| `plan_info` | jsonb | | `{"item_name": …, "target_customer": …, "solution": …, "budget_total": 50000000}` (12/20 표준 키로 변경) | 판정에 안 씀 (계획서용) |

B사 참고: `founded_at=2017-06-01`, `region=서울`, 매출 85억, 직원 40, `industry_ksic=C`, `extra_fields={"business_type":"corporation","tax_delinquent":false}`.

## 2. 판정에 필요한데 빠진 것 같은 칸 (❗ 회의에서 정할 것)

실제 공고 200건(12/19 fixtures)과 이번 주 공고 분석에서 자주 본 조건 기준입니다.

| 빠진 것 | 실제 공고 예 | 지금 처리 | 제안 |
|---|---|---|---|
| ❗ **기업 규모** (중소·중견·소상공인) | "「중소기업기본법」 제3조에 따른 중소기업" (KCA 기술마켓), "중소ㆍ중견기업" (사업재편) | 칸 없음 → custom 정성 | ✅ 12/20 `company_size` 컬럼으로 추가 (`micro`/`small`/`medium`/`midsize`/`large`) |
| ❗ **시군구 단위 소재지** | "의정부시 소재 기업", "서울 서남권(강서·양천…)" | `region`이 시도까지라 판단 불가 | ✅ 12/20 `region_sigungu`·`founder_region`·`founder_sigungu` 컬럼으로 추가 |
| ❗ **본사·지사·연구소 구분** | "의정부시 본사 이전 또는 지사, 연구소" | 없음 | 소재지 종류(본사/지사/연구소)를 함께 받기 |
| **고용보험 피보험자 수** | "평균 고용보험 피보험자 수가 5인" (청년일자리도약) | `employee_count` 하나로 대신 | 상시근로자와 피보험자를 구분할지 결정 |
| **매출 기준연도** | "'25년 연 매출액 … 미만" (소상공인 바우처) | `annual_revenue` 연도 없음 | `annual_revenue_year` 추가 |
| **기업부설연구소·전담부서** | R&D 공고 다수 | `certifications`에 넣을 수 있는지 불명 | `certifications` 허용 값에 `rnd_lab`/`rnd_dept` 명시 |
| **신산업 분야 여부** | "업력 7년 이내(신산업 분야의 경우 10년 이내)" | 업력 조건이 분야에 따라 바뀜 | 조건 쪽(OR 그룹)으로 풀지, 기업 칸으로 둘지 |
| **대표자 수·공동대표** | 대표자 나이 조건이 공동대표일 때 모호 | `founder_birth` 1명 | 일단 대표 1명 기준으로 정하고 문서에 적기 |

## 3. 칸끼리 어긋난 곳 (버그 후보)

- ✅ (12/20 해결: seed 키를 `item_name`·`target_customer`·`solution`으로 변경) **seed의 `plan_info` 키가 표준 키와 다릅니다.** seed는 `item`·`customers`·`features`, `PlanInfo`·DATA_MODEL 3-9 표준 키는 `item_name`·`target_customer`·`solution`…. `PlanInfo`가 `extra="allow"`라 에러는 안 나지만, 계획서 쪽은 A사 아이템명을 "없음"으로 볼 수 있습니다. → seed 키를 표준 키로 바꾸는 것 제안 (B 담당 확인).
- `is_registered`는 칸은 있는데 대응하는 `RuleField`가 없습니다. "사업자등록 전인 자" 조건을 `is_pre_founder`로만 볼지 정해야 합니다.
- `business_type`(개인/법인)은 공고에 매우 자주 나오는데 `extra_fields` 안에 있어 화면에서 덜 보입니다. 기본 칸으로 올릴지 결정.
