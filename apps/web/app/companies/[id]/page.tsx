import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { CompanyForm } from "../CompanyForm";

export const metadata: Metadata = { title: "기업 정보" };

export default async function CompanyPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^\d+$/.test(id)) notFound();
  return <CompanyForm id={Number(id)} />;
}
