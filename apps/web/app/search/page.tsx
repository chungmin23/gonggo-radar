import type { Metadata } from "next";
import { NoticeList } from "./NoticeList";

export const metadata: Metadata = { title: "공고 목록" };

export default function SearchPage() {
  return <NoticeList />;
}
