# 시연 공고 분석 캐시

시연 중 분석 대기(1~3분)와, 회차마다 조금씩 달라지는 추출 결과를 피하려고 **확인을 마친 분석 1건**을 파일로 둡니다 (PLAN D9 "시연 공고 분석 캐시", E2E E3).

| 파일 | 공고 | 분석 |
|---|---|---|
| `bizinfo_PBLN_000000000128437.json` | [경북] 경주시 청년 新골든 창업특구 6차년도 2차 추가모집 (마감 2026-12-31) | `analysis-v1.4`, 12/20. `eval/gold/PBLN_000000000128437.md`와 대조해 고른 회차 (특구 조건 포함, 경고는 포스터 스캔본 `file_failed`만) |

## 넣기

`apps/api`에서, 넣을 환경의 `SUPABASE_URL`·`SUPABASE_SERVICE_ROLE_KEY`(`.env`)로:

```bash
.venv/Scripts/python -m analysis.snapshot load ../../supabase/demo/bizinfo_PBLN_000000000128437.json
```

Mac·Linux는 `.venv/Scripts/` 대신 `.venv/bin/`입니다 (아래 다시 만들기도 같음).

- **중간에 실패하면 같은 명령을 다시 실행하면 됩니다.** 첨부를 먼저 고치고 분석을 나중에 넣으므로, 실패하면 첨부만 바뀐 채 남을 수 있지만 다시 넣으면 같은 결과로 맞춰집니다.

- **공고가 먼저 있어야 합니다.** 로컬은 `pnpm supabase db reset`(seed.sql), 운영은 수집으로 들어옵니다.
- 공고·첨부는 숫자 id가 아니라 `source_id`와 첨부 `(kind, seq)`·이름으로 찾습니다. 분석 안의 첨부 id(근거 `file_id`, `source_file_ids`, `template_ref`, 경고 `file_ids`)는 그 환경의 id로 바꿔 넣습니다.
- `analyzed_hash`를 공고의 `content_hash`로 넣어 화면에 '분석 완료(최신)'로 보입니다. 다시 수집해도 공고가 그대로면 `unchanged`라 최신으로 남습니다.
- **기업마당이 공고를 고치면** `content_hash`가 바뀌어 넣기를 거부합니다. 그때는 그 환경에서 다시 분석하고, 결과를 확인한 뒤 아래로 다시 내보냅니다.
- 같은 파일을 여러 번 넣어도 결과는 같습니다 (공고당 분석 1행을 덮어씀).

## 다시 만들기

```bash
.venv/Scripts/python -m analysis.snapshot export bizinfo PBLN_000000000128437   # → supabase/demo/
```

- 저장소에 커밋되는 파일이라 원문·분석의 전화번호·이메일은 fixtures와 같이 `[전화]`·`[이메일]`로 가립니다 (줄 수는 그대로라 근거 줄 번호가 맞음).
- 압축 파일에서 나온 첨부가 있는 공고는 아직 내보낼 수 없습니다.
