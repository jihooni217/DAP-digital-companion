-- 10/28 1차시: 40·50대 응답자에게만 "60대 이상 가족이 스마트폰으로 도움을 청하는 일"을 묻는 칸을 추가한다.
-- 목적: 응답자가 40·50대여도 주제의 대상(고령층)이 겪는 어려움을 가까이서 본 관찰을 얻는다.
-- Supabase SQL Editor 에서 한 번만 실행한다. (schema.sql 은 이미 반영된 최신본)

alter table public.survey_responses
  add column if not exists q6_elder_family text check (char_length(q6_elder_family) <= 1000);
