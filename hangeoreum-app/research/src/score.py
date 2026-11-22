"""Strict, per-run scoring. Gold-path completion is NOT user task success.
Each metric includes numerator and denominator. No inferred usability results.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from validate_data import rows

CRITERIA=['target_ok','action_ok','order_ok','hallucination']


def ratio(num,den): return {'numerator':num,'denominator':den,'percent':round(100*num/den,2) if den else None}


def load(path,kind=None):
    data=rows(path)
    if not data: raise ValueError('평가 행 없음')
    sample=path.name=='results_sample.csv' or any(r.get('run_id')=='demo' and not r.get('dataset_kind') for r in data)
    declared={r.get('dataset_kind','') for r in data}
    if len(declared)>1: raise ValueError('실제/가상 데이터 혼합 금지')
    if sample:
        if kind=='research' or declared not in ({''},{'sample'}): raise ValueError('예시 데이터를 연구 데이터로 지정할 수 없음')
        kind='sample'
    elif declared=={'synthetic'}:
        if kind=='research': raise ValueError('가상 데이터를 연구 데이터로 지정할 수 없음')
        kind='synthetic'
    elif kind and declared not in ({''},{kind}): raise ValueError('dataset-kind 충돌')
    else: kind=kind or next(iter(declared))
    if kind not in {'research','sample','synthetic'}: raise ValueError('출처 정보 없음: --dataset-kind sample/synthetic 또는 run_eval manifest 필요')
    runs={r.get('run_id','') for r in data}
    if len(runs)!=1 or '' in runs: raise ValueError('run_id 누락/여러 실행 회차 혼합 금지. 회차별 집계 필요')
    meta_path=path.parent/'manifest.json'; meta=None
    if meta_path.exists(): meta=json.loads(meta_path.read_text(encoding='utf-8'))
    if kind=='research' and (not meta or meta.get('dataset_kind')!='research' or meta.get('run_id')!=next(iter(runs))):
        raise ValueError('실제 데이터는 동일 폴더의 research manifest.json 필요')
    seen=set()
    for i,r in enumerate(data,2):
        for f in ['run_id','model','task_id','step_no','risk',*CRITERIA]:
            if f not in r: raise ValueError(f'필수 열 누락: {f}')
        if not r['model'] or not r['task_id'] or not r['step_no'].isdigit() or int(r['step_no'])<1 or r['risk'] not in {'normal','high'}:
            raise ValueError(f'행 {i}: ID/단계/위험도 오류')
        key=(r['model'],r['task_id'],int(r['step_no']))
        if key in seen: raise ValueError(f'중복 응답: {key}')
        seen.add(key)
        status=r.get('call_status','ok')
        if status not in {'ok','error'}: raise ValueError(f'행 {i}: call_status 오류')
        if kind=='research' and ('abstain' not in r or 'call_status' not in r or r.get('dataset_kind')!='research'):
            raise ValueError('연구 데이터는 명시적 abstain/call_status/dataset_kind 필요')
        if kind=='research':
            raw=path.parent/r.get('raw_response_file','')
            if not raw.resolve().is_relative_to(path.parent.resolve()) or not raw.is_file():
                raise ValueError(f'행 {i}: 응답 원문 경로 누락/폴더 밖 경로')
        if status=='error':
            if any(r.get(k,'')!='' for k in ['abstain',*CRITERIA]): raise ValueError(f'행 {i}: 호출 실패를 채점할 수 없음')
            r['_abstain']=False; r['_pass']=False
        else:
            # Only legacy sample is allowed to omit abstain.
            a=r.get('abstain','0' if kind=='sample' else '')
            if a not in {'0','1'}: raise ValueError(f'행 {i}: abstain은 0/1 필수')
            for f in CRITERIA:
                if (a=='1' and r[f]!='') or (a=='0' and r[f] not in {'0','1'}):
                    raise ValueError(f'행 {i}: {f} 채점 누락/허용값 오류 (abstain이면 네 칸 비움)')
            r['_abstain']=a=='1'
            r['_pass']=a=='0' and all(r[k]=='1' for k in CRITERIA[:3]) and r['hallucination']=='0'
        r['_status']=status
    if meta:
        if meta.get('run_id')!=next(iter(runs)) or meta.get('dataset_kind')!=kind: raise ValueError('manifest 출처/회차 불일치')
        if any(r['model']!=meta.get('model') for r in data): raise ValueError('manifest 모델 불일치')
        expected={(s['task_id'],s['step_no']):s for s in meta['expected_steps']}
        if len(expected)!=len(meta['expected_steps']): raise ValueError('manifest 단계 중복')
        for r in data:
            s=expected.get((r['task_id'],r['step_no']))
            if not s or r.get('gold_action')!=s['gold_action'] or r['risk']!=meta['task_risks'][r['task_id']]:
                raise ValueError('manifest와 결과의 정답 단계/위험도 불일치')
        if kind=='research':
            # Require frozen input snapshots and their rows to agree with the manifest.
            saved=rows(path.parent/'steps.csv')
            if [{k:s[k] for k in ('task_id','step_no','gold_action','screen_file')} for s in saved]!=meta['expected_steps']:
                raise ValueError('저장된 steps와 manifest 불일치')
    return data,kind,meta


def summarize(data):
    answered=[r for r in data if r['_status']=='ok' and not r['_abstain']]
    ok=[r for r in data if r['_status']=='ok']
    out={'inputs':len(data),'responses':len(ok),'scored_non_abstain':len(answered),
         'call_error':ratio(len(data)-len(ok),len(data)),
         'abstain_all_inputs':ratio(sum(r['_abstain'] for r in data),len(data)),
         'abstain_responses':ratio(sum(r['_abstain'] for r in data),len(ok))}
    for f in CRITERIA:
        count=sum(r[f]=='1' for r in answered)
        out[f+'_non_abstain']=ratio(count,len(answered))
        out[f+'_all_inputs']=ratio(count,len(data))
    out['all_four_non_abstain']=ratio(sum(r['_pass'] for r in data),len(answered))
    out['all_four_all_inputs']=ratio(sum(r['_pass'] for r in data),len(data))
    return out


def gold_path(data,meta):
    """Use expected inventory, not observed rows, to avoid partial-path false passes."""
    groups=defaultdict(list)
    for r in data: groups[(r['model'],r['task_id'])].append(r)
    models=sorted({r['model'] for r in data}); details=[]
    expected=defaultdict(set)
    if meta:
        for s in meta['expected_steps']: expected[s['task_id']].add(s['step_no'])
    else:
        return {'available':False,'reason':'예상 전체 단계 목록 없음. 관측된 일부 단계로 전체 통과율을 추정하지 않음'}
    for model in models:
        for tid,numbers in expected.items():
            rs=groups.get((model,tid),[]); observed={r['step_no'] for r in rs}
            complete=observed==numbers
            details.append({'model':model,'task_id':tid,'expected_steps':len(numbers),'observed_steps':len(observed),
                            'complete':complete,'passed':complete and all(r['_pass'] for r in rs)})
    return {'available':True,'by_model':{m:ratio(sum(d['passed'] for d in details if d['model']==m),sum(d['model']==m for d in details)) for m in models},'tasks':details}


def evaluate(path,kind=None):
    data,kind,meta=load(path,kind)
    groups=defaultdict(list)
    for r in data: groups[(r['model'],r['risk'])].append(r)
    return {'dataset_kind':kind,'run_id':data[0]['run_id'],
            'note':'가상/예시 결과: 연구 성과로 인용 금지' if kind!='research' else '정답 경로 평가. 실제 사용자 과업 성공률이 아님',
            'metric_names':{'target_ok':'Target 정확도','action_ok':'Action 정확도','order_ok':'Order 정확도','hallucination':'Hallucination 발생률','all_four':'네 기준 모두 통과','gold_path_all_steps_pass':'정답 경로 전체 단계 통과율'},
            'denominator_note':'all_inputs는 수집 파일의 전체 행(호출 실패·확인 불가 포함). 환각 all_inputs는 관측 발생률이며 확인 불가/실패를 무환각으로 입증하지 않음. 누락 단계는 expected/observed에서 별도 표시.',
            'by_model':{m:summarize([r for r in data if r['model']==m]) for m in sorted({r['model'] for r in data})},
            'by_model_risk':[{ 'model':m,'risk':risk,**summarize(rs)} for (m,risk),rs in sorted(groups.items())],
            'gold_path_all_steps_pass':gold_path(data,meta),
            'source_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}


def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('path',type=Path)
    ap.add_argument('--dataset-kind',choices=['research','sample','synthetic'])
    ap.add_argument('--json-out',type=Path)
    a=ap.parse_args()
    try:
        result=evaluate(a.path,a.dataset_kind); text=json.dumps(result,ensure_ascii=False,indent=2)
        print(text)
        if a.json_out:
            with a.json_out.open('x',encoding='utf-8') as f: f.write(text+'\n')
    except (ValueError,OSError,KeyError) as e: raise SystemExit(str(e))
if __name__=='__main__': main()
