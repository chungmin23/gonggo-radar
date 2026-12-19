import type { Metadata } from "next";
import { CompanyGrid } from "./CompanyList";

export const metadata: Metadata = { title: "기업 관리" };

export default function CompaniesPage() {
  return <CompanyGrid />;
}
