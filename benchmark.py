from solver import *
import random, statistics
def simulate(seed,policy):
    rng=random.Random(seed)
    # synthetic attributes, not a claimed in-game character initial state.
    state=(5,3,3,3,4,5)
    events={s:rng.sample(list(es),sum(x==s for x in STAGE.values())) for s,es in GROUP.items()}
    score=0;seen=[];old=0
    for q in range(1,11):
        if state[-1]<=0:break
        s=STAGE[q]
        if s!=old:seen=[];old=s
        e=events[s][len(seen)]
        if policy=='lookahead':
            o=recommend(e,state,q,tuple(seen))[0]['index']-1
        else:
            o=max(range(4),key=lambda k:(outcome(state,e,k)[0],outcome(state,e,k)[1][-1],sum(outcome(state,e,k)[1][:-1])))
        points,state,_,_=outcome(state,e,o)
        score+=points;seen.append(e)
    return score
if __name__=='__main__':
    for p in ['greedy','lookahead']:
        scores=[simulate(i,p) for i in range(100)]
        print(p,'mean',round(statistics.mean(scores),2),'min',min(scores),'max',max(scores),'89+',sum(s>=89 for s in scores),flush=True)
