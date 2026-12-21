"""Diagnostic: are the strategies better than RANDOM entries with identical exits and costs? (extended 2024-26 data)
python -m forex_ai.diagnostics"""
import os, json; os.environ["EXTENDED"]="1"; os.environ["COST_MODEL"]="live"
import numpy as np, pandas as pd
from . import config as C
from .backtest import PairData, simulate, COLS, quote_to_usd
from .research import load_closes
closes=load_closes(); sp=C.load_spreads(); rng=np.random.default_rng(11)
rows=[]
for pair in sorted(closes):
    P=PairData(pair, quote_to_usd(pair,closes), sp[pair]["spread"])
    f=P.f; ok=((f.hour>=6)&(f.hour<17)&(f.dow<5)).values.copy(); ok[:P.start_i]=False
    idx=np.flatnonzero(ok); pick=rng.choice(idx, size=len(idx)//40, replace=False)   # ~1 signal / 10h
    sig=np.zeros(len(f),np.int8); sig[pick]=rng.choice([-1,1],len(pick)); P.sig_cache["Random"]=(sig,np.full(len(f),np.nan))
    for buf,tpr in [(0.3,1.0),(0.3,1.5),(1.0,1.5)]:
        rows+=simulate(P,"Random",buf,tpr)
r=pd.DataFrame(rows,columns=COLS)
r["cost_R"]=(r.spr_atr*1.25)/r.sl_atr          # spread + slippage as R (approx)
r["gross"]=r.R+r.cost_R
print("RANDOM entries: n",len(r),"net meanR %.3f  gross meanR %.3f  cost/trade %.3f  WR %.1f%%  PF %.2f"%(r.R.mean(),r.gross.mean(),r.cost_R.mean(),(r.R>0).mean()*100, r.R[r.R>0].sum()/-r.R[r.R<=0].sum()))
t=pd.read_pickle(f"{C.DATA}/all_config_trades.pkl"); t["cost_R"]=(t.spr_atr*1.25)/t.sl_atr; t["gross"]=t.R+t.cost_R
g=t.groupby("strategy").agg(n=("R","size"),net=("R","mean"),gross=("gross","mean"),cost=("cost_R","mean"),wr=("R",lambda x:(x>0).mean()))
print(g.round(3).to_string())
# cost share by pair class
t["slbucket"]=pd.cut(t.cost_R,[0,0.03,0.06,0.1,0.15,1])
print(t.groupby("slbucket",observed=True).agg(n=("R","size"),net=("R","mean"),gross=("gross","mean")).round(3).to_string())

out=dict(random=dict(n=int(len(r)),net=float(r.R.mean()),gross=float(r.gross.mean()),cost=float(r.cost_R.mean()),wr=float((r.R>0).mean()),pf=float(r.R[r.R>0].sum()/-r.R[r.R<=0].sum())),
         strategies={k:{c:float(v) for c,v in row.items()} for k,row in g.iterrows()})
os.makedirs(os.path.join(C.ROOT,"results"),exist_ok=True)
json.dump(out,open(os.path.join(C.ROOT,"results","diagnostics.json"),"w"),indent=1)
