import type { Metadata } from "next";
import Link from "next/link";
import s from "./landing.module.css";

export const metadata: Metadata = { title: { absolute: "공고 레이더 · 우리 회사가 낼 수 있는 지원사업만, 근거와 함께" } };

const STEPS = [
  ["공고 찾기", "키워드로 찾거나, 찾는 지원사업을 문장으로 적어 보세요. 지역·분야·출처 필터와 마감 임박순 정렬을 함께 쓸 수 있어요."],
  ["AI 분석", "AI가 공고문과 첨부파일을 읽고 자격·제외 조건, 지원 내용, 평가 기준, 계획서 양식, 제출 서류를 정리해요. 한 건에 약 1~2분 걸려요."],
  ["자격 판정 · 계획서", "기업 정보와 조건을 하나씩 비교해 판정하고, 신청할 공고는 그 양식에 맞춘 사업계획서 초안까지 만들어요."],
] as const;

const FEATURES = [
  ["search", "흩어진 공고를 한 번에", "기업마당과 K-Startup 공고를 한 목록에서 보고, 마감이 가까운 순서로 정리해요. 마감일 없는 공고는 뒤로 보내요."],
  ["doc", "원문 근거가 붙은 판정", "조건마다 공고문의 해당 문장과 위치를 함께 보여 줘요. 가장 나쁜 조건을 기준으로 공고 전체 결과를 정해요."],
  ["home", "한 번 입력한 기업 정보는 계속", "판정에 필요한 정보를 한 번 저장하면 다른 공고에서도 다시 묻지 않아요. 비워 둔 칸은 ‘모름’으로 두고 판단 불가로 표시해요."],
  ["pen", "양식에 맞춘 사업계획서 초안", "공고의 지정 양식, 작성 지침, 분야별 기본 양식 순서로 양식을 정하고, 빠진 정보만 물어본 뒤 약 3분 만에 초안을 만들어요."],
] as const;

const VERDICTS = [
  ["ok", "충족", "기업 정보가 조건을 만족해요."],
  ["fix", "보완 가능", "신청 전에 준비하면 맞출 수 있어요."],
  ["unk", "판단 불가", "정보가 부족해요. 채우면 다시 판정해요."],
  ["no", "극복 불가", "바꿀 수 없는 조건이 맞지 않아요."],
] as const;

const FAQ = [
  [
    "판정 결과를 그대로 믿어도 되나요?",
    "참고용이에요. 고정 항목은 코드로 비교하지만, 사업장 소재지처럼 해석이 필요한 조건은 AI 의견과 함께 ‘판단 불가’로 두고 수행기관 확인을 권해요.",
  ],
  ["회원가입이 필요한가요?", "아니요. 처음 들어오면 이 브라우저에 익명 계정이 만들어져요. 다른 브라우저나 시크릿 창에서는 새 사용자가 돼요."],
  ["K-Startup 공고는 왜 분석이 안 되나요?", "K-Startup은 첨부파일을 제공하지 않아 AI가 읽을 공고문이 없어요. 기업마당에 같은 공고가 있으면 그 첨부로 분석해요."],
  ["공고 정보의 출처는 어디인가요?", "기업마당(공공누리 제3유형 · 출처 표시, 변경 금지)과 K-Startup 공개 API예요. 원문은 각 기관 사이트 링크로 제공해요."],
] as const;

/** 랜딩 — "공고 레이더"를 누르면 오는 첫 화면 (리디자인 1~2쪽). 앱 헤더 대신 자체 헤더를 씁니다. */
export default function LandingPage() {
  return (
    <div className={s.page}>
      <header className={s.top}>
        <div className={`wrap ${s.topRow}`}>
          <Link className={s.brand} href="/">
            <Logo />
            공고 레이더
          </Link>
          <nav className={s.nav} aria-label="소개">
            <a href="#how">작동 방식</a>
            <a href="#features">기능</a>
            <a href="#faq">자주 묻는 질문</a>
          </nav>
          <Link className={s.topCta} href="/search">
            공고 검색 시작
          </Link>
        </div>
      </header>

      <section className={s.hero}>
        <div className={`wrap ${s.heroRow}`}>
          <div className={s.heroText}>
            <span className={s.eyebrow}>기업마당 · K-Startup 지원사업을 한 곳에서</span>
            <h1>
              우리 회사가 낼 수 있는
              <br />
              지원사업만, 근거와 함께
            </h1>
            <p className={s.heroLead}>
              공고레이더는 흩어진 정부 지원사업 공고를 모으고, AI가 첨부파일까지 읽어 자격 조건을 정리합니다. 기업 정보를 넣으면 공고마다 신청 가능 여부를
              원문 근거와 함께 보여 드려요.
            </p>
            <div className={s.ctaRow}>
              <Link className={s.primary} href="/search">
                무료로 공고 찾기
              </Link>
              <a className={s.secondary} href="#how">
                어떻게 작동하나요?
              </a>
            </div>
            <p className={s.fine}>로그인 없이 바로 쓸 수 있어요. 입력한 기업 정보는 이 브라우저의 익명 계정에만 저장됩니다.</p>
          </div>
          {/* 화면 예시 (그림). 실제 데이터가 아닙니다 */}
          <div className={s.preview} aria-hidden="true">
            <div className={s.previewNotice}>
              <span className={s.dBox}>
                <small>마감</small>D-3
              </span>
              <div>
                <span className={s.previewSrc}>
                  <b>기업마당</b> · 창업·사업화 · 경남
                </span>
                <strong>산청군 2027년 청년창업농 맞춤형 지원사업</strong>
              </div>
              <span className={`${s.pill} ${s.unk}`}>판단 불가</span>
            </div>
            <div className={s.previewVerdict}>
              <span className={s.previewLabel}>A사 기준 자격 판정</span>
              <div className={s.previewTiles}>
                {(
                  [
                    ["ok", "3", "충족"],
                    ["fix", "0", "보완 가능"],
                    ["unk", "10", "판단 불가"],
                    ["no", "1", "극복 불가"],
                  ] as const
                ).map(([tone, n, label]) => (
                  <div key={tone} className={`${s.previewTile} ${s[tone]}`}>
                    <b>{n}</b>
                    <span>{label}</span>
                  </div>
                ))}
              </div>
              <strong className={s.previewRule}>공고일 기준 삼척시에 주민등록</strong>
              <div className={s.previewQuote}>
                “추가모집 공고일 기준 삼척시에 주민등록이 되어있는 자로,”
                <small>공고문(추가).hwpx 42줄</small>
              </div>
            </div>
          </div>
        </div>
      </section>

      <section id="how" className={s.section}>
        <div className="wrap">
          <h2 className={s.sectionTitle}>세 단계면 충분해요</h2>
          <p className={s.sectionLead}>공고를 하나씩 열어 첨부파일을 내려받던 일을 줄여 드려요.</p>
          <ol className={s.steps}>
            {STEPS.map(([title, body], i) => (
              <li key={title}>
                <span className={s.stepNum}>{i + 1}</span>
                <h3>{title}</h3>
                <p>{body}</p>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <section id="features" className={`${s.section} ${s.tinted}`}>
        <div className="wrap">
          <h2 className={s.sectionTitle}>공고레이더가 하는 일</h2>
          <ul className={s.features}>
            {FEATURES.map(([icon, title, body]) => (
              <li key={title}>
                <Icon name={icon} />
                <h3>{title}</h3>
                <p>{body}</p>
              </li>
            ))}
          </ul>
          <div className={s.verdicts}>
            <h3>판정 결과는 네 가지예요</h3>
            <ul>
              {VERDICTS.map(([tone, title, body]) => (
                <li key={tone} className={s[tone]}>
                  <b>{title}</b>
                  <span>{body}</span>
                </li>
              ))}
            </ul>
          </div>
        </div>
      </section>

      <section id="faq" className={s.section}>
        <div className={`wrap ${s.faqWrap}`}>
          <h2 className={s.sectionTitle}>자주 묻는 질문</h2>
          <div className={s.faq}>
            {FAQ.map(([q, a], i) => (
              <details key={q} open={i === 0}>
                <summary>{q}</summary>
                <p>{a}</p>
              </details>
            ))}
          </div>
        </div>
      </section>

      <section className={`${s.section} ${s.tinted}`}>
        <div className="wrap">
          <div className={s.band}>
            <div>
              <h2>오늘 마감인 공고부터 확인해 보세요</h2>
              <p>기업 정보는 나중에 넣어도 돼요. 공고 검색은 바로 할 수 있어요.</p>
            </div>
            <Link className={s.primary} href="/search">
              공고 검색 시작
            </Link>
          </div>
        </div>
      </section>

      <footer className={s.footer}>
        <div className={`wrap ${s.footRow}`}>
          <span>
            <b>공고 레이더</b> 시연 서비스예요. 실제 개인정보(실명, 실제 매출 등)는 입력하지 마세요.
          </span>
          <span>출처: 기업마당 · K-Startup</span>
        </div>
      </footer>
    </div>
  );
}

function Logo() {
  return (
    <svg width="26" height="26" viewBox="0 0 28 28" fill="none" aria-hidden="true">
      <circle cx="14" cy="14" r="12" stroke="var(--accent)" strokeWidth="2.4" />
      <circle cx="14" cy="14" r="6.5" stroke="var(--accent)" strokeWidth="2.4" />
      <path d="M14 14L22 6" stroke="var(--accent)" strokeWidth="2.4" strokeLinecap="round" />
    </svg>
  );
}

function Icon({ name }: { name: "search" | "doc" | "home" | "pen" }) {
  const paths: Record<typeof name, string> = {
    search: "M11 18a7 7 0 1 1 0-14 7 7 0 0 1 0 14zm5-2l4 4",
    doc: "M7 3h7l4 4v14H7zM14 3v4h4M10 12h5M10 16h5",
    home: "M5 20V9l7-5 7 5v11M10 20v-5h4v5",
    pen: "M5 19l1-4L16 5l3 3L9 18zM4 21h16",
  };
  return (
    <svg className={s.icon} width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path d={paths[name]} stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
