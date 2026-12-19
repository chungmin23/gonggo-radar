import type { Metadata } from "next";
import { EmptyState, PageHeader } from "@/components/ui";
import { CompanyShell } from "./CompanyList";

export const metadata: Metadata = { title: "기업 관리" };

export default function CompaniesPage() {
  return (
    <CompanyShell
      selected={null}
      head={<PageHeader title="기업 관리" lead="자격 판정과 사업계획서는 여기 입력한 정보만 사용합니다. 비워 둔 칸은 “모름”으로 저장되고, 판정에서는 판단 불가가 됩니다." />}
    >
      <EmptyState title="왼쪽에서 기업을 고르세요">샘플 기업을 고쳐 저장하면 내 사본이 만들어집니다. 새 기업은 기업명만 있으면 저장할 수 있습니다.</EmptyState>
    </CompanyShell>
  );
}
