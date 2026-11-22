"""Export blank independent sheets; compare without setting final consensus."""
import argparse
import csv
from pathlib import Path
from validate_data import rows, ROOT, ACTIONS

KEY=['task_id','step_no','screen_file']
FIELDS=KEY+['gold_target','gold_action','gold_note','labeler']


def write_new(path, data, fields):
    with Path(path).open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(data)


def compare(steps,a,b):
    def index(data):
        idx={}
        for r in data:
            key=(r.get('task_id'),r.get('step_no'))
            if key in idx: raise ValueError(f'중복 라벨: {key}')
            idx[key]=r
        return idx
    ia,ib=index(a),index(b); base=index(steps)
    if set(ia)!=set(base) or set(ib)!=set(base): raise ValueError('독립 시트의 단계 집합이 원본과 다름')
    result=[]
    for key,s in base.items():
        x,y=ia[key],ib[key]
        for r in (x,y):
            if r.get('screen_file')!=s['screen_file']: raise ValueError(f'이미지 경로 불일치: {key}')
        valid=all(r.get('labeler','').strip() and r.get('gold_target','').strip() and r.get('gold_action') in ACTIONS for r in (x,y))
        if x.get('labeler')==y.get('labeler'): valid=False
        match=valid and all(x.get(f)==y.get(f) for f in ('gold_target','gold_action'))
        result.append({**{k:s[k] for k in KEY},'label_a_target':x.get('gold_target',''),'label_a_action':x.get('gold_action',''),
            'label_b_target':y.get('gold_target',''),'label_b_action':y.get('gold_action',''),
            'labeler_a':x.get('labeler',''),'labeler_b':y.get('labeler',''),
            'comparison':'match' if match else ('disagree' if valid else 'incomplete'),
            'gold_target':'','gold_action':'','gold_note':'','agreed':'no','resolution_note':''})
    return result


def main():
    ap=argparse.ArgumentParser(description=__doc__); sub=ap.add_subparsers(dest='cmd',required=True)
    e=sub.add_parser('export'); e.add_argument('--steps',default=ROOT/'data/steps.csv'); e.add_argument('--out-dir',type=Path,required=True)
    c=sub.add_parser('compare'); c.add_argument('--steps',default=ROOT/'data/steps.csv'); c.add_argument('--a',required=True); c.add_argument('--b',required=True); c.add_argument('--out-dir',type=Path,required=True)
    args=ap.parse_args(); args.out_dir.mkdir(parents=True,exist_ok=True)
    if any(args.out_dir.iterdir()): raise SystemExit('출력 폴더가 비어 있어야 함 (기존 답 보존)')
    s=rows(args.steps)
    if args.cmd=='export':
        blank=[{k:r[k] if k in KEY else '' for k in FIELDS} for r in s]
        for person in ('A','B'): write_new(args.out_dir/f'labels_{person}.csv',blank,FIELDS)
    else:
        result=compare(s,rows(args.a),rows(args.b))
        if not result: raise SystemExit('단계 없음')
        write_new(args.out_dir/'comparison.csv',result,list(result[0]))
        write_new(args.out_dir/'disagreements.csv',[r for r in result if r['comparison']!='match'],list(result[0]))
    print('저장 완료. 일치해도 agreed/gold는 사람이 검토하여 확정해야 함.')
if __name__=='__main__': main()
