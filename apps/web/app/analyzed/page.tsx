import type { Metadata } from "next";
import { Suspense } from "react";
import { Loading } from "@/components/ui";
import { AnalyzedList } from "./AnalyzedList";

export const metadata: Metadata = { title: "분석된 공고" };

/** /analyzed?group=can&q=…&page=… (거르기·찾기·페이지는 주소에 둡니다) */
export default function AnalyzedPage() {
  return (
    <Suspense fallback={<Loading />}>
      <AnalyzedList />
    </Suspense>
  );
}
