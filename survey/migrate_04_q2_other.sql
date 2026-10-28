-- 10/28 1차시: 3번 과업 목록에 없는 어려움을 놓치지 않도록 자유 응답 칸을 추가한다.
-- Supabase SQL Editor 에서 한 번만 실행한다. (schema.sql 은 이미 반영된 최신본)

alter table public.survey_responses
  add column if not exists q2_other text check (char_length(q2_other) <= 1000);
