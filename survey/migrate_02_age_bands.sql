-- 10/28 1차시: 응답자가 팀원의 삼촌·고모 등으로 넓어져 연령대에 40대·50대를 추가한다.
-- 분석할 때는 60대 이상(주제의 대상)과 40·50대(비교 집단)를 나눠 본다.
-- Supabase SQL Editor 에서 한 번만 실행한다. (schema.sql 은 이미 반영된 최신본)

alter table public.survey_responses
  drop constraint if exists survey_responses_age_band_check;

alter table public.survey_responses
  add constraint survey_responses_age_band_check
  check (age_band in ('40대', '50대', '60대', '70대', '80대 이상'));
