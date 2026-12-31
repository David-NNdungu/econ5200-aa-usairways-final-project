"""Consulting dashboard using precomputed estimates and descriptive diagnostics only."""
from pathlib import Path
import json
import numpy as np
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from src.scenarios import scenario

ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'analysis_outputs'
BLUE, NAVY, TEAL, AMBER, GRAY = '#265C9A', '#173652', '#16847C', '#B76A24', '#687785'
st.set_page_config(page_title='Portfolio analytics | David Ndungu', layout='wide', initial_sidebar_state='expanded')
st.markdown("""<style>
.block-container {max-width: 1250px; padding-top: 4rem; padding-bottom: 2rem;}
[data-testid="stMetric"] {border: 1px solid rgba(120,145,166,.26); border-radius: 8px; padding: 14px 16px;}
[data-testid="stMetricValue"] {font-size: 1.65rem;}
h1,h2,h3 {letter-spacing: -.025em;}
[data-testid="stTabs"] button {font-weight: 600; font-size: 1rem;}
</style>""", unsafe_allow_html=True)

view = st.sidebar.radio('Dashboard', ['Treasury portfolio', 'Airline pricing research'], key='dashboard_view')
if view == 'Treasury portfolio':
    from src.treasury import render_treasury
    render_treasury()
    st.stop()

@st.cache_data
def load_evidence():
    return (json.loads((ROOT/'results.json').read_text()),
            json.loads((OUT/'analysis_summary.json').read_text()),
            pd.read_csv(OUT/'event_study.csv'), pd.read_csv(OUT/'quarterly_fares.csv'),
            pd.read_csv(OUT/'sensitivity_results.csv'), pd.read_csv(OUT/'naive_adjusted_comparison.csv'))

r, audit, event, quarterly, robust, naive = load_evidence()
baseline = scenario(r)
extended = r['sensitivity_bound']['extended_row']
robust = pd.concat([robust, pd.DataFrame([extended])], ignore_index=True)

def format_fig(fig, *, height=385, x_title=None, y_title=None, legend=True, left=15):
    fig.update_layout(template='plotly_white', height=height, font=dict(family='Arial', color=NAVY, size=13),
                      margin=dict(l=left, r=28, t=20, b=55), showlegend=legend,
                      legend=dict(orientation='h', x=0, y=-.20, font=dict(size=11)),
                      hoverlabel=dict(bgcolor='white', font_color=NAVY),
                      xaxis_title=x_title, yaxis_title=y_title,
                      paper_bgcolor='rgba(0,0,0,0)')
    fig.update_xaxes(gridcolor='#E8EEF3', zeroline=False)
    fig.update_yaxes(gridcolor='#E8EEF3', zeroline=False)
    return fig

def interval_plot(df, labels, height=420):
    colors = [BLUE if i == 0 else TEAL if row['95% low'] > 0 else AMBER if row['95% high'] < 0 else GRAY
              for i, (_, row) in enumerate(df.iterrows())]
    f = go.Figure(go.Scatter(x=df['Effect %'], y=labels, mode='markers',
        marker=dict(size=10,color=colors), error_x=dict(type='data', symmetric=False,
        array=df['95% high']-df['Effect %'], arrayminus=df['Effect %']-df['95% low'], color=GRAY, thickness=1.6),
        customdata=np.column_stack([df['95% low'],df['95% high'],df['Rows'],df['Routes']]),
        hovertemplate='%{y}<br>Estimate: %{x:+.2f}%<br>95% CI: [%{customdata[0]:+.2f}%, %{customdata[1]:+.2f}%]<br>Rows: %{customdata[2]:,.0f}<br>Routes: %{customdata[3]:,.0f}<extra></extra>'))
    f.add_vline(x=0,line_color=GRAY,line_dash='dot')
    f.add_vline(x=r['decision_threshold_pct'],line_color=AMBER,line_dash='dash',annotation_text='5% illustrative review trigger',annotation_position='top left')
    f.update_yaxes(autorange='reversed', automargin=True)
    f.update_xaxes(ticksuffix='%')
    return format_fig(f,height=height,x_title='Estimated fare-proxy change (%)',legend=False,left=20)

st.caption('ECON 5200  |  American Airlines–US Airways  |  David Njihia Ndungu  |  December 2026')
st.title('Airline pricing and market performance research')
st.markdown('**Historical pricing analysis** · Selected domestic route markets, 2011–2012 and 2014–2016')
k1,k2,k3,k4 = st.columns(4)
k1.metric('Baseline DiD estimate', f"{baseline['effect_pct']:+.2f}%")
k2.metric('95% route-clustered interval', f"{baseline['low_pct']:+.2f}% to {baseline['high_pct']:+.2f}%")
k3.metric('Pre-merger overlap routes', f"{audit['treated_routes']:,}")
k4.metric('Joint pretrend test p-value', f"{audit['pretest_p']:.5f}")
st.warning('The baseline does not establish that the merger lowered fares. Pretrends reject parallel trends, passenger weights are unvalidated, and alternative specifications materially change the estimate.')
st.markdown('**Recommendation:** Maintain targeted fare and entry monitoring on overlap routes; validate passenger-weighted fares, carrier affiliations and comparison trends before a formal 5% review determination. The 5% trigger is illustrative, not a legal standard.')

with st.sidebar:
    st.header('Test your assumptions')
    st.caption('Controls update the scenario and its conditional interval, not the original estimates.')
    bias = st.slider('Assumed upward bias in the estimate (log points)',-5.0,5.0,0.0,.25,key='bias',
        help='Positive = fitted estimate is too high. Subtract bias/100 from the log coefficient and both interval endpoints.')
    reference = st.number_input('Illustrative no-merger fare ($)',min_value=1.0,max_value=1500.0,value=200.0,step=10.0,key='reference',
        help='An arithmetic reference chosen by the user, not an estimated route fare.')
    threshold = st.slider('Fare increase that would trigger review (%)',0.0,15.0,5.0,.5,key='threshold',
        help='An illustrative decision threshold, not a legal standard.')
    st.divider()
    st.caption('Data: BTS DB1B-derived panel. Route-quarter observations receive equal weight; carrier fares are not passenger weighted.')
    st.link_button('View methodology and source code','https://github.com/David-NNdungu/econ5200-aa-usairways-final-project')

s = scenario(r,bias,reference,threshold)
tab_s,tab_e,tab_r,tab_d = st.tabs(['Scenario simulator','Merger impact','Robustness & identification','Recommendation'])
with tab_s:
    st.header('Vary hidden bias and see how the fare estimate and interval respond')
    c1,c2,c3 = st.columns(3)
    c1.metric('Scenario fare-proxy effect', f"{s['effect_pct']:+.2f}%")
    c2.metric('95% conditional interval', f"[{s['low_pct']:+.2f}%, {s['high_pct']:+.2f}%]")
    c3.metric('Illustrative fare under this effect', f"${s['counterfactual_fare']:.2f}")
    st.write(f"At a **${reference:.2f}** no-merger reference fare and **{bias:+.2f} log points** of assumed upward bias, the implied fare is **${s['counterfactual_fare']:.2f}** (conditional interval **${s['fare_low']:.2f} to ${s['fare_high']:.2f}**).")
    st.info(s['assessment']+' This comparison is conditional on the chosen assumptions; it does not establish a causal or policy determination.')
    grid=np.linspace(-5,5,101)
    values=[scenario(r,float(b),reference,threshold) for b in grid]
    fig=go.Figure()
    fig.add_trace(go.Scatter(x=grid,y=[x['high_pct'] for x in values],mode='lines',line={'width':0},showlegend=False,hoverinfo='skip'))
    fig.add_trace(go.Scatter(x=grid,y=[x['low_pct'] for x in values],mode='lines',line={'width':0},fill='tonexty',fillcolor='rgba(38,92,154,.18)',name='95% conditional interval'))
    fig.add_trace(go.Scatter(x=grid,y=[x['effect_pct'] for x in values],mode='lines',line={'color':BLUE,'width':3},name='Scenario effect'))
    fig.add_trace(go.Scatter(x=[bias],y=[s['effect_pct']],mode='markers',marker={'size':13,'color':AMBER},name='Selected assumption'))
    fig.add_hline(y=0,line_color=GRAY,line_dash='dot')
    fig.add_hline(y=threshold,line_color=AMBER,line_dash='dash',annotation_text='Selected review threshold')
    fig.update_yaxes(ticksuffix='%')
    st.plotly_chart(format_fig(fig,height=390,x_title='Assumed upward bias (log points)',y_title='Fare-proxy effect (%)'),width='stretch',key='scenario_plot')
    st.caption('The same bias is subtracted from the fitted log effect and its saved confidence endpoints, then exponentiated. The interval is conditional on fixed bias and reference-fare assumptions; it does not include uncertainty about either.')
    st.download_button('Download scenario assumptions and outputs',json.dumps({'assumed_bias_log_points':bias,'reference_fare':reference,'threshold_pct':threshold,**s},indent=2),file_name='fare_scenario.json',mime='application/json')

with tab_e:
    st.header('Overlap fares were higher before the merger, and both groups changed afterward')
    fig=go.Figure()
    for treated,label,color in [(0,'Comparison routes',GRAY),(1,'Overlap routes',BLUE)]:
        d=quarterly[quarterly.treated==treated].set_index('t').reindex(range(24))
        fig.add_trace(go.Scatter(x=list(range(24)),y=d.mean_fare,mode='lines+markers',connectgaps=False,line=dict(color=color,width=2.5),marker=dict(size=5),name=label,
            customdata=d.route_quarters,hovertemplate='Mean carrier-fare proxy: $%{y:.2f}<br>Route-quarters: %{customdata:,.0f}<extra>%{fullData.name}</extra>'))
    fig.add_vrect(x0=7.5,x1=11.5,fillcolor='#D8DFE5',opacity=.45,line_width=0,annotation_text='2013 excluded')
    fig.update_xaxes(tickvals=[0,4,8,12,16,20,23],ticktext=['2011Q1','2012Q1','2013Q1','2014Q1','2015Q1','2016Q1','2016Q4'])
    fig.update_yaxes(tickprefix='$')
    st.plotly_chart(format_fig(fig,y_title='Mean carrier-fare proxy ($)'),width='stretch',key='trend_plot')
    st.caption('Descriptive means of observed route-quarter fare proxies in the estimation sample, not a constant-composition passenger-weighted fare series or an identified counterfactual.')
    st.header('Pre-merger differences undermine a causal reading of the event study')
    fig=go.Figure()
    for label,d,color in [('Pre-merger',event[event.t<8],GRAY),('Post-merger',event[event.t>=12],BLUE)]:
        fig.add_trace(go.Scatter(x=d.t,y=d['Effect %'],mode='markers',name=label,marker=dict(color=color,size=9),
          error_y=dict(type='data',symmetric=False,array=d['95% high']-d['Effect %'],arrayminus=d['Effect %']-d['95% low'],color=color,thickness=1.5),
          customdata=np.column_stack([d.period,d['95% low'],d['95% high']]),
          hovertemplate='%{customdata[0]}<br>%{y:+.2f}%<br>95% CI: [%{customdata[1]:+.2f}%, %{customdata[2]:+.2f}%]<extra></extra>'))
    fig.add_hline(y=0,line_color=GRAY,line_dash='dot')
    fig.add_vrect(x0=7.5,x1=11.5,fillcolor='#D8DFE5',opacity=.45,line_width=0,annotation_text='2013 excluded')
    fig.update_xaxes(tickvals=[0,4,7,12,16,20,23],ticktext=['2011Q1','2012Q1','2012Q4','2014Q1','2015Q1','2016Q1','2016Q4'])
    fig.update_yaxes(ticksuffix='%')
    st.plotly_chart(format_fig(fig,y_title='Change relative to 2012Q4 (%)'),width='stretch',key='event_plot')
    st.caption('2012Q4 is the normalized reference, not an estimated zero with zero uncertainty. Other intervals are pointwise 95% route-clustered intervals; the joint pre-period test rejects (p = 0.00050). No estimates are drawn for 2013.')

with tab_r:
    st.header('Adjusting for comparison routes reverses the naive before–after finding')
    st.plotly_chart(interval_plot(naive,['Overlap before/after','Overlap + route FE','Pooled DiD','DiD + route FE','DiD + route & quarter FE'],340),width='stretch',key='naive_plot')
    st.caption('The raw +2.59% overlap before/after change is not a merger effect. The baseline adjusted estimate is −0.89% (95% CI −2.80% to +1.06%).')
    st.header('Alternative specifications change the sign and their intervals reach above the review threshold')
    labs=['Baseline','Balanced panel','Persistent overlap','Median carrier fare','Common support','Group-specific trend','Two-way clustered SE','Pre-characteristics × post']
    st.plotly_chart(interval_plot(robust,labs,470),width='stretch',key='robust_plot')
    st.caption('Specifications differ in sample, estimand, controls or covariance method. They are not interchangeable causal estimates; the 5% trigger is illustrative.')
    left,right=st.columns(2)
    with left:
        st.subheader('Placebo rejects before the merger')
        st.metric('2012 versus 2011 placebo',f"{audit['placebo']['Effect %']:+.2f}%")
        st.caption(f"95% CI [{audit['placebo']['95% low']:+.2f}%, {audit['placebo']['95% high']:+.2f}%]; p = {audit['placebo']['p value']:.4f}.")
    with right:
        st.subheader('Modest confounding can erase the point estimate')
        st.metric('Equal-strength robustness value',f"{100*r['robustness_value']:.2f}%")
        st.caption(f"Conventional OLS residual geometry; not clustered significance. Baseline distance × post suggests a potential bias bound {r['strongest_benchmark']['Bound / abs(beta)']:.2f}× the baseline point estimate if confounding aligns adversely.")
    with st.expander('Inspect all robustness estimates'):
        st.dataframe(robust[['Specification','Effect %','95% low','95% high','Routes','Rows']].round(2),hide_index=True,width='stretch')
        st.download_button('Download robustness estimates',robust.to_csv(index=False),'robustness.csv','text/csv')

with tab_d:
    st.header('Monitor the overlap routes rather than declaring harm or clearance from this model')
    st.markdown('**1. Maintain targeted monitoring.** The baseline interval is below the illustrative 5% trigger, but the pre-characteristic sensitivity is +3.94% (95% CI +1.11% to +6.84%). The evidence is not strong enough to confidently rule out material harm.')
    st.markdown('**2. Repair fare measurement.** Rebuild passenger-weighted numerators and denominators from raw DB1B ticket records and validate traffic screens and carrier affiliations.')
    st.markdown('**3. Strengthen the comparison design.** Extend the pre-period, assess comparable demand and network shocks, revisit route exposure and spillovers, and rerun inference after the data repairs.')
    st.subheader('Specific identification threats remain unresolved')
    threats=pd.DataFrame([
      ('Differential demand or fuel shocks','Potential upward bias if overlap fares would have grown faster without merger; otherwise uncertain.','Quarter and route fixed effects, lead test, placebo, pre-characteristic interactions.'),
      ('Fare measurement and airline codes','Unknown: small-carrier fares or code entry/exit can move equal-weight proxy independently of passenger fares.','Median-fare sensitivity; raw weights and affiliations still need reconstruction.'),
      ('Comparison spillovers and selection','Upward or downward; merger-related movements in comparison fares or surviving-route composition.','Pre-period support restriction, persistent overlap, balanced panel; none fixes all threats.'),
      ('Common timing and network dependence','Potentially understated uncertainty; remedies and merger cannot be separated.','Route and two-way clustered SE; 2013 excluded.')],
      columns=['Threat','Potential bias direction','What was checked / what remains'])
    st.dataframe(threats,hide_index=True,width='stretch')
    st.markdown(f"**Scope:** {audit['retained_rows']:,} route-quarters across {audit['routes']:,} routes ({audit['treated_routes']:,} overlap, {audit['comparison_routes']:,} comparison). Treatment is fixed from pre-merger AA–US carrier-code presence. Data cover 2011–2012 and 2014–2016; 2013 is excluded. The merger and remedies are evaluated jointly.")
    st.caption('Source: BTS DB1B-derived analysis panel; saved results and reproducibility instructions are in the linked repository. All charts read precomputed data; the dashboard never refits a model.')
