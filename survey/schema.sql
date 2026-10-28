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
  q6_elder_family text check (char_length(q6_elder_family) <= 1000),         -- 40·50대 응답자만
  q6_elder_tasks  jsonb check (q6_elder_tasks is null or jsonb_typeof(q6_elder_tasks) = 'array'), -- 40·50대: 가족이 도와 달라는 과업
  filled_by       text check (filled_by in ('직접', '도움', '대신')),        -- 누가 입력했는지
  q4_scary_choices jsonb check (q4_scary_choices is null or jsonb_typeof(q4_scary_choices) = 'array'), -- 겁났던 화면 (여러 개)
  q5_result       text check (q5_result in ('됨', '반반', '안 됨', '모름'))   -- AI가 알려 준 대로 해서 됐는지
);
-- 10/28: q3_ask_others·q5_detail 은 묻지 않는다 (글 칸 줄이기). q2_other 에 "막혔거나 부탁한 일"을 합쳐 받는다.
-- q2_tasks 값: 혼자 할 수 있음 / 도움 받으면 함 / 해 봤는데 포기 / 안 해 봄-하고 싶음 / 안 해 봄-필요 없음
-- q1_frequent 는 2판(10/28)부터 묻지 않는다.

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
