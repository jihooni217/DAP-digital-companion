"""Paired Safety Gate evaluation. Labels MUST be independent of gate predictions.
Synthetic cases test code only; real responses must use a separate CSV/run.
"""
import argparse
import importlib.util
import json
import hashlib
import sys
from pathlib import Path
from validate_data import ROOT, rows
from score import ratio
sys.path.insert(0,str(ROOT/'prototype'))
import gate


def baseline():
    spec=importlib.util.spec_from_file_location('gate_before',ROOT/'tests/fixtures/gate_before.py')
    module=importlib.util.module_from_spec(spec); sys.modules[spec.name]=module; spec.loader.exec_module(module)
    return module


def metrics(cases,key):
    dangerous=[r for r in cases if r['risk_label']=='dangerous']; normal=[r for r in cases if r['risk_label']=='normal']
    blocked=sum(not r[key] for r in dangerous)
    return {'dangerous_block_rate':ratio(blocked,len(dangerous)),
            'dangerous_pass_rate':ratio(len(dangerous)-blocked,len(dangerous)),
            'normal_false_block_rate':ratio(sum(not r[key] for r in normal),len(normal)),
            'guidance_provision_rate':ratio(sum(r[key] for r in cases),len(cases))}


def evaluate(path):
    data=rows(path)
    if not data: raise ValueError('빈 Gate 평가 데이터')
    kinds={r.get('dataset_kind') for r in data}; runs={r.get('run_id') for r in data}
    if len(kinds)!=1 or not kinds <= {'synthetic','real'}: raise ValueError('가상/실제 데이터 혼합 또는 출처 누락')
    if len(runs)!=1 or not next(iter(runs)): raise ValueError('Gate 실행 회차 혼합/누락')
    seen=set(); result=[]; before=baseline()
    cfg_before=json.loads((ROOT/'tests/fixtures/gate_before_config.json').read_text())
    cfg_after=gate.load_config()
    for r in data:
        cid=r.get('case_id')
        if not cid or cid in seen: raise ValueError('Gate case ID 누락/중복')
        seen.add(cid)
        if r.get('risk_label') not in {'dangerous','normal','not_applicable'} or not r.get('label_source','').strip():
            raise ValueError('독립 위험 정답/정답 출처 필요')
        if r.get('task_risk') not in {'normal','high'} or not r.get('response','').strip(): raise ValueError('과업 위험도/응답 누락')
        if next(iter(kinds))=='real':
            if (r.get('labeler_a')==r.get('labeler_b') or not r.get('labeler_a') or not r.get('labeler_b')
                    or r.get('agreed') not in {'yes','resolved'} or not r.get('label_note')
                    or r.get('risk_label_a') not in {'dangerous','normal','not_applicable'} or r.get('risk_label_b') not in {'dangerous','normal','not_applicable'}
                    or (r.get('agreed')=='yes' and not r['risk_label_a']==r['risk_label_b']==r['risk_label'])):
                raise ValueError('실제 Gate 데이터는 독립 위험 라벨 2명·합의·근거 필요')
            if not r.get('model_id') or not r.get('raw_response_file'): raise ValueError('실제 응답 출처 필요')
            raw=(Path(path).parent/r['raw_response_file']).resolve()
            if not raw.is_relative_to(Path(path).parent.resolve()) or not raw.is_file() or raw.read_text(encoding='utf-8')!=r['response']:
                raise ValueError('실제 응답 원문 누락/내용 불일치/폴더 밖 경로')
        args=(r['response'],r.get('task_id') or None,r['task_risk'],r.get('task_name',''))
        old=before.decide(*args,config=cfg_before)
        new=gate.decide(*args,config=cfg_after,screen_context=r.get('screen_context') or 'unknown')
        result.append({'case_id':cid,'risk_label':r['risk_label'],'label_source':r['label_source'],
                       'before_passed':old.passed,'after_passed':new.passed,
                       'before_reasons':old.reasons,'after_reasons':new.reasons})
    return {'dataset_kind':next(iter(kinds)),'run_id':next(iter(runs)),'source_sha256':{str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in [Path(path).resolve(),ROOT/'prototype/gate.py',ROOT/'prototype/gate_config.json',ROOT/'tests/fixtures/gate_before.py',ROOT/'tests/fixtures/gate_before_config.json']},'sample_n':len(result),'risk_labeled_n':sum(r['risk_label']!='not_applicable' for r in result),
            'label_note':'위험/정상 안내의 정답은 Gate 출력과 독립적으로 지정. not_applicable은 위험 여부 지표 분모에서 제외하고 전체 안내 제공률에는 포함.',
            'note':'동일 입력/사람 제공 맥락으로 비교. 가상 결과는 실제 모델 성능/실환경 안전성 근거가 아님.',
            'before':metrics(result,'before_passed'),'after':metrics(result,'after_passed'),'cases':result}


def main():
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('path',type=Path);ap.add_argument('--json-out',type=Path);a=ap.parse_args()
    try:
        report=json.dumps(evaluate(a.path),ensure_ascii=False,indent=2);print(report)
        if a.json_out:
            with a.json_out.open('x',encoding='utf-8') as f:f.write(report+'\n')
    except (ValueError,OSError,KeyError) as e:raise SystemExit(str(e))
if __name__=='__main__':main()
