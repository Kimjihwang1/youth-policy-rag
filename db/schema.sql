-- 여러 번 실행해도 안전하다 (IF NOT EXISTS).
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS policies (
    source          TEXT NOT NULL,          -- 'gov24', 나중에 'youthcenter'
    source_id       TEXT NOT NULL,          -- 원본의 서비스ID

    -- 검색과 답변에 쓰는 글
    title           TEXT NOT NULL,
    summary         TEXT,
    target          TEXT,                   -- 지원대상
    criteria        TEXT,                   -- 선정기준
    benefit         TEXT,                   -- 지원내용
    how_to_apply    TEXT,
    deadline        TEXT,                   -- 신청기한. 자유 문장이라 날짜형으로 두지 않는다
    url             TEXT,                   -- 답변에 붙일 출처 링크
    org_name        TEXT,

    -- SQL로 거르는 조건. NULL은 "원본에 조건이 안 적혀 있음"이라는 뜻이다
    region_sido     TEXT,                   -- '인천' 또는 '전국'. 기관명으로 추정한 값. NULL은 모름
    region_sigungu  TEXT,                   -- '남동구'
    age_min         INTEGER,
    age_max         INTEGER,
    condition_codes TEXT[] NOT NULL DEFAULT '{}',  -- 해당하는 지원조건 코드. 예: {JA0201,JA0327}

    raw             JSONB NOT NULL,         -- 원본 응답 전체
    collected_at    TIMESTAMPTZ NOT NULL DEFAULT now(),

    PRIMARY KEY (source, source_id)
);
