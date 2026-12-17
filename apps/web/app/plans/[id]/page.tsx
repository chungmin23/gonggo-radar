import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { PlanWork } from "./PlanWork";

export const metadata: Metadata = { title: "사업계획서 평가·개선" };

export default async function PlanWorkPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^\d+$/.test(id)) notFound();
  return <PlanWork planId={Number(id)} />;
}
