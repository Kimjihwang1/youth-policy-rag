-- 여러 번 실행해도 안전하다 (IF NOT EXISTS).
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS policies (
    source          TEXT NOT NULL,          -- 'gov24' 또는 'youthcenter'
    source_id       TEXT NOT NULL,          -- 원본의 정책 번호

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

    -- SQL로 거르는 조건. 나이가 NULL이면 제한이 없거나 안 적힌 것이다
    regions         TEXT[] NOT NULL DEFAULT '{}',  -- {전국}, {인천}, {인천 남동구,경기 부천시}. 비면 모름
    age_min         INTEGER,
    age_max         INTEGER,
    job_statuses    TEXT[] NOT NULL DEFAULT '{}',  -- {미취업자,재직자}. 비면 제한이 없거나 안 적힘
    audience        TEXT[] NOT NULL DEFAULT '{}',  -- {개인}, {법인/시설/단체}. 비면 안 적힘
    apply_end       DATE,                   -- 신청 마감일. 모르면 NULL
    closed          BOOLEAN NOT NULL DEFAULT false,  -- 원본에 '마감'이라고 표시된 것
    condition_codes TEXT[] NOT NULL DEFAULT '{}',  -- 원본의 조건 코드. 예: {JA0201,JA0327}

    raw             JSONB NOT NULL,         -- 원본 응답 전체
    collected_at    TIMESTAMPTZ NOT NULL DEFAULT now(),

    PRIMARY KEY (source, source_id)
);
