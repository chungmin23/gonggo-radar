import type { Metadata } from "next";
import { CompanyForm } from "../CompanyForm";

export const metadata: Metadata = { title: "새 기업 추가" };

export default function NewCompanyPage() {
  return <CompanyForm id={null} />;
}
