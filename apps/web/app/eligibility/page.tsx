import type { Metadata } from "next";
import { Suspense } from "react";
import { Loading } from "@/components/ui";
import { EligibilityView } from "./EligibilityView";

export const metadata: Metadata = { title: "자격 판정" };

/** /eligibility?announcement_id=…&company_id=… (공고 상세·분석 결과의 "자격 판정"에서 들어옴) */
export default function EligibilityPage() {
  return (
    <Suspense fallback={<Loading />}>
      <EligibilityView />
    </Suspense>
  );
}
