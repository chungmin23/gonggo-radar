// PRD 부록 "상태 용어" — API 값 → 화면 용어와 배지 색

export type Tone = "ok" | "fix" | "unk" | "no" | "gray" | "acc";

const t = <K extends string>(m: Record<K, readonly [string, Tone]>) => m;

export const STATUS = {
  /** 자격 판정 4단계 (API_SPEC 8-1 overall·status) */
  eligibility: t({
    met: ["충족", "ok"],
    remediable: ["보완 가능", "fix"],
    unknown: ["판단 불가", "unk"],
    unmet: ["극복 불가", "no"],
  }),
  /** 사전 확인(참고) — 판정 4단계와 섞지 않음 (API_SPEC 4-1 precheck) */
  precheck: t({
    ok: ["맞음", "ok"],
    check: ["확인 필요", "fix"],
    no: ["맞지 않음", "no"],
  }),
  /** 공고 분석 상태 (API_SPEC 5-2 state) */
  analysis: t({
    none: ["분석 전", "gray"],
    queued: ["분석 중", "acc"],
    running: ["분석 중", "acc"],
    done: ["분석 완료", "ok"],
    failed: ["분석 실패", "no"],
    stale: ["공고 수정됨", "fix"],
    unsupported: ["AI 분석 미지원", "gray"],
  }),
  /** 추출 칸 상태 (DATA_MODEL 6-3) */
  extraction: t({
    found: ["확인됨", "ok"],
    not_found: ["못 찾음", "fix"],
    not_applicable: ["해당 없음", "gray"],
    unavailable: ["확인 불가", "fix"],
  }),
  /** 계획서 상태 (business_plans.status, 없으면 none) */
  plan: t({
    none: ["작성 전", "gray"],
    queued: ["생성 중", "acc"],
    running: ["생성 중", "acc"],
    done: ["작성 완료", "ok"],
    failed: ["생성 실패", "no"],
  }),
  /** 계획서 섹션 버전 (plan_section_versions.source) */
  sectionVersion: t({
    generated: ["처음 작성", "gray"],
    improved: ["AI 개선", "acc"],
    user_edit: ["직접 수정", "gray"],
  }),
} as const;

export type StatusKind = keyof typeof STATUS;
export type StatusValue<K extends StatusKind> = keyof (typeof STATUS)[K] & string;

export function statusOf<K extends StatusKind>(kind: K, value: StatusValue<K>): { label: string; tone: Tone } {
  const [label, tone] = (STATUS[kind] as Record<string, readonly [string, Tone]>)[value];
  return { label, tone };
}
