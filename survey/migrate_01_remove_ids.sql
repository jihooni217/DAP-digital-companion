-- 10/28 1차시: 응답자 번호·받은 팀원·Q6(4차시 참여) 칸을 뺀다.
-- 이유: 누구의 응답인지 알 수 있는 정보를 줄이고, 4차시 테스트는 팀원 가족에게 따로 부탁하기로 했다.
-- Supabase SQL Editor 에서 한 번만 실행한다. (schema.sql 은 이미 이 내용이 반영된 최신본)

alter table public.survey_responses
  drop column if exists respondent_code,
  drop column if exists interviewer,
  drop column if exists q6_test_ok;
