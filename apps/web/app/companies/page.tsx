import type { Metadata } from "next";
import { EmptyState, PageHeader } from "@/components/ui";

export const metadata: Metadata = { title: "기업" };

export default function CompaniesPage() {
  return (
    <>
      <PageHeader title="기업" />
      <EmptyState title="아직 준비 중인 화면입니다">기업 정보 화면은 곧 이곳에 들어옵니다.</EmptyState>
    </>
  );
}
