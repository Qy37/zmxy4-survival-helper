"""Optional user-confirmed game-text examples. Never records images or attributes."""
import json
from pathlib import Path
from solver import normalize,EVENTS,STAGE
PATH=Path(__file__).resolve().parent/'learned_questions.json'
def valid(sample):
    if not isinstance(sample,dict) or sample.get('event') not in EVENTS:return False
    q=sample.get('question');opts=sample.get('options')
    return isinstance(q,str) and 8<=len(q)<=200 and isinstance(opts,list) and len(opts)==4 and all(isinstance(x,str) and 2<=len(x)<=150 for x in opts)
def load(path=PATH):
    try:
        if path.stat().st_size>200000:return []
        return [s for s in json.loads(path.read_text(encoding='utf-8')) if valid(s)][:123]
    except (OSError,ValueError,TypeError):return []
def add(event,question,options,question_no,path=PATH):
    if event not in EVENTS or STAGE.get(question_no)!=EVENTS[event]['stage']:
        raise ValueError('题目名称与题号阶段不一致，不保存。')
    sample={'event':event,'question':normalize(question),'options':[normalize(x) for x in options]}
    if not valid(sample):raise ValueError('完整题干和四个选项未读清楚，本次不保存。')
    rows=load(path)
    # Avoid silently accepting conflicting labels of the exact same wording.
    if any(s['question']==sample['question'] and s['options']==sample['options'] and s['event']!=event for s in rows):
        raise ValueError('该题此前被保存为不同事件，请先核对。')
    rows=[s for s in rows if s!=sample]
    same=[s for s in rows if s['event']==event]
    if len(same)>=3:rows.remove(same[0])
    rows.append(sample)
    tmp=path.with_suffix('.tmp')
    tmp.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
    tmp.replace(path)
    return rows
