-- 10/28 팀 의견 반영: 글로 적는 칸을 줄이고 고르기로 바꾼다.
-- · 겁났던 화면 → 여러 개 고르기 (q4_scary_choices). "기타"를 고르면 짧게 적는 칸(q4_scary)
-- · AI 써 본 결과 → 하나 고르기 (q5_result)
-- · "목록에 없는 막힌 일"과 "최근에 부탁한 일"은 한 칸(q2_other)으로 합친다. q3_ask_others·q5_detail 은 더 이상 쓰지 않는다 (칸은 남김)
-- Supabase SQL Editor 에서 한 번만 실행한다. (schema.sql 은 이미 반영된 최신본)

alter table public.survey_responses
  add column if not exists q4_scary_choices jsonb
    check (q4_scary_choices is null or jsonb_typeof(q4_scary_choices) = 'array'),
  add column if not exists q5_result text
    check (q5_result in ('됨', '반반', '안 됨', '모름'));
