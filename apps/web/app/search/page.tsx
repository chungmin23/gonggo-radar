import type { Metadata } from "next";
import { Suspense } from "react";
import { Loading } from "@/components/ui";
import { NoticeList } from "./NoticeList";

export const metadata: Metadata = { title: "공고 검색" };

/** /search?region=…&category=…&source=…&closed=1&page=… (필터·페이지는 주소에 둡니다) */
export default function SearchPage() {
  return (
    <Suspense fallback={<Loading />}>
      <NoticeList />
    </Suspense>
  );
}
