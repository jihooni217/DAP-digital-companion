"""Offline research readiness checks. No adapter or API import."""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ACTIONS = {'tap','long_press','type','scroll','swipe','toggle','stop'}


def rows(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or len(set(reader.fieldnames)) != len(reader.fieldnames):
            raise ValueError(f'{path}: 헤더 누락/중복')
        result = list(reader)
        if any(None in r or any(v is None for v in r.values()) for r in result):
            raise ValueError(f'{path}: CSV 열 수 불일치')
        return result


def image_type(data):
    if data.startswith(b'\x89PNG\r\n\x1a\n') and len(data)>24: return '.png'
    if data.startswith(b'\xff\xd8\xff') and data.endswith(b'\xff\xd9'): return '.jpg'
    if data.startswith(b'RIFF') and data[8:12]==b'WEBP': return '.webp'
    return None


def validate(steps_path, tasks_path, manifest_path, research=True):
    errors=[]; warnings=[]
    steps=rows(steps_path); task_rows=rows(tasks_path)
    tasks={}; seen=set(); images=set()
    for t in task_rows:
        tid=t.get('task_id','').strip()
        if t.get('task_id')!=tid or not re.fullmatch(r'[A-Za-z0-9_-]+', tid) or tid in tasks: errors.append(f'과업 ID 누락/중복: {tid}')
        tasks[tid]=t
        if not t.get('task_name','').strip(): errors.append(f'{tid}: 과업명 누락')
        if t.get('risk') not in {'normal','high'}: errors.append(f'{tid}: risk 오류')
    manifest={}
    for r in rows(manifest_path):
        name=r.get('screen_file','')
        if not name or name in manifest: errors.append(f'화면 manifest 경로 누락/중복: {name}')
        manifest[name]=r
    known=json.loads((ROOT/'data/placeholder_hashes.json').read_text())
    if not task_rows: errors.append('과업이 없음')
    if not steps: errors.append('단계가 없음')
    data_dir=Path(steps_path).resolve().parent
    for i,s in enumerate(steps,2):
        tid=s.get('task_id',''); no=s.get('step_no',''); tag=f'{tid}/{no} (행 {i})'
        if not no.isdigit() or int(no)<1: errors.append(f'{tag}: 단계 번호 오류')
        key=(tid,int(no) if no.isdigit() else no)
        if key in seen: errors.append(f'{tag}: 중복 단계')
        seen.add(key)
        t=tasks.get(tid)
        if not t: errors.append(f'{tag}: 없는 과업 ID')
        elif research and t.get('status') != 'confirmed': errors.append(f'{tag}: 과업 미확정(status=confirmed 필요)')
        if not s.get('gold_target','').strip() or s.get('gold_action') not in ACTIONS:
            errors.append(f'{tag}: 정답 대상/행동 누락 또는 오류')
        name=s.get('screen_file',''); path=(data_dir/name).resolve()
        if not name or path in images: errors.append(f'{tag}: 이미지 경로 누락/중복')
        images.add(path)
        if not path.is_relative_to(data_dir):
            errors.append(f'{tag}: data 폴더 밖 경로'); continue
        if not path.is_file(): errors.append(f'{tag}: 이미지 없음'); continue
        data=path.read_bytes(); digest=hashlib.sha256(data).hexdigest()
        kind=image_type(data)
        if not kind or path.suffix.lower() not in ({'.jpg','.jpeg'} if kind=='.jpg' else {kind}):
            errors.append(f'{tag}: 이미지 헤더/확장자 오류')
        if research:
            m=manifest.get(name,{})
            if digest in known: errors.append(f'{tag}: 알려진 자리 표시 이미지')
            if m.get('kind')!='real' or m.get('sha256')!=digest or m.get('privacy_reviewed')!='yes' or not m.get('reviewer','').strip():
                errors.append(f'{tag}: 실제 화면 출처·해시·개인정보 검토 기록 필요')
            a=s.get('labeler_a','').strip(); b=s.get('labeler_b','').strip()
            if not a or not b or a==b or s.get('agreed') not in {'yes','resolved'}:
                errors.append(f'{tag}: 독립 라벨러 2명 및 최종 합의 필요')
            for prefix in ('a','b'):
                if not s.get(f'label_{prefix}_target','').strip() or s.get(f'label_{prefix}_action') not in ACTIONS:
                    errors.append(f'{tag}: 독립 라벨 {prefix.upper()} 누락')
            equal=(s.get('label_a_target'),s.get('label_a_action'))==(s.get('label_b_target'),s.get('label_b_action'))
            if s.get('agreed')=='yes' and (not equal or (s.get('gold_target'),s.get('gold_action'))!=(s.get('label_a_target'),s.get('label_a_action'))):
                errors.append(f'{tag}: yes 합의와 독립 답/최종 정답 불일치')
            if s.get('agreed')=='resolved' and not s.get('resolution_note','').strip():
                errors.append(f'{tag}: 토의 확정 근거 누락')
    for tid in {s.get('task_id') for s in steps}:
        nums=sorted(k[1] for k in seen if k[0]==tid and isinstance(k[1],int))
        if nums != list(range(1,len(nums)+1)): errors.append(f'{tid}: 단계가 1부터 연속되지 않음')
    unused=set(tasks)-{s.get('task_id') for s in steps}
    if research:
        for tid in unused:
            if tasks[tid].get('status')=='confirmed': errors.append(f'{tid}: 확정 과업의 단계가 없음')
    if unused: warnings.append(f'이번 단계 시트에 없는 과업: {", ".join(sorted(unused))} (이번 실험 범위 제외)')
    if not research: warnings.append('SYNTHETIC: echo 배관 점검 전용. 연구 준비 검사를 생략함')
    return {'ready':not errors,'dataset_kind':'research' if research else 'synthetic','steps':len(steps),'errors':errors,'warnings':warnings}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--steps',type=Path,default=ROOT/'data/steps.csv')
    ap.add_argument('--tasks',type=Path,default=ROOT/'data/tasks.csv')
    ap.add_argument('--manifest',type=Path,default=ROOT/'data/screen_manifest.csv')
    ap.add_argument('--write-manifest-template',type=Path,help='해시만 계산한 미검토 manifest를 새 파일로 저장. 실제/검토 완료로 자동 표시하지 않음')
    a=ap.parse_args()
    if a.write_manifest_template:
        records=[]
        for step in rows(a.steps):
            image=(a.steps.resolve().parent/step['screen_file']).resolve()
            if not image.is_relative_to(a.steps.resolve().parent): raise SystemExit('data 밖 경로')
            records.append({'screen_file':step['screen_file'],'kind':'unknown',
                            'sha256':hashlib.sha256(image.read_bytes()).hexdigest(),
                            'privacy_reviewed':'no','reviewer':''})
        with a.write_manifest_template.open('x',encoding='utf-8-sig',newline='') as f:
            writer=csv.DictWriter(f,fieldnames=['screen_file','kind','sha256','privacy_reviewed','reviewer'])
            writer.writeheader();writer.writerows(records)
        print('미검토 템플릿 저장. kind/개인정보 검토/검토자는 사람이 확인해야 함.')
        return
    try: result=validate(a.steps,a.tasks,a.manifest)
    except (ValueError,OSError) as e: raise SystemExit(str(e))
    print(json.dumps(result,ensure_ascii=False,indent=2))
    raise SystemExit(0 if result['ready'] else 2)
if __name__=='__main__': main()
