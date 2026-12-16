import type { Metadata } from "next";
import { EmptyState, PageHeader } from "@/components/ui";

export const metadata: Metadata = { title: "공고 검색" };

export default function SearchPage() {
  return (
    <>
      <PageHeader title="공고 검색" />
      <EmptyState title="아직 준비 중인 화면입니다">검색 화면은 곧 이곳에 들어옵니다.</EmptyState>
    </>
  );
}
