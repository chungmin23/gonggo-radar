"use client";

import { useEffect, useRef, type ReactNode } from "react";

let firstRender = true;

/** 화면 제목. 첫 로드가 아닌 화면 전환 때 제목으로 포커스를 옮깁니다. */
export function PageHeader({ title, lead }: { title: string; lead?: ReactNode }) {
  const ref = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (firstRender) firstRender = false;
    else ref.current?.focus();
  }, []);
  return (
    <div className="head">
      <h1 ref={ref} tabIndex={-1}>
        {title}
      </h1>
      {lead && <p className="lead">{lead}</p>}
    </div>
  );
}
