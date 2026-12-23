"""Independent local game-advice algorithm. See data/LICENSE.txt for source data."""
import json, re, math, functools, difflib, itertools, unicodedata
from question_hints import HINTS
from pathlib import Path
ROOT=Path(__file__).resolve().parent
DATA=json.loads((ROOT/'data/adventure.json').read_text(encoding='utf-8'))
UI=json.loads((ROOT/'data/adventure_ui.json').read_text(encoding='utf-8'))
ATTR=('战力','智慧','魅力','灵巧','运气','健康')
EVENTS=DATA['events']; NAMES=list(EVENTS)
# User supplied the guide row on 2026-12-22; option 3 success: 9 points, health -1, no attack loss.
# Keep original upstream JSON/notice intact; this is a runtime correction only.
EVENTS['深夜破庙']['options'][2].pop('_uncertain',None)
STAGE={q:s['stage'] for s in DATA['_meta']['stages'] for q in s['questions']}
SCORES={s['stage']:(s['score_success'],s['score_fail']) for s in DATA['_meta']['stages']}
GROUP={s:tuple(i for i,k in enumerate(NAMES) if EVENTS[k]['stage']==s) for s in SCORES}
def vec(d): return tuple(d.get(a,0) for a in ATTR)
RULES=[]
for name in NAMES:
    stage=EVENTS[name]['stage']
    RULES.append(tuple((vec(o['require'] or {}),vec(o['success']),vec(o['fail']),
                  bool(o.get('always_fail')),bool(o.get('_uncertain'))) for o in EVENTS[name]['options']))
def normalize(s): return re.sub(r'[^\w\u4e00-\u9fff]','',unicodedata.normalize('NFKC',s).casefold()).replace('_','')
def ordered_overlap(a,b):
    prev=[0]*(len(b)+1)
    for x in a:
        row=[0]
        for j,y in enumerate(b,1):row.append(prev[j-1]+1 if x==y else max(row[-1],prev[j]))
        prev=row
    return prev[-1]

def sim(a,b):
    a,b=normalize(a),normalize(b)
    if not a or not b: return 0.0
    if a==b:return 1.0
    if len(b)>=2 and b in a:return .93
    ratio=difflib.SequenceMatcher(None,a,b).ratio()
    # Long in-game sentences often omit or insert words relative to short guide labels.
    common=ordered_overlap(a,b)
    if len(b)>=3 and common>=3:
        ratio=max(ratio,.84*common/len(b))
    return ratio
OBSERVED_HINTS={
    '平安村':[['决战斑衣鳜婆','解救小童'],['偷偷救出小童'],['搭讪让她放了小童','褡讪'],['离开平安村']],
    '远洋大船':[['学习航行经验'],['直接上船'],['邀上三五好友'],['船底凿个洞']],
    '观音vs通天':[['与观音合作','维护世界和平'],['与通天教主合作','浑水摸鱼'],['谁给的好处多','跟谁合作'],['打个酱油']],
    '金之祖巫':[['勇闯未央宫','决战金之祖巫'],['我要跟你做朋友','土豪爷爷'],['引到玄武门'],['溜之大吉']],
    '圣诞老人':[['偷走圣诞老公公的坐骑','偷走坐骑'],['暴打','一顿暴打'],['要礼包','要礼物','含情脉脉'],['悄悄离去','什么也不做']],
}
# Additional possible option paraphrases (not claimed as verbatim game text).
# Keep scene names separate from event names: 普陀山脚 also appears in 水之祖巫.
OBSERVED_HINTS['四头虫']=[
    ['帮助四头虫','帮四头','助四头虫','四头怪'],
    ['帮助黑影','帮那个黑影','黑影一边','黑影一方'],
    ['出面调停','调停','劝和','劝架','劝说双方','上前调解','调和','制止争斗'],
    ['逃离现场','迅速离开','赶紧离开','溜之大吉','逃之夭夭','逃离','不参与'],
]
OBSERVED_HINTS['水之祖巫']=[
    ['乘船去湖中心','湖中心一探究竟'],
    ['潜入湖底','决战水之祖巫'],
    ['大喊大叫','把怪物引出来'],
    ['东海龙宫','龙宫的伙伴'],
]
SCENE_HINTS={
    '四头虫': ('普陀山脚','普陀山下','普陀山麓','普陀山角'),
}
SCENE_SIGNATURES={
    '四头虫': ((0,('四头虫','四头','四头怪')),(1,('黑影',))),
}
QUESTION_HINTS={
    '圣诞老人':['圣诞老公公','圣诞老人','失眠.*钻烟囱'],
    '观音vs通天':['观音.*阻止.*通天','阻止.*通天.*十二祖巫'],
    '观音邀请加阵营':['观音.*邀请.*阵营'],
    '水之祖巫':['法华灵洞','湖中央.*漩涡'],
}
def recognize(question,lines,learned=(),stage_hint=None):
    if len(lines)!=4:return None,0.0,[]
    q=normalize(question)
    norm_lines=[normalize(x) for x in lines]
    if sum(bool(x) for x in norm_lines)<2:return None,0.0,[]
    if len(q)<2 and sum(len(x)>=2 for x in norm_lines)<4:return None,0.0,[]
    # User-confirmed samples are only honored in the valid stage.
    learned_hits=[]
    for sample in learned:
        event=sample['event']
        if event not in EVENTS or stage_hint is not None and EVENTS[event]['stage']!=stage_hint:continue
        qsim=difflib.SequenceMatcher(None,q,sample['question']).ratio()
        ms=[sim(a,b) for a,b in zip(lines,sample['options'])]
        if qsim>=.84 and sum(x>=.65 for x in ms)>=3 and sum(ms)/4>=.64:
            learned_hits.append((.55*qsim+.45*sum(ms)/4,event))
    learned_hits.sort(reverse=True)
    if learned_hits and all(n==learned_hits[0][1] or learned_hits[0][0]-v>=.10 for v,n in learned_hits[1:]):
        v,n=learned_hits[0];return NAMES.index(n),v,[(n,round(v,2))]
    ranked=[]
    for i,name in enumerate(NAMES):
        evt=EVENTS[name]
        if stage_hint is not None and evt['stage']!=stage_hint:continue
        opts=evt['options'];hints=UI.get('events',{}).get(name,{})
        curated=HINTS.get(name,[[],[],[],[],[]])
        matched=[normalize(k) for k in curated[0] if normalize(k) in q]
        longest=max(map(len,matched),default=0)
        legacy=any(re.search(p,q) for p in hints.get('match',[])+QUESTION_HINTS.get(name,[]))
        if len(normalize(name))>=3 and normalize(name) in q:longest=max(longest,len(normalize(name)))
        qbonus=.30 if longest>=5 else .26 if longest>=3 else .18 if longest==2 else .23 if legacy else 0.
        if legacy:qbonus=max(qbonus,.24)
        # Shared landmarks are only weak evidence and must agree with an event-specific
        # option in the original table position, never a name match on the place alone.
        scene=any(normalize(k) in q for k in SCENE_HINTS.get(name,()))
        signature=any(any(normalize(k) in norm_lines[j] for k in ks)
                      for j,ks in SCENE_SIGNATURES.get(name,()))
        scene_bonus=.12 if scene and signature else 0.
        aliases=[]
        for j,o in enumerate(opts):
            aa=[o['text']]+curated[j+1]+OBSERVED_HINTS.get(name,[[],[],[],[]])[j]
            if j<len(hints.get('option_hints',[])):aa.append(hints['option_hints'][j])
            aliases.append(aa)
        matrix=[[max(sim(line,a) for a in group) for group in aliases] for line in lines]
        ms=[matrix[j][j] for j in range(4)]
        aligned=sum(ms)/4
        # Detect an actually changed option ordering. Never silently use table order if another
        # permutation matches far better than the expected alignment.
        best_order=max(sum(matrix[j][perm[j]] for j in range(4))/4 for perm in itertools.permutations(range(4)))
        order_ok=best_order-aligned<=.19
        ranked.append((aligned+qbonus+scene_bonus,i,ms,qbonus,order_ok,aligned,scene_bonus))
    if not ranked:return None,0.0,[]
    ranked.sort(reverse=True,key=lambda row:row[0])
    top,i,ms,qbonus,order_ok,aligned,scene_bonus=ranked[0]
    margin=top-ranked[1][0] if len(ranked)>1 else top
    candidates=[(NAMES[j],round(min(v,1),2)) for v,j,*rest in ranked[:3]]
    good=sum(x>=.55 for x in ms);strong=sum(x>=.78 for x in ms)
    # Full question clue + several aligned options, or four independently aligned options.
    # A stage-specific question clue must be corroborated by options.
    title_case=qbonus>=.23 and good>=2 and strong>=1 and aligned>=.39 and margin>=.14
    soft_title_case=qbonus>=.18 and good>=3 and aligned>=.47 and margin>=.13
    options_case=good>=3 and aligned>=.61 and margin>=.14
    # Extra corroboration: an option is independently distinctive when competing
    # events cannot match that same option position nearly as well. One readable
    # option or a shared place is never enough, even with a very large score margin.
    distinct=sum(m>=.78 and m-max((row[2][j] for row in ranked[1:]),default=0.)>=.16
                 for j,m in enumerate(ms))
    partial_options_case=strong>=3 and distinct>=2 and aligned>=.55 and margin>=.18
    scene_case=scene_bonus>0 and good>=3 and strong>=2 and distinct>=2 and aligned>=.48 and margin>=.18
    enough=(title_case or soft_title_case or options_case or partial_options_case or scene_case) and order_ok
    if not enough:return None,min(top,1),candidates
    return i,min(top,1),candidates
@functools.lru_cache(maxsize=120000)
def outcome(state,event,opt):
    req,yes,no,always,uncertain=RULES[event][opt]
    success=not always and all(a>=b for a,b in zip(state,req) if b>0)
    delta=yes if success else no
    after=tuple(max(0,x+d) for x,d in zip(state,delta))
    score=SCORES[EVENTS[NAMES[event]]['stage']][0 if success else 1]
    return score,after,success,uncertain
def dominates(a,b):
    """Known outcome a has no lower score or attribute and is strictly better in at least one."""
    pa,sa,_,ua=a;pb,sb,_,ub=b
    if ua and not ub:return False
    return pa>=pb and all(x>=y for x,y in zip(sa,sb)) and (pa>pb or any(x>y for x,y in zip(sa,sb)))
@functools.lru_cache(maxsize=18000)
def estimate(state,q):
    """Smoothed estimate of remaining score, a heuristic, not proven optimal."""
    if q>10 or state[-1]<=0:return 0.
    total=0.
    for t in range(q,11):
        stage=STAGE[t]; high,low=SCORES[stage]; dist=t-q
        vals=[]
        for e in GROUP[stage]:
            best=0.
            for req,yes,no,always,uncertain in RULES[e]:
                gap=sum(max(0,b-a) for a,b in zip(state,req) if b>0)
                p=0 if always else 1 if not gap else (math.exp(-gap/(.3+.30*dist)) if dist else 0.)
                if uncertain:p*=.85
                hp=state[-1]+p*yes[-1]+(1-p)*no[-1]
                v=low+(high-low)*p
                if hp<=0:v*=.6
                best=max(best,v)
            vals.append(best)
        # HP is survival capacity, not directly score. Diminish value of distant gains at low health.
        risk={1:.76,2:.90,3:.965}.get(state[-1],.995)
        total+=sum(vals)/len(vals)*(risk**(dist+1))
    return total
def _remaining(q,seen):
    if q>10:return ()
    members=GROUP[STAGE[q]]
    avail=tuple(i for i in members if i not in seen)
    return avail or members
@functools.lru_cache(maxsize=24000)
def future(state,q,seen,depth):
    if q>10 or state[-1]<=0:return 0.
    if depth<=0:return estimate(state,q)
    evs=_remaining(q,seen)
    next_same=q<10 and STAGE[q+1]==STAGE[q]
    sums=0.
    for e in evs:
        seen2=tuple(sorted(set(seen)|{e})) if next_same else ()
        vals=[]
        results=[outcome(state,e,o) for o in range(4)]
        for i,item in enumerate(results):
            if any(dominates(other,item) for j,other in enumerate(results) if i!=j):continue
            points,after,_,uncertain=item
            vals.append(points+future(after,q+1,seen2,depth-1) - (.4 if uncertain and q<10 else 0))
        sums+=max(vals)
    return sums/len(evs)
def infer_attributes(previous,q,score,attrs):
    """Fill only missing values when prior question, actual score delta and visible fields imply one outcome."""
    if previous is None or score is None or None not in attrs:
        return attrs
    prev_q,prev_event,prev_attrs,prev_score=previous
    if q != prev_q+1 or prev_score is None or STAGE.get(prev_q)!=EVENTS[NAMES[prev_event]]['stage']:
        return attrs
    candidates=set()
    for opt in range(4):
        points,after,success,uncertain=outcome(prev_attrs,prev_event,opt)
        if uncertain or prev_score+points!=score or after[-1]<=0:
            continue
        if all(a is None or a==b for a,b in zip(attrs,after)):
            candidates.add(after)
    if len(candidates)==1:
        return next(iter(candidates))
    return attrs

def recommend(event,state,q,seen=()):
    if not 0<=event<len(NAMES):raise ValueError('未知题目')
    if len(state)!=6 or any(type(v)!=int or not 0<=v<=30 for v in state) or state[-1]<=0:
        raise ValueError('属性必须是0–30的整数，健康须大于0')
    if STAGE.get(q)!=EVENTS[NAMES[event]]['stage']:raise ValueError('题号与阶段不符，请核对')
    next_same=q<10 and STAGE[q+1]==STAGE[q]
    seen2=tuple(sorted(set(seen)|{event})) if next_same else ()
    # Three future plies: evaluate attainable routes from the actual six attributes.
    # The last four questions are exact under the uniform remaining-event model.
    # Earlier stages use the smoothed threshold/health estimate at the leaf.
    # No fixed role or attribute weights: the starting and observed state determines
    # which target thresholds and multi-attribute combinations are worth pursuing.
    depth=3
    rows=[]
    results=[outcome(tuple(state),event,i) for i in range(4)]
    for i,o in enumerate(EVENTS[NAMES[event]]['options']):
        score,after,success,uncertain=results[i]
        dominated=any(dominates(other,results[i]) for j,other in enumerate(results) if i!=j)
        val=score+future(after,q+1,seen2,depth)
        if uncertain and q<10:val-=.4
        rows.append(dict(index=i+1,text=o['text'],score=score,after=after,success=success,
                         uncertain=uncertain,dominated=dominated,total=round(val,2),value=val,delta=tuple(a-b for a,b in zip(after,state))))
    ranked=sorted(rows,key=lambda r:(not r['dominated'],r['value'],r['score'],not r['uncertain'],r['after'][-1],estimate(r['after'],q+1),-r['index']),reverse=True)
    best=ranked[0]
    # Opening predictions are approximate; a sub-one-point lead is not reliable.
    # Compare only equally scoring, equally healthy, confirmed non-dominated choices.
    # Prefer the actual route with better coverage of final-stage joint thresholds;
    # do not force a particular role or answer, discard health, or falsify point estimates.
    if q<=3 and not best['uncertain']:
        comparable=[r for r in ranked if not r['dominated'] and not r['uncertain'] and r['score']==best['score'] and r['after'][-1]==best['after'][-1] and best['value']-r['value']<=1.0]
        def terminal_reach(r):
            state=r['after']; scale=max(1.,.3+.3*(10-q))
            return sum(max(math.exp(-sum(max(0,b-a) for a,b in zip(state,req) if b>0)/scale) for req,yes,no,always,uncertain in RULES[e] if not always) for e in GROUP[5])/len(GROUP[5])
        if len(comparable)>1:
            chosen=max(comparable,key=lambda r:(terminal_reach(r),r['value']))
            if chosen is not best:
                chosen['route_note']='近似同分，优先终局门槛'
                ranked.remove(chosen);ranked.insert(0,chosen)
    return ranked
