-- 10/28 설문 2판 (6개 안 비교 후 합친 최종안)
-- · 40·50대: 60대 이상 가족이 도와 달라는 과업을 같은 목록에서 여러 개 고름 → q6_elder_tasks (jsonb 배열)
-- · 누가 입력했는지 → filled_by
-- · q2_tasks 값에 "안 해 봄-하고 싶음", "안 해 봄-필요 없음" 이 새로 쓰인다 (q2_tasks 는 jsonb 라 제약 변경 없음)
-- · q1_frequent 는 더 이상 묻지 않는다 (칸은 남겨 둠)
-- Supabase SQL Editor 에서 한 번만 실행한다. (schema.sql 은 이미 반영된 최신본)

alter table public.survey_responses
  add column if not exists q6_elder_tasks jsonb
    check (q6_elder_tasks is null or jsonb_typeof(q6_elder_tasks) = 'array'),
  add column if not exists filled_by text
    check (filled_by in ('직접', '도움', '대신'));
