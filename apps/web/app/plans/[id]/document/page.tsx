import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { PlanDocument } from "./PlanDocument";

export const metadata: Metadata = { title: "사업계획서 문서 보기" };

export default async function PlanDocumentPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^\d+$/.test(id)) notFound();
  return <PlanDocument planId={Number(id)} />;
}
