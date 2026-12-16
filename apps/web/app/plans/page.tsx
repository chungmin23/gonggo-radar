import type { Metadata } from "next";
import { EmptyState, PageHeader } from "@/components/ui";

export const metadata: Metadata = { title: "계획서" };

export default function PlansPage() {
  return (
    <>
      <PageHeader title="계획서" />
      <EmptyState title="아직 준비 중인 화면입니다">사업계획서 목록은 곧 이곳에 들어옵니다.</EmptyState>
    </>
  );
}
