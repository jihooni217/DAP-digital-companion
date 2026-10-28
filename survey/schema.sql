-- 어르신 간이 설문 응답 테이블 (설문용 Supabase 프로젝트 전용)
-- Supabase 대시보드 → SQL Editor 에 붙여 넣고 Run.
--
-- 보안 원칙: 웹 폼(anon 키)은 응답을 "넣기만" 할 수 있고, 읽기·수정·삭제는 못 한다.
-- 응답 확인과 CSV 내려받기는 대시보드(Table Editor)에서만 한다.

create table if not exists public.survey_responses (
  id              bigint generated always as identity primary key,
  created_at      timestamptz not null default now(),
  -- 응답자 번호·받은 팀원은 두지 않는다 (누구의 응답인지 알 수 있는 정보를 줄이기 위해).
  -- 응답 구분은 id 와 created_at 으로 한다.
  consent         boolean not null check (consent),                           -- 동의 없으면 저장 안 됨
  age_band        text check (age_band in ('40대', '50대', '60대', '70대', '80대 이상')),
  device          text check (device in ('갤럭시(안드로이드)', '아이폰', '모름')),
  usage_years     text check (usage_years in ('1년 미만', '1~5년', '5년 이상')),
  q1_frequent     text check (char_length(q1_frequent) <= 1000),
  q2_tasks        jsonb,                                                      -- {"카톡으로 사진 보내기": "혼자 할 수 있음", …}
  q2_other        text check (char_length(q2_other) <= 1000),                 -- 목록에 없는 어려운 일
  q3_ask_others   text check (char_length(q3_ask_others) <= 1000),
  q4_scary        text check (char_length(q4_scary) <= 1000),
  q5_ai_used      text check (q5_ai_used in ('있음', '없음')),
  q5_detail       text check (char_length(q5_detail) <= 1000),
  q6_elder_family text check (char_length(q6_elder_family) <= 1000)          -- 40·50대 응답자만
);

alter table public.survey_responses enable row level security;

-- anon 은 INSERT 만. SELECT/UPDATE/DELETE 정책은 만들지 않는다 (= 막힘).
drop policy if exists "anon insert only" on public.survey_responses;
create policy "anon insert only"
  on public.survey_responses
  for insert
  to anon
  with check (consent);

revoke all on public.survey_responses from anon;
grant insert on public.survey_responses to anon;
