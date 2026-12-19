import { ButtonLink, EmptyState, PageHeader } from "@/components/ui";
import { RecentNotices } from "./RecentNotices";

export default function HomePage() {
  return (
    <>
      <PageHeader title="공고 레이더" lead="정부지원사업 공고를 질문으로 찾고, 자격을 확인하고, 사업계획서 초안을 만듭니다." />
      <EmptyState
        title="공고 검색부터 시작해 보세요"
        actions={
          <ButtonLink href="/search" variant="primary">
            공고 검색
          </ButtonLink>
        }
      >
        찾고 싶은 지원사업을 문장으로 입력하면 맞는 공고를 보여 줍니다.
      </EmptyState>
      <RecentNotices />
    </>
  );
}
