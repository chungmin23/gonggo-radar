import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { AnalysisView } from "./AnalysisView";

export const metadata: Metadata = { title: "공고 분석 결과" };

export default async function AnalysisPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^\d+$/.test(id)) notFound();
  return <AnalysisView id={Number(id)} />;
}
