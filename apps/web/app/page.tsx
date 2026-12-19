import { redirect } from "next/navigation";

/** 첫 화면은 공고 검색입니다 (prototype과 같게) */
export default function HomePage() {
  redirect("/search");
}
