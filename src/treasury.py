"""Illustrative fixed-income treasury portfolio monitor. No Amazon or custodian data."""
import math
from datetime import date
import numpy as np
import pandas as pd

# Fictional holdings: USD par in millions; maturity in whole months; annual coupon/yield.
AS_OF = date(2026, 12, 31)
POSITIONS = [
    ("T01","US Treasury","Treasury bill",20,1,0,4.10,4.00),
    ("T02","US Treasury","Treasury bill",20,3,0,4.15,4.05),
    ("T03","US Treasury","Treasury note",15,12,4.0,4.20,4.10),
    ("T04","US Treasury","Treasury note",10,24,4.25,4.35,4.25),
    ("C01","Issuer A","Commercial paper",12,2,0,4.65,4.45),
    ("C02","Issuer B","Commercial paper",8,3,0,4.80,4.55),
    ("C03","Issuer C","Corporate note",10,18,5.0,5.20,5.00),
    ("C04","Issuer D","Corporate note",5,36,5.25,5.45,5.20),
]
CASH = 12_000_000.0
LIMIT = 15.0
DURATION_LIMIT = 1.0

def present_value(par, months, coupon_pct, yield_pct):
    """Annual effective yield, discrete cash flows; semiannual coupons, prorated stub."""
    if months < 1 or yield_pct <= -100 or par < 0:
        raise ValueError("Invalid bond assumptions")
    times = list(range(6, months, 6)) + [months]
    previous = 0
    pv = 0.0
    for t in times:
        cf = par * coupon_pct/100 * (t-previous)/12
        if t == months: cf += par
        pv += cf / (1+yield_pct/100)**(t/12)
        previous = t
    return pv

def portfolio(rate_bp=0, spread_bp=0):
    rows=[]
    for key, issuer, kind, par_m, months, coupon, yld, prior in POSITIONS:
        par=par_m*1e6
        base=present_value(par,months,coupon,yld)
        prev=present_value(par,months,coupon,prior)
        shocked=present_value(par,months,coupon,yld+rate_bp/100+(spread_bp/100 if issuer!="US Treasury" else 0))
        up=present_value(par,months,coupon,yld+.01)
        down=present_value(par,months,coupon,yld-.01)
        dv01=(down-up)/2
        duration=dv01/(base*.0001)
        rows.append(dict(ID=key,Issuer=issuer,Asset=kind,Par=par,Months=months,Coupon=coupon,Yield=yld,
                         PreviousMV=prev,MV=base,StressedMV=shocked,DV01=dv01,Duration=duration,
                         RepricingPnL=base-prev,StressPnL=shocked-base))
    return pd.DataFrame(rows)

def maturity_date(months):
    return (pd.Timestamp(AS_OF)+pd.DateOffset(months=int(months))).date()

def liquidity(p, cash=CASH, forecast_multiplier=1.0):
    """Maturity principal and coupon cash flows, net of a fictional operating forecast."""
    outflows=np.array([9,14,17,8,7,6],dtype=float)*1e6*forecast_multiplier
    rows=[]; balance=cash
    for month,outflow in enumerate(outflows,1):
        due=p[p.Months==month]
        principal=float(due.Par.sum())
        coupon=0.
        for row in p.itertuples():
            if month < row.Months and month%6==0:
                coupon+=row.Par*row.Coupon/100*.5
            elif month==row.Months:
                coupon+=row.Par*row.Coupon/100*((month-1)%6+1)/12
        opening=balance; balance+=principal+coupon-outflow
        rows.append(dict(Month=str(maturity_date(month)),OpeningCash=opening,Principal=principal,Coupon=coupon,
                         ForecastOutflow=outflow,ClosingCash=balance))
    return pd.DataFrame(rows)

def reconcile(p, tolerance=100.0):
    """Deterministic synthetic custodian snapshot with one price discrepancy and one missing ID."""
    book=p[["ID","Issuer","MV"]].rename(columns={"MV":"BookMV"})
    custody=book[["ID","BookMV"]].rename(columns={"BookMV":"CustodianMV"}).copy()
    custody.loc[custody.ID=="C03","CustodianMV"]+=12500
    custody=custody[custody.ID!="C04"]
    joined=book.merge(custody,on="ID",how="outer",validate="one_to_one",indicator=True)
    joined["Variance"]=joined.CustodianMV-joined.BookMV
    joined["Status"]=np.where(joined["_merge"]!="both","Missing position",
                               np.where(joined.Variance.abs()>tolerance,"Value break","Matched"))
    return joined.drop(columns="_merge")

def metrics(p, cash=CASH):
    total=float(p.MV.sum()+cash)
    benchmark=p[p.Issuer=="US Treasury"]
    benchmark_return=float(benchmark.RepricingPnL.sum()/benchmark.PreviousMV.sum())
    ret=float(p.RepricingPnL.sum()/(p.PreviousMV.sum()+cash))
    return dict(nav=total,yield_pct=float((p.MV*p.Yield).sum()/total),duration=float(p.DV01.sum()/(total*.0001)),
                dv01=float(p.DV01.sum()),return_pct=ret*100,benchmark_pct=benchmark_return*100,
                excess_bp=(ret-benchmark_return)*10000,stress_pnl=float(p.StressPnL.sum()))

def render_treasury():
    import streamlit as st
    import plotly.graph_objects as go
    navy="#173652"; teal="#16847C"; blue="#265C9A"; red="#B74C45"; gray="#8795A3"
    def money(x): return f"{'-' if x < 0 else ''}${abs(x)/1e6:,.2f}M"
    def chart(fig, height=340):
        fig.update_layout(template="plotly_white",height=height,margin=dict(l=15,r=20,t=20,b=40),
                          font=dict(family="Arial",color=navy,size=12),legend=dict(orientation="h",y=-.22),
                          paper_bgcolor="rgba(0,0,0,0)")
        return fig
    st.caption("PORTFOLIO ANALYTICS  |  DAVID NJIHIA NDUNGU  |  ILLUSTRATIVE CASE STUDY")
    st.title("Treasury portfolio monitor")
    st.caption(f"USD fixed income · illustrative snapshot {AS_OF.isoformat()} · modelled positions, not live markets")
    st.info("Independent portfolio project. All holdings, yields, forecasts, limits and custodian records in this view are synthetic. The original BTS airline research remains available as a separate view.")
    with st.sidebar:
        st.header("Scenario assumptions")
        rate=st.slider("Parallel yield shock (bp)",-200,200,100,25,key="tr_rate")
        spread=st.slider("Credit spread shock (bp)",-100,300,50,25,key="tr_credit")
        factor=st.slider("Operating cash outflow multiplier",0.5,2.0,1.0,.1,key="tr_cash")
        limit=st.slider("Non-government issuer limit (% NAV)",5.,30.,LIMIT,1.,key="tr_limit")
        tol=st.number_input("Reconciliation tolerance ($)",min_value=0.,max_value=100000.,value=100.,step=100.,key="tr_tol")
        st.caption("Educational assumptions, not corporate policy.")
    p=portfolio(rate,spread); m=metrics(p); liq=liquidity(p,forecast_multiplier=factor); rec=reconcile(p,tol)
    cov=(CASH+liq.Principal.iloc[:3].sum()+liq.Coupon.iloc[:3].sum())/liq.ForecastOutflow.iloc[:3].sum()
    exp=p.groupby("Issuer",as_index=False).MV.sum(); exp["Weight %"]=exp.MV/m["nav"]*100
    exp["Limit %"]=np.where(exp.Issuer=="US Treasury",np.nan,limit)
    exp["Status"]=np.where(exp.Issuer=="US Treasury","Exempt (assumed)",np.where(exp["Weight %"]>limit,"Breach","Within limit"))
    breaks=rec[rec.Status!="Matched"]; breaches=int((exp.Status=="Breach").sum())
    k=st.columns(4); k[0].metric("Portfolio NAV",money(m["nav"])); k[1].metric("90-day liquidity coverage",f"{cov:.2f}x")
    k[2].metric("Modified duration",f'{m["duration"]:.2f} yrs'); k[3].metric("Stress P&L",money(m["stress_pnl"]))
    a=st.columns(4); a[0].metric("NAV-weighted yield*",f'{m["yield_pct"]:.2f}%')
    a[1].metric("DV01",f'${m["dv01"]:,.0f}/bp'); a[2].metric("Issuer limit breaches",str(breaches)); a[3].metric("Open reconciliation breaks",str(len(breaks)))
    st.caption("*Yield assumes cash earns zero; excludes fees. DV01 is the central finite-difference change for a 1 bp yield move. Liquidity coverage is an illustrative cash forecast ratio, not a regulatory LCR.")
    if cov<1 or breaches or len(breaks) or m["duration"]>DURATION_LIMIT:
        st.warning(f"Control review: {len(breaks)} reconciliation exception(s), {breaches} issuer breach(es); use the tabs below to investigate.")
    overview, liquidity_tab, risk, controls, report = st.tabs(["Positions & performance","Liquidity & maturities","Market & credit risk","Data controls","Committee report"])
    with overview:
        left,right=st.columns([1,1])
        with left:
            st.subheader("Allocation by asset class")
            alloc=p.groupby("Asset").MV.sum(); alloc.loc["Cash"]=CASH
            fig=go.Figure(go.Pie(labels=alloc.index,values=alloc.values,hole=.58,
                marker=dict(colors=[blue,teal,"#8AACCA","#B68D58",gray]),textinfo="percent"))
            st.plotly_chart(chart(fig),width="stretch")
        with right:
            st.subheader("Repricing vs Treasury benchmark")
            st.metric("Excess price return",f'{m["excess_bp"]:+.1f} bp')
            f=go.Figure(go.Bar(x=["Portfolio","Treasury subportfolio"],y=[m["return_pct"],m["benchmark_pct"]],
                              marker_color=[blue,gray],texttemplate="%{y:.3f}%",textposition="outside"))
            f.update_yaxes(ticksuffix="%")
            st.plotly_chart(chart(f,260),width="stretch")
            st.caption("Same holdings, two synthetic yield snapshots; price-only return, excluding coupon accrual and flows. Benchmark is the Treasury subportfolio, not a published index.")
        st.subheader("Position-level valuation")
        show=p[["ID","Issuer","Asset","Months","Par","MV","Yield","Duration","DV01"]].copy()
        show["Maturity"]=show.Months.map(maturity_date).astype(str); show=show.drop(columns="Months")
        st.dataframe(show,hide_index=True,width="stretch",column_config={"Par":st.column_config.NumberColumn(format="dollar"),"MV":st.column_config.NumberColumn(format="dollar"),"DV01":st.column_config.NumberColumn(format="dollar"),"Yield":st.column_config.NumberColumn(format="%.2f%%"),"Duration":st.column_config.NumberColumn(format="%.2f")})
        st.download_button("Export positions (CSV)",p.to_csv(index=False),"treasury_positions.csv","text/csv")
    with liquidity_tab:
        st.subheader("Six-month cash forecast")
        f=go.Figure()
        f.add_bar(x=liq.Month,y=(liq.Principal+liq.Coupon)/1e6,name="Maturities & coupons",marker_color=teal)
        f.add_bar(x=liq.Month,y=-liq.ForecastOutflow/1e6,name="Forecast outflows",marker_color=red)
        f.add_scatter(x=liq.Month,y=liq.ClosingCash/1e6,name="Closing cash",mode="lines+markers",line=dict(color=navy,width=3))
        f.add_hline(y=0,line_dash="dash",line_color=red)
        f.update_yaxes(title="USD millions"); st.plotly_chart(chart(f),width="stretch")
        st.metric("Minimum forecast closing cash",money(float(liq.ClosingCash.min())))
        st.caption("No assumed reinvestment, asset sales, credit lines or funding. Negative cash flags a financing gap. Forecast runs monthly from the fixed case-study date.")
        st.dataframe(liq,hide_index=True,width="stretch"); st.download_button("Export liquidity forecast",liq.to_csv(index=False),"liquidity_forecast.csv","text/csv")
    with risk:
        st.subheader("Rate and spread stress")
        shocks=[(-100,0),(0,0),(100,0),(100,50),(200,150)]
        pnl=[metrics(portfolio(r,s))["stress_pnl"]/1e6 for r,s in shocks]
        f=go.Figure(go.Bar(x=[f"{r:+} / {s:+}" for r,s in shocks],y=pnl,marker_color=[teal if x>=0 else red for x in pnl],
                          texttemplate="%{y:+.2f}",textposition="outside"))
        f.update_yaxes(title="Stress P&L ($M)"); f.update_xaxes(title="Rate / credit spread shock (bp)")
        st.plotly_chart(chart(f),width="stretch")
        st.caption("Exact discounted cash flow repricing under parallel shocks. Credit spreads apply only to non-Treasury securities. This is not a probability forecast.")
        st.subheader("Issuer concentration and limit utilization")
        f=go.Figure(go.Bar(x=exp["Weight %"],y=exp.Issuer,orientation="h",
                          marker_color=[red if x=="Breach" else blue for x in exp.Status]))
        f.add_vline(x=limit,line_dash="dash",line_color=red,annotation_text="Non-government limit")
        f.update_xaxes(ticksuffix="%"); st.plotly_chart(chart(f,300),width="stretch")
        st.caption("US Treasury is exempt from the illustrative single-issuer cap. Cash is included in NAV, not issuer exposures.")
        st.dataframe(exp,hide_index=True,width="stretch")
        st.metric("Duration limit status","Within limit" if m["duration"]<=DURATION_LIMIT else "Breach",help="Illustrative 1.0-year maximum.")
        st.dataframe(p[["ID","Issuer","MV","StressedMV","StressPnL"]],hide_index=True,width="stretch")
    with controls:
        st.subheader("Book-to-custodian reconciliation")
        st.caption("Synthetic independent-style snapshot: C03 carries a deliberate $12,500 valuation discrepancy; C04 is absent. No confidential records or actual custodian feed are used.")
        st.dataframe(rec,hide_index=True,width="stretch")
        st.metric("Matched positions",f'{int((rec.Status=="Matched").sum())} / {len(rec)}')
        st.metric("Absolute valuation variance on matched IDs",f'${rec.Variance.abs().sum():,.0f}')
        st.subheader("Exception queue")
        st.dataframe(breaks,hide_index=True,width="stretch")
        st.download_button("Export reconciliation exceptions",breaks.to_csv(index=False),"reconciliation_exceptions.csv","text/csv")
        checks=[("Unique position keys",bool(p.ID.is_unique)),("Positive market values",bool((p.MV>0).all())),
                ("Finite valuations",bool(np.isfinite(p[["MV","StressedMV"]].to_numpy()).all())),
                ("Liquidity roll-forward",bool(np.allclose(liq.OpeningCash+liq.Principal+liq.Coupon-liq.ForecastOutflow,liq.ClosingCash))),
                ("No unresolved custody breaks",len(breaks)==0)]
        st.dataframe(pd.DataFrame([(n,"PASS" if v else "REVIEW") for n,v in checks],columns=["Control","Status"]),hide_index=True,width="stretch")
    with report:
        st.subheader("Investment committee snapshot")
        report_text=(f"Illustrative treasury portfolio | {AS_OF.isoformat()}\n"
                     f"NAV: {money(m['nav'])}; cash: {money(CASH)}; 90-day forecast coverage: {cov:.2f}x.\n"
                     f"Duration: {m['duration']:.2f} years; DV01: ${m['dv01']:,.0f}/bp.\n"
                     f"Selected rate/spread shock: {rate:+} / {spread:+} bp; stress P&L: {money(m['stress_pnl'])}.\n"
                     f"Open reconciliation exceptions: {len(breaks)}; issuer breaches: {breaches}.\n"
                     f"Minimum forecast cash: {money(float(liq.ClosingCash.min()))}.\n"
                     "Review outstanding exceptions and forecast assumptions before circulation. Synthetic educational case.")
        st.code(report_text,language=None)
        st.download_button("Download committee report",report_text,"committee_report.txt","text/plain")
        st.caption("Deterministic report generation from the same underlying calculations. No live AI service or external API is required.")
        with st.expander("Valuation and controls methodology"):
            st.markdown("**Bond PV** is the sum of contractual coupon and principal cash flows discounted at the assumed annual effective yield. **DV01** uses central differences at ±1 basis point. **Duration** is DV01 divided by market value × 0.0001. **Liquidity coverage** divides opening cash plus first-three-month maturities/coupons by first-three-month forecast outflows. **Reconciliation** joins the two snapshots by security ID and applies the selected dollar tolerance.")
