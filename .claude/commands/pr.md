---
description: 현재 브랜치 변경으로 PR 설명 초안 작성
---

`main` 대비 현재 브랜치의 커밋(`git log main..HEAD`)과 변경(`git diff main...HEAD`)을 읽고 PR 설명을 한국어로 작성하세요.

형식:
## 요약
한두 문장. 무엇을 왜 바꿨는지.

## 변경 내용
- 파일·모듈 단위로 핵심만

## 관련 요구사항
- FR·NFR·US·TC ID. 없으면 "없음"

## 문서 영향
- DATA_MODEL·API_SPEC·TRD·PLAN 중 함께 고쳐야 하는데 안 고친 곳이 있으면 적기 (DATA_MODEL > API_SPEC > TRD 우선)

## 확인 방법
- 실행한 테스트와 결과, 직접 확인할 단계

규칙:
- 실제 diff에 있는 내용만 적습니다. 추측으로 채우지 않습니다.
- 초안만 출력하고, PR 생성·push는 사용자가 요청할 때만 합니다.

추가 요청: $ARGUMENTS
