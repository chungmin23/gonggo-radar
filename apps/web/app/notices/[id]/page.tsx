import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { NoticeDetail } from "./NoticeDetail";

export const metadata: Metadata = { title: "공고 상세" };

export default async function NoticePage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  if (!/^\d+$/.test(id)) notFound();
  return <NoticeDetail id={Number(id)} />;
}
