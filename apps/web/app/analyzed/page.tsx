import type { Metadata } from "next";
import { AnalyzedList } from "./AnalyzedList";

export const metadata: Metadata = { title: "분석된 공고" };

export default function AnalyzedPage() {
  return <AnalyzedList />;
}
