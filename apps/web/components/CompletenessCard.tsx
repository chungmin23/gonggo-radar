"use client";

import { useEffect, useState } from "react";
import { useSelectedCompany } from "@/components/CompanyContext";
import { ButtonLink, Card, Loading } from "@/components/ui";
import { getCompany, profileCompleteness } from "@/lib/companies";
import s from "./CompletenessCard.module.css";

type Company = NonNullable<Awaited<ReturnType<typeof getCompany>>>;

/** 고른 기업의 정보 완성도 (리디자인 검색 화면 오른쪽). 빠진 정보를 채우면 판단 불가가 다시 판정됩니다. */
export function CompletenessCard() {
  const { selected } = useSelectedCompany();
  const [company, setCompany] = useState<Company | null>(null);
  const [failed, setFailed] = useState<number | null>(null);

  useEffect(() => {
    if (!selected) return;
    let cancelled = false;
    getCompany(selected.id)
      .then((c) => !cancelled && setCompany(c))
      .catch(() => !cancelled && setFailed(selected.id));
    return () => {
      cancelled = true;
    };
  }, [selected]);

  if (!selected) return null;
  // 다른 기업으로 바꾼 직후에는 이전 기업 값을 보이지 않습니다
  const c = company?.id === selected.id ? company : null;
  const done = c ? profileCompleteness(c) : null;

  return (
    <Card>
      <span className="note">{selected.name} 프로필 완성도</span>
      {failed === selected.id ? (
        <p className="note">기업 정보를 불러오지 못했습니다.</p>
      ) : !done ? (
        <Loading />
      ) : (
        <>
          <p className={s.big}>
            {done.percent}%{" "}
            <span>
              {done.filled} / {done.total} 항목
            </span>
          </p>
          <div className={s.bar} role="progressbar" aria-valuenow={done.percent} aria-valuemin={0} aria-valuemax={100} aria-label="정보 완성도">
            <span style={{ width: `${done.percent}%` }} />
          </div>
          <p className={s.text}>
            {done.missing.length ? (
              <>
                {done.missing.slice(0, 2).join(" · ")}
                {done.missing.length > 2 ? ` 등 ${done.missing.length}개` : ""}를 채우면 <strong>판단 불가</strong> 공고가 바로 다시 판정돼요.
              </>
            ) : (
              "판정에 쓰는 정보를 모두 채웠어요."
            )}
          </p>
        </>
      )}
      <ButtonLink className={s.soft} href={`/companies/${selected.id}`}>
        {done?.missing.length ? "빠진 정보 채우기" : "기업 정보 수정"}
      </ButtonLink>
    </Card>
  );
}
