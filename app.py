"""Streamlit prototype. Reads saved results; never fits or refits a model."""
from pathlib import Path
import json
import numpy as np
import plotly.graph_objects as go
import streamlit as st
from src.scenarios import scenario

ROOT=Path(__file__).resolve().parent
r=json.loads((ROOT/'results.json').read_text())
st.set_page_config(page_title='Airline merger: fare scenarios',layout='wide')
st.title('Airline merger: what would hidden bias change?')
st.caption('American-US Airways merger | Selected routes | Preliminary fare-proxy analysis')
st.warning('The pre-merger trend test rejects comparable trends, and passenger weighting is unresolved. These are conditional scenarios, not established causal fare predictions.')
with st.sidebar:
    st.header('Your assumptions')
    bias=st.slider('Assumed upward bias in the estimate (log points)',-5.0,5.0,0.0,.25,key='bias',
                   help='Positive values mean the fitted effect is too high. We subtract bias/100 from the log coefficient. Negative values mean it is too low.')
    reference=st.number_input('Illustrative no-merger fare ($)',min_value=1.0,max_value=1500.0,value=200.0,step=10.0,key='reference',
                              help='A scenario chosen by you, not an estimated route fare. Applying the pooled log proxy to a dollar amount is illustrative.')
    threshold=st.slider('Fare increase that would trigger review (%)',0.0,15.0,5.0,.5,key='threshold')
s=scenario(r,bias,reference,threshold)
c1,c2,c3=st.columns(3)
c1.metric('Scenario fare-proxy effect',f"{s['effect_pct']:+.2f}%")
c2.metric('95% conditional interval',f"[{s['low_pct']:+.2f}%, {s['high_pct']:+.2f}%]")
c3.metric('Illustrative fare under this effect',f"${s['counterfactual_fare']:.2f}")
st.write(f"With an illustrative no-merger fare of **${reference:.2f}** and assumed bias of **{bias:+.2f} log points**, the implied fare is **${s['counterfactual_fare']:.2f}** (conditional interval **${s['fare_low']:.2f} to ${s['fare_high']:.2f}**).")
st.info(s['assessment']+' This arithmetic comparison does not validate the design or establish a monitoring decision.')
grid=np.linspace(-5,5,101)
values=[scenario(r,float(b),reference,threshold) for b in grid]
fig=go.Figure()
fig.add_trace(go.Scatter(x=grid,y=[x['high_pct'] for x in values],mode='lines',line={'width':0},showlegend=False,hoverinfo='skip'))
fig.add_trace(go.Scatter(x=grid,y=[x['low_pct'] for x in values],mode='lines',line={'width':0},fill='tonexty',fillcolor='rgba(36,106,153,.18)',name='95% conditional interval'))
fig.add_trace(go.Scatter(x=grid,y=[x['effect_pct'] for x in values],mode='lines',line={'color':'#246a99'},name='Scenario effect'))
fig.add_trace(go.Scatter(x=[bias],y=[s['effect_pct']],mode='markers',marker={'size':11,'color':'#bb6335'},name='Selected assumption'))
fig.add_hline(y=0,line_color='gray',line_dash='dot')
fig.add_hline(y=threshold,line_color='#bb6335',line_dash='dash',annotation_text='Selected review threshold')
fig.update_layout(title='Effect sensitivity to assumed hidden bias',xaxis_title='Assumed upward bias (log points)',yaxis_title='Fare-proxy effect (%)',template='plotly_white',legend={'orientation':'h','y':-0.22},margin={'b':110})
st.plotly_chart(fig,width='stretch')
with st.expander('How to read this prototype'):
    st.write('The app reads results.json exported by the notebook. It does not fit a model. A positive bias input reduces the fitted log effect; a negative input increases it. Each saved confidence endpoint is shifted by the same assumed bias before exponentiating. The interval treats the selected bias and reference fare as fixed: it does not include uncertainty about those assumptions or repair pretrends, measurement, affiliates, or spillovers.')
    st.write('The reference fare is a transparent arithmetic illustration. It is not a predicted ticket price, passenger-weighted consumer impact, or a forecast for a specific route. The observed treatment is binary merger exposure: this app does not extrapolate a merger dosage or multiply effects across passengers or routes.')
    st.write(f"Saved model: log coefficient {r['estimate']:+.6f}; route-clustered SE {r['se']:.6f}; N = {r['n']:,}; joint lead-test p = {r['pretrend_p']:.5f}.")
st.download_button('Download the scenario assumptions and outputs',json.dumps({'assumed_bias_log_points':bias,'reference_fare':reference,'threshold_pct':threshold,**s},indent=2),file_name='fare_scenario.json',mime='application/json')
