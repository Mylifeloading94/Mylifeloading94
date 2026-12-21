"""Phase 5 outputs: Excel journal (formulas, filters), HTML dashboard, written report.

python -m forex_ai.reports
"""
import json, os
import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.chart import LineChart, BarChart, Reference
from openpyxl.formatting.rule import CellIsRule, FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo
from . import config as C

GRADE_FILL = {"A+": "1B7F4B", "A": "2E9E5E", "B+": "7FBF6A", "B": "B5D96B", "C+": "F2D45C", "C": "F2B04C", "D": "E8864A", "F": "D6504A"}
STATUS_FILL = {"Trade": "C8EBD2", "Watch": "FFF1C2", "Avoid": "F6D0CC"}
HDR = PatternFill("solid", fgColor="1F2A37"); HF = Font(bold=True, color="FFFFFF")


def _hdr(ws, row, cols):
    for j, c in enumerate(cols, 1):
        x = ws.cell(row=row, column=j, value=c); x.fill = HDR; x.font = HF
        x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    ws.row_dimensions[row].height = 32


def _nz(v):
    return None if (v is None or (isinstance(v, float) and not np.isfinite(v))) else v


def load():
    rank = pd.read_csv(os.path.join(C.RESULTS, "pair_ranking.csv"))
    summ = json.load(open(os.path.join(C.RESULTS, "summary.json")))
    tl = os.path.join(C.RESULTS, "trades_portfolio_oos.csv")
    trades = pd.read_csv(tl, parse_dates=["Date", "ExitTime"]) if os.path.exists(tl) else pd.DataFrame()
    return rank, summ, trades


def strat_name(cfg): return cfg.split("|")[0] if isinstance(cfg, str) and cfg != "-" else "No validated strategy"


def build_xlsx(rank, summ, trades, path, title=None, note=None, is_name="IS", oos_name="OOS", source="Walk-forward backtest (OOS)"):
    wb = Workbook()
    # ---------------------------------------------------------------- Dashboard
    ws = wb.active; ws.title = "Dashboard"
    ws["A1"] = title or "Forex Pair Ranking — walk-forward out-of-sample (Jun–Dec 21, 2026)"; ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = note or ("Win Rate / PF / DD / R:R / Trades are OUT-OF-SAMPLE (strategy chosen using only earlier data). 'IS' = in-sample best config "
                "over Jan 1–Dec 21 and is optimistic. Costs: " + f"{C.COST_MODEL} account spreads (floor {C.SPREAD_FLOOR_PIPS} pip), commission ${C.COMMISSION_RT_PER_LOT}/lot RT, slippage.")
    ws["A2"].alignment = Alignment(wrap_text=True, vertical="top"); ws.merge_cells("A2:T2"); ws.row_dimensions[2].height = 34
    cols = ["Rank", "Currency Pair", "Strategy (deploy)", "Win Rate (OOS)", "Profit Factor (OOS)", "Max Drawdown (R, OOS)",
            "Avg Risk:Reward (OOS)", "Total Trades (OOS)", "Grade", "Confidence P(edge>0)", "Market Condition", "Status",
            "Score", "FDR q-value", "IS Trades", "IS Win Rate", "IS Profit Factor", "Spread (pips)", "Best Hour (UTC)", "Expectancy (R, OOS)"]
    cols = [c.replace("(OOS)", f"({oos_name})").replace("IS ", f"{is_name} ") for c in cols]
    _hdr(ws, 4, cols)
    for i, r in enumerate(rank.itertuples(), 1):
        row = [i, r.pair, strat_name(r.deploy_config), _nz(r.oos_wr), _nz(r.oos_pf), _nz(r.oos_maxdd), _nz(r.oos_rr), int(r.oos_n), r.grade,
               _nz(r.prob_edge), r.market_condition, r.status, r.score, _nz(r.q_value), int(r.is_n), _nz(r.is_wr), _nz(r.is_pf),
               round(r.spread_pips, 2), _nz(r.best_hour_utc), _nz(r.oos_exp)]
        for j, v in enumerate(row, 1):
            c = ws.cell(row=4 + i, column=j, value=v)
            if j in (4, 10, 16): c.number_format = "0.0%"
            elif j in (5, 6, 7, 14, 17, 20): c.number_format = "0.00"
        g = ws.cell(row=4 + i, column=9); g.fill = PatternFill("solid", fgColor=GRADE_FILL[r.grade]); g.font = Font(bold=True, color="FFFFFF"); g.alignment = Alignment(horizontal="center")
        ws.cell(row=4 + i, column=12).fill = PatternFill("solid", fgColor=STATUS_FILL[r.status])
    last = 4 + len(rank)
    ws.auto_filter.ref = f"A4:T{last}"; ws.freeze_panes = "C5"
    for j, w in enumerate([6, 12, 22, 11, 11, 12, 11, 10, 8, 12, 13, 9, 8, 9, 9, 10, 10, 9, 10, 11], 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ws.conditional_formatting.add(f"E5:E{last}", CellIsRule(operator="greaterThan", formula=["1.15"], font=Font(color="1B7F4B", bold=True)))
    ws.conditional_formatting.add(f"E5:E{last}", CellIsRule(operator="lessThan", formula=["1"], font=Font(color="C0392B")))
    # ---------------------------------------------------------------- Trade Log (15 required columns + Source)
    tl = wb.create_sheet("Trade Log")
    heads = ["Date", "Currency Pair", "Position", "Entry Price", "Exit Price", "Lot Size", "Stop Loss", "Take Profit", "Profit/Loss (USD)",
             "Pips", "Strategy Used", "Pair Grade", "Win/Loss", "Risk Percentage", "Trade Duration", "Source"]
    _hdr(tl, 1, heads)
    n = len(trades)
    for i, t in enumerate(trades.itertuples(), 2):
        tl.cell(i, 1, t.Date.to_pydatetime().replace(tzinfo=None)).number_format = "yyyy-mm-dd hh:mm"
        tl.cell(i, 2, t.Pair); tl.cell(i, 3, t.Position)
        dp = 3 if t.Entry > 20 else 5
        for col, v in ((4, t.Entry), (5, t.Exit), (7, t.StopLoss), (8, t.TakeProfit)):
            tl.cell(i, col, round(float(v), dp)).number_format = "0." + "0" * dp
        tl.cell(i, 6, float(t.Lots)).number_format = "0.00"
        tl.cell(i, 9, round(float(t.PnL), 2)).number_format = '#,##0.00;[Red]-#,##0.00'
        # Pips are an automatic calculation from the prices (digit convention: price>20 => 0.01 pip)
        tl.cell(i, 10, f'=IF(C{i}="BUY",1,-1)*(E{i}-D{i})/IF(D{i}>20,0.01,0.0001)').number_format = "0.0"
        tl.cell(i, 11, t.Strategy)
        tl.cell(i, 12, f"=IFERROR(INDEX(Dashboard!$I$5:$I${last},MATCH(B{i},Dashboard!$B$5:$B${last},0)),\"\")")
        tl.cell(i, 13, f'=IF(I{i}>0,"WIN","LOSS")')
        tl.cell(i, 14, round(float(t.RiskPct) / 100, 5)).number_format = "0.00%"
        tl.cell(i, 15, float(t.DurationMin) / 1440).number_format = "[h]:mm"
        tl.cell(i, 16, source)
    end = max(n + 1, 2)
    tab = Table(displayName="Trades", ref=f"A1:P{end}"); tab.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=True)
    tl.add_table(tab); tl.freeze_panes = "A2"
    for j, w in enumerate([16, 12, 9, 11, 11, 8, 11, 11, 13, 8, 17, 9, 9, 11, 11, 26], 1):
        tl.column_dimensions[get_column_letter(j)].width = w
    tl.conditional_formatting.add(f"M2:M{end}", CellIsRule(operator="equal", formula=['"WIN"'], fill=PatternFill("solid", bgColor="C8EBD2")))
    tl.conditional_formatting.add(f"M2:M{end}", CellIsRule(operator="equal", formula=['"LOSS"'], fill=PatternFill("solid", bgColor="F6D0CC")))
    T = lambda col: f"'Trade Log'!${col}$2:${col}${end}"
    # ---------------------------------------------------------------- Summary (all formulas)
    sm = wb.create_sheet("Summary")
    sm["A1"] = "Performance summary (live formulas over the Trade Log — add rows and they update)"; sm["A1"].font = Font(bold=True, size=13)
    items = [("Starting balance (USD)", C.START_BALANCE), ("Total trades", f"=COUNTA({T('B')})"),
             ("Wins", f'=COUNTIF({T("M")},"WIN")'), ("Losses", f'=COUNTIF({T("M")},"LOSS")'),
             ("Win rate", "=IFERROR(B5/B4,0)"), ("Net profit (USD)", f"=SUM({T('I')})"),
             ("Gross profit", f'=SUMIF({T("I")},">0")'), ("Gross loss", f'=SUMIF({T("I")},"<0")'),
             ("Profit factor", "=IFERROR(B9/ABS(B10),0)"), ("Average win", f'=IFERROR(AVERAGEIF({T("I")},">0"),0)'),
             ("Average loss", f'=IFERROR(AVERAGEIF({T("I")},"<0"),0)'), ("Avg reward:risk (realised)", "=IFERROR(B12/ABS(B13),0)"),
             ("Expectancy per trade (USD)", "=IFERROR(B8/B4,0)"), ("Total pips", f"=SUM({T('J')})"),
             ("Ending balance (USD)", "=B3+B8"), ("Return", "=B17/B3-1"), ("Max drawdown (USD, from Equity sheet)", "=MAX(Equity!D2:D%d)" % (end + 1)),
             ("Max drawdown %", "=IFERROR(B19/MAX(Equity!C2:C%d),0)" % (end + 1))]
    for k, (a, b) in enumerate(items, 3):
        sm.cell(k, 1, a).font = Font(bold=True); c = sm.cell(k, 2, b)
        c.number_format = {"Win rate": "0.0%", "Return": "0.0%", "Max drawdown %": "0.0%"}.get(a, "#,##0.00")
    sm["A22"] = "By pair"; sm["A22"].font = Font(bold=True, size=12)
    _hdr(sm, 23, ["Pair", "Trades", "Wins", "Win rate", "Net P/L (USD)", "Profit factor", "Grade"])
    pairs = sorted(trades.Pair.unique()) if n else []
    for k, p in enumerate(pairs, 24):
        sm.cell(k, 1, p); sm.cell(k, 2, f"=COUNTIF({T('B')},A{k})"); sm.cell(k, 3, f'=COUNTIFS({T("B")},A{k},{T("M")},"WIN")')
        sm.cell(k, 4, f"=IFERROR(C{k}/B{k},0)").number_format = "0.0%"
        sm.cell(k, 5, f"=SUMIF({T('B')},A{k},{T('I')})").number_format = "#,##0.00"
        sm.cell(k, 6, f'=IFERROR(SUMIFS({T("I")},{T("B")},A{k},{T("I")},">0")/ABS(SUMIFS({T("I")},{T("B")},A{k},{T("I")},"<0")),0)').number_format = "0.00"
        sm.cell(k, 7, f"=IFERROR(INDEX(Dashboard!$I$5:$I${last},MATCH(A{k},Dashboard!$B$5:$B${last},0)),\"\")")
    c0 = 24 + len(pairs) + 2
    sm.cell(c0, 1, "By strategy").font = Font(bold=True, size=12)
    _hdr(sm, c0 + 1, ["Strategy", "Trades", "Wins", "Win rate", "Net P/L (USD)", "Profit factor"])
    strats = sorted(trades.Strategy.unique()) if n else []
    for k, s in enumerate(strats, c0 + 2):
        sm.cell(k, 1, s); sm.cell(k, 2, f"=COUNTIF({T('K')},A{k})"); sm.cell(k, 3, f'=COUNTIFS({T("K")},A{k},{T("M")},"WIN")')
        sm.cell(k, 4, f"=IFERROR(C{k}/B{k},0)").number_format = "0.0%"
        sm.cell(k, 5, f"=SUMIF({T('K')},A{k},{T('I')})").number_format = "#,##0.00"
        sm.cell(k, 6, f'=IFERROR(SUMIFS({T("I")},{T("K")},A{k},{T("I")},">0")/ABS(SUMIFS({T("I")},{T("K")},A{k},{T("I")},"<0")),0)').number_format = "0.00"
    sm.column_dimensions["A"].width = 38
    for col in "BCDEFG": sm.column_dimensions[col].width = 15
    # ---------------------------------------------------------------- Equity
    eq = wb.create_sheet("Equity")
    for j, h in enumerate(["#", "Balance after trade", "Running peak", "Drawdown (USD)"], 1): eq.cell(1, j, h).font = Font(bold=True)
    for i in range(2, end + 1):
        eq.cell(i, 1, i - 1)
        eq.cell(i, 2, f"=Summary!$B$3+SUM('Trade Log'!$I$2:$I{i})")
        eq.cell(i, 3, f"=MAX(Summary!$B$3,B{i})" if i == 2 else f"=MAX(C{i - 1},B{i})")
        eq.cell(i, 4, f"=C{i}-B{i}")
    ch = LineChart(); ch.title = "Equity curve (walk-forward OOS portfolio)"; ch.height, ch.width = 8, 18
    ch.add_data(Reference(eq, min_col=2, min_row=1, max_row=end), titles_from_data=True); ch.legend = None
    sm.add_chart(ch, "I3")
    # ---------------------------------------------------------------- Assumptions
    asum = wb.create_sheet("Assumptions & Method")
    lines = ["METHOD", "• Data: broker M15 BID bars, " + f"{C.COST_MODEL} TradeLocker account, warm-up from 2025-10-01, trades only from 2026-01-01.",
             "• Signals use closed bars only; entry at next bar open; HTF (H1/H4) bias shifted one HTF bar; swing pivots confirmed 3 bars late.",
             "• Honest fills: ask/bid sides, slippage, gap-through stops, SL wins ties, TP needs trade-through, flat by 20:45 UTC (no overnight).",
             "• Out-of-sample = anchored monthly walk-forward: each month's strategy/params chosen ONLY from trades already closed before that month (Jun–Dec).",
             "• 5 strategies x 8 exit geometries per pair are tested; selection needs >=25 trades and PF>=1.1 on past data.",
             "• Multiple testing: 'FDR q-value' corrects for scanning many pairs; a pair is only 'Trade' with q<0.25.",
             "", "COST ASSUMPTIONS (estimates, not broker-certified)",
             f"• Spread = one live bid/ask snapshot per pair (floor {C.SPREAD_FLOOR_PIPS} pip), scaled x1.0 liquid hours / x1.3 shoulders / x2.0 night.",
             f"• Commission ${C.COMMISSION_RT_PER_LOT} per lot round-trip. Slippage = max(0.2 pip, 25% of spread). Spread cap: skip if > {int(C.MAX_COST_FRAC*100)}% of stop distance.",
             f"• Portfolio: ${C.START_BALANCE:,.0f} start, {C.RISK_PCT}% risk/trade, max {C.MAX_CONCURRENT} open, max {C.MAX_PER_CURRENCY} same-direction per currency, 2% daily loss stop, 15% drawdown kill-switch.",
             "", "A 60% win rate is a target, not a result. See REPORT.md for what was actually measured."]
    for i, l in enumerate(lines, 1):
        asum.cell(i, 1, l).font = Font(bold=l.isupper() or l.startswith("COST") or l == "METHOD")
    asum.column_dimensions["A"].width = 150
    wb.save(path)


def build_html(rank, summ, trades, path, repl=()):
    data = dict(rank=json.loads(rank.replace({np.nan: None, np.inf: None}).to_json(orient="records")),
                eq=[round(float(x), 2) for x in ([C.START_BALANCE] + (C.START_BALANCE + trades.PnL.cumsum()).tolist())] if len(trades) else [],
                summary=summ, model=C.COST_MODEL)
    html = HTML.replace("__DATA__", json.dumps(data, default=str))
    for a, b in repl: html = html.replace(a, b)
    open(path, "w").write(html)


HTML = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Forex Intelligence — Pair Ranking</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--ink:#16202b;--mut:#5d6b7a;--line:#e3e7ec;--acc:#2563eb}
@media(prefers-color-scheme:dark){:root{--bg:#0e141b;--card:#151d27;--ink:#e6ebf1;--mut:#93a1b1;--line:#243040;--acc:#6ea0ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
.wrap{max-width:1280px;margin:0 auto;padding:20px}h1{font-size:20px;margin:0 0 4px}.sub{color:var(--mut);margin-bottom:16px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;margin-bottom:16px}
.k{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:12px}.k b{display:block;font-size:20px;font-variant-numeric:tabular-nums}.k span{color:var(--mut);font-size:12px}
.card{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;margin-bottom:16px}
.banner{border-left:4px solid #d97706;background:var(--card);padding:10px 14px;border-radius:6px;margin-bottom:16px;border:1px solid var(--line);border-left-width:4px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}th,td{padding:7px 8px;border-bottom:1px solid var(--line);text-align:right;white-space:nowrap}
th{cursor:pointer;color:var(--mut);font-weight:600;font-size:12px;position:sticky;top:0;background:var(--card)}th:hover{color:var(--ink)}
td:nth-child(2),td:nth-child(3),th:nth-child(2),th:nth-child(3){text-align:left}.sc{overflow:auto;max-height:560px}
.g{display:inline-block;min-width:30px;text-align:center;border-radius:6px;padding:1px 6px;color:#fff;font-weight:700}
.s{padding:1px 8px;border-radius:10px;font-size:12px;font-weight:600}.Trade{background:#c8ebd2;color:#14532d}.Watch{background:#fff1c2;color:#7a5200}.Avoid{background:#f6d0cc;color:#7f1d1d}
.pos{color:#15803d}.neg{color:#b91c1c}select,input{background:var(--card);color:var(--ink);border:1px solid var(--line);border-radius:6px;padding:5px 8px}
.tools{display:flex;gap:8px;margin-bottom:10px;flex-wrap:wrap}svg{width:100%;height:220px}
</style></head><body><div class="wrap">
<h1>Forex Intelligence — Pair Grading &amp; Ranking</h1>
<div class="sub" id="sub"></div><div class="banner" id="banner"></div><div class="kpis" id="kpis"></div>
<div class="card"><b>Walk-forward portfolio equity (out-of-sample, compounding)</b><svg id="eq" viewBox="0 0 800 220" preserveAspectRatio="none"></svg><div class="sub" id="eqc"></div></div>
<div class="card"><div class="tools"><input id="q" placeholder="Filter pair…"><select id="st"><option value="">All statuses</option><option>Trade</option><option>Watch</option><option>Avoid</option></select>
<select id="gr"><option value="">All grades</option></select></div><div class="sc"><table id="t"><thead></thead><tbody></tbody></table></div></div>
<div class="sub">Out-of-sample = strategy chosen from earlier data only (anchored monthly walk-forward). IS = in-sample, optimistic. Costs are modelled estimates.</div>
</div><script>
const D=__DATA__;const GC={"A+":"#1b7f4b","A":"#2e9e5e","B+":"#7fbf6a","B":"#b5d96b","C+":"#d9b72f","C":"#e09a36","D":"#e8864a","F":"#d6504a"};
const cols=[["#",(r,i)=>i+1],["Pair",r=>r.pair],["Strategy",r=>r.deploy_config&&r.deploy_config!="-"?r.deploy_config.split("|")[0]:"none validated"],
["Win rate",r=>r.oos_wr,v=>v==null?"–":(v*100).toFixed(1)+"%"],["PF",r=>r.oos_pf,v=>v==null?"–":v.toFixed(2),pf=>pf==null?"":pf>=1.15?"pos":pf<1?"neg":""],
["Max DD (R)",r=>r.oos_maxdd,v=>v==null?"–":v.toFixed(1)],["Avg R:R",r=>r.oos_rr,v=>v==null?"–":v.toFixed(2)],["Trades",r=>r.oos_n],
["Grade",r=>r.grade,v=>`<span class="g" style="background:${GC[v]}">${v}</span>`],["Confidence",r=>r.prob_edge,v=>v==null?"–":(v*100).toFixed(0)+"%"],
["Condition",r=>r.market_condition],["Status",r=>r.status,v=>`<span class="s ${v}">${v}</span>`],["Exp (R)",r=>r.oos_exp,v=>v==null?"–":v.toFixed(3),v=>v>0?"pos":v<0?"neg":""],
["IS trades",r=>r.is_n],["IS win rate",r=>r.is_wr,v=>v==null?"–":(v*100).toFixed(1)+"%"],["IS PF",r=>r.is_pf,v=>v==null?"–":v.toFixed(2)],["q-value",r=>r.q_value,v=>v==null?"–":v.toFixed(2)],["Spread (pips)",r=>r.spread_pips,v=>v.toFixed(2)]];
let sk=null,sd=1;const th=document.querySelector("#t thead");th.innerHTML="<tr>"+cols.map((c,i)=>`<th data-i="${i}">${c[0]}</th>`).join("")+"</tr>";
th.onclick=e=>{const i=e.target.dataset.i;if(i==null)return;sd=sk==i?-sd:1;sk=+i;draw()};
const gs=[...new Set(D.rank.map(r=>r.grade))];document.getElementById("gr").innerHTML+=gs.map(g=>`<option>${g}</option>`).join("");
function draw(){let rows=D.rank.map((r,i)=>({r,i}));const q=document.getElementById("q").value.toUpperCase(),s=document.getElementById("st").value,g=document.getElementById("gr").value;
rows=rows.filter(x=>x.r.pair.includes(q)&&(!s||x.r.status==s)&&(!g||x.r.grade==g));
if(sk!=null&&sk>0)rows.sort((a,b)=>{const x=cols[sk][1](a.r,a.i),y=cols[sk][1](b.r,b.i);return(x==null)-(y==null)||(x>y?1:x<y?-1:0)*sd});
document.querySelector("#t tbody").innerHTML=rows.map(({r,i})=>"<tr>"+cols.map(c=>{const v=c[1](r,i);const f=c[2]?c[2](v):(v==null?"–":v);const k=c[3]?c[3](v):"";return`<td class="${k}">${f}</td>`}).join("")+"</tr>").join("")}
["q","st","gr"].forEach(i=>document.getElementById(i).oninput=draw);draw();
const S=D.summary,P=S.wf_pooled||{},PF=S.portfolio_all_wf||{};
document.getElementById("sub").textContent=`${S.n_pairs} pairs scanned · ${S.cost_model} account costs · Jan 1 – Dec 21, 2026 · ${S.n_simulated.toLocaleString()} simulated trades`;
const f=(v,d=2)=>v==null?"–":(+v).toFixed(d);
document.getElementById("kpis").innerHTML=[["OOS trades (all pairs)",P.n],["OOS win rate",P.wr==null?"–":(P.wr*100).toFixed(1)+"%"],["OOS profit factor",f(P.pf)],["OOS expectancy (R)",f(P.exp,3)],
["Portfolio return",PF.final_balance?((PF.final_balance/PF.start-1)*100).toFixed(1)+"%":"–"],["Pairs rated Trade",D.rank.filter(r=>r.status=="Trade").length]].map(([a,b])=>`<div class="k"><b>${b}</b><span>${a}</span></div>`).join("");
const tgt=P.wr!=null&&P.wr>=0.6&&P.pf>1;document.getElementById("banner").innerHTML=`<b>${tgt?"60% target met out-of-sample.":"60% win-rate target NOT demonstrated."}</b> Pooled out-of-sample win rate ${P.wr==null?"–":(P.wr*100).toFixed(1)+"%"}, profit factor ${f(P.pf)}. A high win rate without a profit factor above 1 loses money after costs.`;
(function(){const e=D.eq;if(!e.length)return;const w=800,h=220,mn=Math.min(...e),mx=Math.max(...e),x=i=>i/(e.length-1)*w,y=v=>h-12-(v-mn)/((mx-mn)||1)*(h-24);
const p=e.map((v,i)=>(i?"L":"M")+x(i).toFixed(1)+","+y(v).toFixed(1)).join("");const base=y(e[0]);
document.getElementById("eq").innerHTML=`<line x1="0" x2="${w}" y1="${base}" y2="${base}" stroke="#8884" stroke-dasharray="4"/><path d="${p}" fill="none" stroke="var(--acc)" stroke-width="2" vector-effect="non-scaling-stroke"/>
`;document.getElementById("eqc").textContent=`start ${e[0].toLocaleString()} · low ${mn.toFixed(0)} · high ${mx.toFixed(0)} · end ${e[e.length-1].toFixed(0)} (${e.length-1} trades)`})();
</script></body></html>"""


def build_report(rank, summ, path):
    P = summ.get("wf_pooled") or {}; PF = summ.get("portfolio_all_wf") or {}
    fm = lambda v, d=2: "n/a" if v is None else f"{v:.{d}f}"
    ok = P.get("wr") is not None and P["wr"] >= 0.60 and (P.get("pf") or 0) > 1.0
    top = rank.head(10)
    L = [f"# Forex Intelligence System — Research Report", "",
         f"*Data: TradeLocker ({C.COST_MODEL} account), M15 bid bars, Jan 1 – Dec 21 2026, {summ['n_pairs']} tradable pairs. "
         f"Generated by `python -m forex_ai.research` then `python -m forex_ai.reports`.*", "",
         "## Bottom line", ""]
    if ok:
        L.append(f"Pooled out-of-sample win rate **{P['wr']*100:.1f}%** with profit factor **{fm(P['pf'])}**. The 60% target was met out-of-sample on this data; treat it as a hypothesis to confirm on forward demo trading.")
    else:
        L.append(f"**The 60% win-rate target was not demonstrated.** Pooled out-of-sample over {P.get('n', 0)} trades: win rate "
                 f"**{fm((P.get('wr') or 0)*100, 1)}%**, profit factor **{fm(P.get('pf'))}**, expectancy **{fm(P.get('exp'), 3)}R** per trade after costs.")
        if (P.get("pf") or 0) <= 1.0:
            L.append("Across the whole scan there is **no validated, tradable edge** after realistic spreads, slippage and commission. The system therefore defaults to *standing aside*.")
    L += ["", "### Why in-sample numbers differ", "Choosing the best of 40 strategy/exit combinations per pair on the same data always yields attractive in-sample win rates and profit factors. "
          "They are shown in the dashboard as *IS* columns for transparency but are not evidence of edge. Only the walk-forward columns are.", "",
          "## Method", "",
          "- 5 strategies (liquidity-sweep reclaim, FVG/order-block retest, Asian-range session breakout, Bollinger mean reversion, EMA trend pullback) × 8 exit geometries, per pair, with BOS/CHoCH structure, H1/H4 bias, premium/discount, Fibonacci depth, session, ATR/ADX regime features.",
          "- Honest fills: bid/ask sides, slippage, gap-through stops, stop wins same-bar ties, TP needs trade-through, flat by 20:45 UTC (no overnight).",
          "- Out-of-sample: anchored **monthly walk-forward** (Jun–Dec). Each month's strategy is chosen *only* from trades already closed before the month.",
          "- Multiple testing: Benjamini–Hochberg q-values across all pairs; 'Trade' status requires q < 0.25.", "",
          "## Top 10 pairs (by composite score; win rate is only 10% of it)", "",
          "| Pair | Deploy strategy | OOS trades | Win % | PF | Exp (R) | Max DD (R) | Grade | q | Status |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in top.itertuples():
        L.append(f"| {r.pair} | {strat_name(r.deploy_config)} | {int(r.oos_n)} | {fm(r.oos_wr*100 if r.oos_n else None,1)} | {fm(r.oos_pf)} | {fm(r.oos_exp,3)} | {fm(r.oos_maxdd,1)} | {r.grade} | {fm(r.q_value)} | {r.status} |")
    best = rank.iloc[0]
    L += ["", "## Best-performing pair", "",
          f"**{best.pair}** ranks first (score {best.score}, grade {best.grade}, status **{best.status}**) with strategy **{strat_name(best.deploy_config)}** "
          f"(config `{best.deploy_config}`): OOS {int(best.oos_n)} trades, win rate {fm(best.oos_wr*100,1)}%, PF {fm(best.oos_pf)}, expectancy {fm(best.oos_exp,3)}R, "
          f"max drawdown {fm(best.oos_maxdd,1)}R, FDR q-value {fm(best.q_value)}."]
    hp = os.path.join(C.RESULTS, "holdout_2024_2025.json")
    if os.path.exists(hp):
        H = json.load(open(hp))
        if best.pair in H:
            v = H[best.pair]
            L.append(f"**But it failed the backward holdout:** on 2024-03→2025-09 the frozen config gave {int(v['n'])} trades, PF {fm(v['pf'])}, expectancy {fm(v['exp'],3)}R. "
                     "The strong 2026 walk-forward result is consistent with luck (FDR q = 1.0 after scanning all pairs). **No pair is validated for live trading.**")
    if best.status != "Trade": L.append(f"It does **not** clear the 'Trade' bar (needs grade ≥ B, OOS PF ≥ 1.15, ≥ 20 OOS trades, q < 0.25) — treat as watch-list / paper only.")
    L += ["", "## Portfolio simulation (all walk-forward trades)", ""]
    if PF:
        L.append(f"Start ${PF['start']:,.0f} → end **${PF['final_balance']:,.0f}** over {PF['trades']} trades at {C.RISK_PCT}% risk/trade (win rate {fm((PF.get('wr') or 0)*100,1)}%, PF {fm(PF.get('pf'))}, max DD {fm(PF.get('maxdd'),1)}R"
                 + (", kill-switch triggered" if PF.get("halted") else "") + ").")
    if summ.get("portfolio_trade_status_posthoc"):
        p2 = summ["portfolio_trade_status_posthoc"]
        L.append(f"*Post-hoc (selected using the same OOS results, so optimistic):* pairs rated Trade {p2['pairs']} → ${p2['final_balance']:,.0f}.")
    L += ["", "## Stress tests (spreads widened; full re-selection)", ""]
    for k, v in (summ.get("stress") or {}).items():
        L.append(f"- {k}: " + ("no pair qualified" if not v else f"{v['n']} OOS trades, win {fm(v['wr']*100,1)}%, PF {fm(v['pf'])}, exp {fm(v['exp'],3)}R"))
    ho = os.path.join(C.RESULTS, "holdout_2024_2025.json")
    if os.path.exists(ho):
        H = json.load(open(ho))
        L += ["", "## Pre-registered backward holdout (2024-03 → 2025-09, never used for selection)", "",
              "The leading pairs' *frozen* deployment configs were re-run on earlier data. A real edge should survive; noise should not.", "",
              "| Pair | Config | Trades | Win % | PF | Exp (R) | p-value |", "|---|---|---|---|---|---|---|"]
        for k, v in H.items():
            L.append(f"| {k} | `{v['config']}` | {int(v['n'])} | {fm(v['wr']*100,1)} | {fm(v['pf'])} | {fm(v['exp'],3)} | {fm(v['p'],3)} |")
    dg = os.path.join(C.ROOT, "results", "diagnostics.json"); ex = os.path.join(C.ROOT, "results_ext", "summary.json"); fs = os.path.join(C.ROOT, "results_ext", "factor_study.csv")
    L += ["", "## Attempts to raise profit factor (all measured, none succeeded)", ""]
    if os.path.exists(ex):
        E = json.load(open(ex))["wf_pooled"]
        L.append(f"1. **Longer validation window** (Mar 2024 – Dec 2026, ~22 months walk-forward, 45 pairs): {E['n']} OOS trades, win {E['wr']*100:.1f}%, PF **{E['pf']:.2f}**, exp {E['exp']:.3f}R. More data confirmed the 2026 result; it did not rescue it.")
    if os.path.exists(dg):
        D = json.load(open(dg)); R_ = D["random"]
        L.append(f"2. **Random-entry baseline** (same exits, same costs, {R_['n']:,} trades): net {R_['net']:.3f}R, gross {R_['gross']:.3f}R, cost {R_['cost']:.3f}R/trade, PF {R_['pf']:.2f}. "
                 "Gross (pre-cost) expectancy of every strategy: " + ", ".join(f"{k} {v['gross']:+.3f}R" for k, v in D["strategies"].items()) +
                 ". **None beats random entries before costs**, and costs (~0.1R/trade) turn a zero-edge system negative. Exit tuning cannot fix a missing signal.")
        cg = D.get("cost_gate_extended_walkforward", {})
        L.append("3. **Stricter cost gate** (skip trades whose spread exceeds X% of the stop): " + "; ".join(f"{k}: PF {v['pf']:.2f} on {v['n']} trades" for k, v in cg.items()) + ". Fewer, cheaper trades lose less but never reach PF > 1.")
    if os.path.exists(fs):
        F = pd.read_csv(fs)
        L.append("4. **Pre-registered intraday factor study** (5 factors, 2 signs, discovery 2024-25 → replication 2026, gross move vs modelled cost): no factor passed the replication gate; "
                 f"largest replication |t| = {F[F.period.str.startswith('rep')].t_daily.abs().max():.1f} (prev-day reversal), but its discovery t was only {F[(F.factor=='prevday_mom')&F.period.str.startswith('disc')].t_daily.iloc[0]:.1f} and it was unstable year to year. Not tradable.")
    L.append("5. ML meta-filter (below) improves loss rate but not to profitability.")
    L += ["", "**Conclusion:** raising profit factor *above 1* requires a genuine predictive signal; none of the tested strategies, filters, exit geometries or intraday factors provides one on these 45 pairs with this broker's costs. "
          "Forcing a higher PF by further tuning on this data would only be overfitting. The system therefore keeps every pair at Avoid/Watch and trades nothing live."]
    mf = summ.get("meta_filter") or {}
    L += ["", "## ML meta-filter (gradient boosting on setup features)", "",
          f"Trained on trades closed before Sep 1; judged on later walk-forward trades. OOS AUC {fm(mf.get('auc'),3)}; adopted: **{mf.get('adopted')}** — {mf.get('reason')}."]
    L += ["", "## Honest limitations", "",
          "- Bars are BID only; spreads are *modelled* from one live quote snapshot per pair (floored), commission is an assumption. Real costs may differ, especially at news/rollover.",
          "- Walk-forward OOS covers ~7 months (one macro regime). Per-pair samples are small; q-values and the 'Trade' gate exist to limit false positives from scanning many pairs.",
          "- No news filter or swap/rollover costs (positions are intraday). No tick-level path inside an M15 bar: ties resolve against the trade.",
          "- Passing every test here would still only justify **demo forward testing** (≥ 40 trades, PF > 1.2) before any live capital."]
    open(path, "w").write("\n".join(L) + "\n")


def main():
    rank, summ, trades = load()
    build_xlsx(rank, summ, trades, os.path.join(C.RESULTS, "Forex_Trading_Journal.xlsx"))
    build_html(rank, summ, trades, os.path.join(C.RESULTS, "dashboard.html"))
    build_report(rank, summ, os.path.join(C.RESULTS, "REPORT.md"))
    print("wrote xlsx, html, REPORT.md ->", C.RESULTS)


if __name__ == "__main__":
    main()
