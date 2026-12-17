import type { Metadata } from "next";
import { Suspense } from "react";
import { Loading } from "@/components/ui";
import { PlanSetup } from "./PlanSetup";

export const metadata: Metadata = { title: "사업계획서 준비" };

/** /plans/new?announcement_id=…&company_id=… (자격 판정 화면의 "사업계획서 생성"에서 들어옴) */
export default function PlanSetupPage() {
  return (
    <Suspense fallback={<Loading />}>
      <PlanSetup />
    </Suspense>
  );
}
