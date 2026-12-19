import type { Metadata } from "next";
import { CompanyList } from "./CompanyList";

export const metadata: Metadata = { title: "기업" };

export default function CompaniesPage() {
  return <CompanyList />;
}
