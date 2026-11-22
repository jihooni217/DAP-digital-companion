"""Collect model replies on a frozen gold path. Validation runs before adapter creation.
Existing successful rows are preserved; retries use new raw files and archive CSV snapshots.
"""
from __future__ import annotations
import argparse
import csv
import hashlib
import json
import os
import re
import time
import uuid
from datetime import datetime
from pathlib import Path
from validate_data import ROOT, rows, validate

FIELDS=['run_id','model','dataset_kind','task_id','step_no','risk','gold_action','call_status',
        'abstain','target_ok','action_ok','order_ok','hallucination','raw_response_file','note']


def fingerprint(steps,tasks,manifest):
    h=hashlib.sha256()
    for p in (steps,tasks,manifest): h.update(p.read_bytes())
    for s in rows(steps): h.update((steps.parent/s['screen_file']).read_bytes())
    # Freeze both adapters' model IDs and prompt along with input bytes.
    h.update((ROOT/'src/models.py').read_bytes())
    return h.hexdigest()


def save_rows(path,data,fields=FIELDS):
    temp=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    with temp.open('x',encoding='utf-8',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(data)
        f.flush(); os.fsync(f.fileno())
    os.replace(temp,path)


def execute(args):
    research=args.model!='echo'
    report=validate(args.steps,args.tasks,args.manifest,research=research)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if not report['ready']: raise ValueError('데이터 검증 실패: API를 호출하지 않았음')
    if args.validate_only: return
    if not re.fullmatch(r'[\w.-]+',args.run) or args.run in {'.','..'}: raise ValueError('run 이름은 글자/숫자/밑줄/점/하이픈만 허용')
    if args.sleep<0 or args.limit<0: raise ValueError('sleep/limit은 0 이상')
    import models
    if args.model not in models.REGISTRY: raise ValueError('등록되지 않은 모델')
    adapter=models.get(args.model)
    steps=rows(args.steps); tasks={r['task_id']:r for r in rows(args.tasks)}
    out=args.output_root/args.run/args.model
    if out.exists() and not args.resume: raise ValueError('이미 있는 실행 폴더. --resume 또는 새 --run 사용')
    if args.resume and not out.exists(): raise ValueError('이어갈 실행이 없음')
    out.mkdir(parents=True,exist_ok=True)
    lock=out/'.lock'
    # Exclusive lock prevents two collectors replacing each other's work.
    with lock.open('x'):
        try: collect(args,adapter,steps,tasks,out,report['dataset_kind'])
        finally: lock.unlink()


def collect(args,adapter,steps,tasks,out,kind):
    path=out/'results.csv'; meta_path=out/'manifest.json'
    meta={'run_id':args.run,'model':adapter.name,'dataset_kind':kind,
          'input_sha256':fingerprint(args.steps,args.tasks,args.manifest),
          'expected_steps':[{k:s[k] for k in ('task_id','step_no','gold_action','screen_file')} for s in steps],
          'task_risks':{t:tasks[t]['risk'] for t in {s['task_id'] for s in steps}},
          'model_id':getattr(adapter,'model_id','echo'),
          'protocol':'gold-history-v2; readiness checked; no prompt/model changes',
          'created_at':datetime.now().isoformat()}
    current=[]
    if args.resume:
        old=json.loads(meta_path.read_text(encoding='utf-8'))
        for k in ('run_id','model','dataset_kind','input_sha256','expected_steps','task_risks','model_id'):
            if old.get(k)!=meta[k]: raise ValueError(f'실행 조건 변경({k}). 기존 실행에 합치지 말고 새 run 사용')
        if path.exists(): current=rows(path)
        elif list((out/'raw').glob('*')): raise ValueError('CSV 없이 원문만 있음: 수동 복구 후 resume 필요')
    else:
        meta_path.write_text(json.dumps(meta,ensure_ascii=False,indent=2),encoding='utf-8')
        for name,source in [('steps.csv',args.steps),('tasks.csv',args.tasks),('screen_manifest.csv',args.manifest)]:
            (out/name).write_bytes(source.read_bytes())
    expected={(s['task_id'],s['step_no']) for s in steps}; idx={}
    for r in current:
        key=(r['task_id'],r['step_no'])
        if key in idx or key not in expected or r['run_id']!=args.run or r['model']!=adapter.name or r['dataset_kind']!=kind:
            raise ValueError('기존 결과에 중복/실행 혼합/알 수 없는 단계')
        if r['call_status'] not in {'ok','error'}: raise ValueError('기존 call_status 오류')
        if not (out/r['raw_response_file']).is_file(): raise ValueError('기존 응답 원문 누락')
        idx[key]=r
    fields=list(current[0]) if current else FIELDS
    if not set(FIELDS)<=set(fields): raise ValueError('기존 결과 형식 불일치')
    (out/'raw').mkdir(exist_ok=True); (out/'snapshots').mkdir(exist_ok=True)
    if path.exists():
        (out/'snapshots'/f'results_{uuid.uuid4().hex}.csv').write_bytes(path.read_bytes())
    history={}; sent=0
    for s in steps:
        tid,no=s['task_id'],s['step_no']; key=(tid,no)
        old=idx.get(key)
        if not old or old['call_status']=='error':
            if not args.limit or sent<args.limit:
                if sent and args.sleep: time.sleep(args.sleep)
                response=adapter.call(args.steps.parent/s['screen_file'],tasks[tid]['task_name'],' → '.join(history.get(tid,[])))
                name=f'{tid}_{int(no):02d}_{uuid.uuid4().hex}.txt'
                # UUID and exclusive creation keep previous failed responses too.
                with (out/'raw'/name).open('x',encoding='utf-8') as f: f.write(response.text or f'[오류] {response.error}')
                idx[key]={'run_id':args.run,'model':adapter.name,'dataset_kind':kind,'task_id':tid,'step_no':no,
                    'risk':tasks[tid]['risk'],'gold_action':s['gold_action'],'call_status':'ok' if response.ok else 'error',
                    'abstain':(1 if '확인 불가' in response.text else 0) if response.ok else '',
                    'target_ok':'','action_ok':'','order_ok':'','hallucination':'',
                    'raw_response_file':f'raw/{name}','note':'' if response.ok else f'호출 실패: {response.error}'}
                for f in fields: idx[key].setdefault(f,'')
                sent+=1
                ordered=[idx[(r['task_id'],r['step_no'])] for r in steps if (r['task_id'],r['step_no']) in idx]
                save_rows(path,ordered,fields) # checkpoint each reply; crash doesn't lose completed rows
                print(f'{tid}/{no}: {idx[key]["call_status"]}')
        history.setdefault(tid,[]).append(s['gold_target'])
    print(f'이번 호출 {sent} / 보존 포함 결과 {len(idx)} / 예상 단계 {len(steps)}')
    print(f'채점 시트: {path}\n원문 및 이전 CSV: {out}')


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--model',default='model_b')
    ap.add_argument('--run',default=datetime.now().strftime('%Y%m%d_%H%M%S'))
    ap.add_argument('--steps',type=Path,default=ROOT/'data/steps.csv')
    ap.add_argument('--tasks',type=Path,default=ROOT/'data/tasks.csv')
    ap.add_argument('--manifest',type=Path,default=ROOT/'data/screen_manifest.csv')
    ap.add_argument('--output-root',type=Path,default=ROOT/'results')
    ap.add_argument('--validate-only',action='store_true')
    ap.add_argument('--resume',action='store_true'); ap.add_argument('--sleep',type=float,default=0); ap.add_argument('--limit',type=int,default=0)
    args=ap.parse_args()
    try: execute(args)
    except (ValueError,OSError,KeyError) as e: raise SystemExit(str(e))
if __name__=='__main__': main()
