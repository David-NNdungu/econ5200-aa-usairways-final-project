"""American-US Airways preliminary fare-proxy analysis.

Run: python -m src.analysis --data data/airline_panel.csv
Models are fitted here, never by the Streamlit app.
"""
from pathlib import Path
import argparse, contextlib, io, json
import numpy as np
import pandas as pd
from scipy import stats
from scipy.sparse import csr_matrix, hstack
from scipy.sparse.linalg import lsqr
import statsmodels.api as sm
from linearmodels.panel import PanelOLS


def _run_core(input_path, output_dir):
    # %% Setup
    from pathlib import Path
    import sys, subprocess, importlib.util, hashlib, json, platform
    import numpy as np
    import pandas as pd
    import matplotlib.pyplot as plt
    from scipy import stats
    from linearmodels.panel import PanelOLS
    def display(*args, **kwargs):
        return None
    plt.rcParams.update({'figure.figsize': (10, 4), 'font.size': 10, 'axes.spines.top': False, 'axes.spines.right': False})
    OUTPUT = Path(output_dir)
    OUTPUT.mkdir(exist_ok=True)
    print('Python', platform.python_version())
    import linearmodels
    print('linearmodels', linearmodels.__version__)

    # %% Input and audit
    data_path = Path(input_path)
    if not data_path.exists():
        raise FileNotFoundError(f'Missing input: {data_path}')
    source_hash = hashlib.sha256(data_path.read_bytes()).hexdigest()
    expected_hash = '2d525397a8073eb0c2650b0cc890d027bbf993e15869474e11e1038483596759'
    if source_hash != expected_hash:
        raise ValueError('This is a different input version. Review provenance before estimating.')
    carrier = pd.read_csv(data_path, dtype={'route': str, 'opcarrier': str})
    carrier.columns = carrier.columns.str.strip().str.lower()
    for col in ['route', 'opcarrier']:
        carrier[col] = carrier[col].str.strip().str.upper()
    required = ['route', 'opcarrier', 'year', 'quarter', 'mktfare', 'passengers', 'mktdistance']
    assert not carrier[required].isna().any().any()
    assert not carrier.duplicated(['route', 'opcarrier', 'year', 'quarter']).any()
    assert carrier.year.isin([2011, 2012, 2014, 2015, 2016]).all()
    assert carrier.quarter.isin([1, 2, 3, 4]).all()
    assert carrier.mktfare.between(25, 1500).all()
    assert (carrier.passengers > 0).all()
    fractional = int((~np.isclose(carrier.passengers, carrier.passengers.round(), rtol=0, atol=1e-6)).sum())
    print(f'{len(carrier):,} carrier-route-quarter records; {carrier.route.nunique():,} routes; SHA-256 {source_hash}')
    print(f'{fractional:,} passenger-field entries are fractional. This field is NOT used as a count or weight.')

    # %% Sample and outcome
    pre_carrier = carrier.loc[carrier.year <= 2012]
    pre_presence = pre_carrier.groupby(['route', 'year', 'quarter']).opcarrier.agg(set)
    overlap_quarters = pre_presence.map(lambda s: {'AA', 'US'}.issubset(s)).groupby('route').sum()
    pre_codes = pre_carrier.groupby('route').opcarrier.agg(set)
    treated_routes = overlap_quarters.index[overlap_quarters > 0]
    control_routes = pre_codes.index[pre_codes.map(lambda s: not bool({'AA', 'US'} & s))]
    status = pd.Series({r: 1 for r in treated_routes} | {r: 0 for r in control_routes})
    rq = carrier.groupby(['route', 'year', 'quarter'], as_index=False).agg(
        fare_proxy=('mktfare', 'mean'), median_fare_proxy=('mktfare', 'median'),
        distance=('mktdistance', 'mean'), carrier_count=('opcarrier', 'nunique'))
    panel = rq.loc[rq.route.isin(status.index)].copy()
    panel['treated'] = panel.route.map(status).astype(int)
    panel['post'] = (panel.year >= 2014).astype(int)
    panel['did'] = panel.treated * panel.post
    panel['t'] = 4 * (panel.year - 2011) + panel.quarter - 1
    panel['log_fare_proxy'] = np.log(panel.fare_proxy)
    panel['log_median_proxy'] = np.log(panel.median_fare_proxy)
    panel['treated_trend'] = panel.treated * panel.t
    panel = panel.sort_values(['route', 't']).reset_index(drop=True)
    assert panel.shape[0] == 25737 and panel.route.nunique() == 1653
    assert len(treated_routes) == 418 and len(control_routes) == 1235
    # Descriptive trend series for the dashboard, using the exact estimation sample.
    quarterly = panel.groupby(['year', 'quarter', 'treated'], as_index=False).agg(
        mean_fare=('fare_proxy', 'mean'), route_quarters=('fare_proxy', 'size'))
    quarterly['t'] = 4 * (quarterly.year - 2011) + quarterly.quarter - 1
    quarterly.sort_values(['treated', 't']).to_csv(OUTPUT / 'quarterly_fares.csv', index=False)
    flow = pd.DataFrame([
        ['Input carrier-route-quarters', len(carrier)], ['All route-quarters', len(rq)],
        ['Retained route-quarters', len(panel)], ['Overlap routes', len(treated_routes)],
        ['Comparison routes', len(control_routes)]], columns=['Sample item', 'Count'])
    display(flow)
    flow.to_csv(OUTPUT / 'sample_flow.csv', index=False)
    pre = panel.loc[panel.post == 0]
    balance = pre.groupby('treated')[['fare_proxy', 'distance', 'carrier_count']].mean().T
    balance.columns = ['Comparison', 'Overlap']
    balance['Difference'] = balance.Overlap - balance.Comparison
    display(balance.round(3))
    balance.to_csv(OUTPUT / 'pre_balance.csv')
    counts = panel.groupby('route').t.nunique()
    balanced_routes = counts.index[counts == 20]
    persistent_routes = overlap_quarters.index[overlap_quarters >= 4]
    print(f'All-20-quarter balanced routes: {len(balanced_routes):,}; overlap in at least 4 pre quarters: {len(persistent_routes):,}')

    # %% Estimation helpers
    # PanelOLS absorbs route and calendar-quarter fixed effects, including in the unbalanced panel.
    # Every observed route-quarter receives equal weight. No post-treatment covariates are added.
    def fit_model(data, regressors=('did',), outcome='log_fare_proxy', time_cluster=False):
        d = data.set_index(['route', 't']).sort_index()
        model = PanelOLS(d[outcome], d[list(regressors)], entity_effects=True,
                         time_effects=True, drop_absorbed=True)
        return model.fit(cov_type='clustered', cluster_entity=True,
                         cluster_time=time_cluster, debiased=True, group_debias=True)

    def effect_row(label, data, result, term='did'):
        beta = float(result.params[term])
        lo, hi = result.conf_int().loc[term].astype(float)
        return {'Specification': label, 'Coefficient': beta, 'Cluster SE': float(result.std_errors[term]),
                'Effect %': 100 * np.expm1(beta), '95% low': 100 * np.expm1(lo),
                '95% high': 100 * np.expm1(hi), 'p value': float(result.pvalues[term]),
                'Rows': int(result.nobs), 'Routes': int(data.route.nunique()),
                'Treated routes': int(data.loc[data.treated == 1].route.nunique())}

    main = fit_model(panel)
    main_row = effect_row('Baseline: log mean carrier fare', panel, main)
    print(main.summary)
    print('Exact percentage interpretation:', round(main_row['Effect %'], 3))
    (OUTPUT / 'baseline_model.txt').write_text(str(main.summary))
    # A +5% effect corresponds to log(1.05), not a coefficient of exactly 0.05.
    threshold_beta = np.log(1.05)
    t_threshold = (main.params['did'] - threshold_beta) / main.std_errors['did']
    p_threshold = float(1 - stats.t.cdf(t_threshold, main.df_resid))
    print(f'One-sided model-conditional p value for H0: beta <= log(1.05): {p_threshold:.4g}')
    print('This test cannot repair identification or turn the proxy into traveler fares.')

    # %% Event study
    # Omit 2012Q4 (t=7). 2013 has no observations and no estimated event coefficients.
    observed_t = sorted(panel.t.unique())
    event_terms = []
    for t in observed_t:
        if t != 7:
            term = f'event_{t}'
            panel[term] = panel.treated * (panel.t == t).astype(int)
            event_terms.append(term)
    event = fit_model(panel, event_terms)
    event_rows = []
    for t in observed_t:
        if t == 7:
            event_rows.append({'t': t, 'period': '2012Q4', 'beta': 0., 'low': 0., 'high': 0., 'reference': True})
        else:
            term = f'event_{t}'
            lo, hi = event.conf_int().loc[term]
            event_rows.append({'t': t, 'period': f'{2011 + t//4}Q{1 + t%4}',
                               'beta': float(event.params[term]), 'low': float(lo),
                               'high': float(hi), 'reference': False})
    es = pd.DataFrame(event_rows)
    for src, dst in [('beta', 'Effect %'), ('low', '95% low'), ('high', '95% high')]:
        es[dst] = 100 * np.expm1(es[src])
    lead_terms = [f'event_{t}' for t in observed_t if t < 7]
    R = np.zeros((len(lead_terms), len(event.params)))
    for i, name in enumerate(lead_terms):
        R[i, list(event.params.index).index(name)] = 1
    pretest = event.wald_test(restriction=R, value=np.zeros(len(lead_terms)))
    print(f'Joint pre-period test: chi-square({len(lead_terms)}) = {pretest.stat:.3f}; p = {pretest.pval:.6g}')
    print('Null: all seven pre-period treatment interactions equal zero relative to 2012Q4.')
    display(es[['period', 'Effect %', '95% low', '95% high']].round(3))
    es.to_csv(OUTPUT / 'event_study.csv', index=False)
    fig, ax = plt.subplots(figsize=(10, 4.3))
    for post, color, label in [(False, '#246a99', 'Pre-merger'), (True, '#bb6335', 'Post-merger')]:
        s = es.loc[(es.t >= 12) == post]
        ax.errorbar(s.t, s['Effect %'], yerr=[s['Effect %'] - s['95% low'], s['95% high'] - s['Effect %']],
                    fmt='o', color=color, capsize=3, label=label)
    ax.axhline(0, color='0.35', linewidth=1)
    ax.axvspan(7.5, 11.5, color='0.92')
    ax.axvline(11.5, color='0.4', linestyle='--', linewidth=1)
    ax.set_xticks([0, 4, 7, 12, 16, 20, 23], ['2011Q1', '2012Q1', '2012Q4', '2014Q1', '2015Q1', '2016Q1', '2016Q4'])
    ax.set_ylabel('Relative fare-proxy difference (%)')
    ax.set_title('Quarterly treatment interactions; reference = 2012Q4')
    ax.set_xlabel('Calendar quarter; shaded 2013 omitted; 95% pointwise route-clustered intervals')
    ax.legend(frameon=False, ncol=2)
    fig.tight_layout(); fig.savefig(OUTPUT / 'event_study.png', dpi=180); plt.close('all')

    # %% Sensitivity analysis
    # Fixed choices: use all 20 quarters; overlap in >=4 of 8 pre quarters; median proxy;
    # common support based only on 2011-2012 features; group-specific linear trend;
    # and two-way route/calendar-quarter covariance as a limited inference check.
    rows = [main_row]
    models = {'baseline': main}
    bal = panel.loc[panel.route.isin(balanced_routes)].copy()
    res_bal = fit_model(bal); models['balanced'] = res_bal
    rows.append(effect_row('Balanced: all 20 quarters', bal, res_bal))
    persist = panel.loc[(panel.treated == 0) | panel.route.isin(persistent_routes)].copy()
    res_persist = fit_model(persist)
    rows.append(effect_row('Overlap in >=4 pre quarters', persist, res_persist))
    res_median = fit_model(panel, outcome='log_median_proxy')
    rows.append(effect_row('Log median carrier-fare proxy', panel, res_median))
    baseline = pre.groupby('route').agg(fare=('fare_proxy', 'mean'), distance=('distance', 'mean'),
                                      codes=('carrier_count', 'mean'), treated=('treated', 'first'))
    keep = pd.Series(True, index=baseline.index)
    support_bounds = []
    for col in ['fare', 'distance', 'codes']:
        bounds = baseline.groupby('treated')[col].quantile([.05, .95]).unstack()
        low, high = bounds[.05].max(), bounds[.95].min()
        assert low < high
        keep &= baseline[col].between(low, high)
        support_bounds.append({'Variable': col, 'Lower': low, 'Upper': high})
    support = panel.loc[panel.route.isin(baseline.index[keep])].copy()
    res_support = fit_model(support)
    rows.append(effect_row('Pre-variable common-support screen', support, res_support))
    res_trend = fit_model(panel, ['did', 'treated_trend'])
    rows.append(effect_row('Add treated-group linear time trend', panel, res_trend))
    res_two = fit_model(panel, time_cluster=True)
    rows.append(effect_row('Route + quarter clustered SE', panel, res_two))
    results = pd.DataFrame(rows)
    display(results.round(4))
    results.to_csv(OUTPUT / 'sensitivity_results.csv', index=False)
    pd.DataFrame(support_bounds).to_csv(OUTPUT / 'support_bounds.csv', index=False)
    print('Support screen: intersection of group-specific 5th-95th percentile ranges in each baseline feature.')
    print('No post-treatment features or outcome-based significance rules were used to choose the screen.')
    # A 2012 placebo uses only the pre-merger period, excluding all genuine post periods.
    placebo_data = panel.loc[panel.year <= 2012].copy()
    placebo_data['placebo'] = placebo_data.treated * (placebo_data.year == 2012)
    placebo = fit_model(placebo_data, ['placebo'])
    placebo_row = effect_row('Placebo: 2012 vs 2011 only', placebo_data, placebo, term='placebo')
    display(pd.DataFrame([placebo_row]).round(4))
    # Repeat event-study lead test in the balanced panel to examine composition.
    event_bal = fit_model(bal, event_terms)
    bal_pretest = event_bal.wald_test(restriction=R, value=np.zeros(len(lead_terms)))
    print(f'Balanced-panel joint lead-test p value: {bal_pretest.pval:.6g}')
    lead_checks = [{'Sample': 'Baseline', 'Lead-test p': float(pretest.pval)},
                   {'Sample': 'Balanced all 20 quarters', 'Lead-test p': float(bal_pretest.pval)}]
    for sample_label, sample_data in [('Persistent overlap', persist), ('Pre-variable common support', support)]:
        sample_event = fit_model(sample_data, event_terms)
        sample_test = sample_event.wald_test(restriction=R, value=np.zeros(len(lead_terms)))
        lead_checks.append({'Sample': sample_label, 'Lead-test p': float(sample_test.pval)})
    lead_checks = pd.DataFrame(lead_checks)
    display(lead_checks)
    lead_checks.to_csv(OUTPUT / 'lead_tests.csv', index=False)
    fig, ax = plt.subplots(figsize=(10, 4.6))
    plot = results.iloc[:6].iloc[::-1]
    y = np.arange(len(plot))
    ax.errorbar(plot['Effect %'], y, xerr=[plot['Effect %'] - plot['95% low'], plot['95% high'] - plot['Effect %']], fmt='o', color='#246a99', capsize=3)
    ax.set_yticks(y, plot.Specification)
    ax.axvline(0, color='0.4', linewidth=1); ax.axvline(5, color='#bb6335', linestyle='--', label='Proposed +5% review threshold')
    ax.set_xlabel('Estimated fare-proxy difference (%); 95% model-conditional intervals')
    ax.set_title('Sensitivity to sample and specification')
    ax.legend(frameon=False, loc='best', fontsize=8)
    fig.tight_layout(); fig.savefig(OUTPUT / 'sensitivity.png', dpi=180); plt.close('all')

    # %% Checks and machine-readable summary
    # Independently recover beta using sparse least squares with explicit fixed-effect dummies.
    from scipy.sparse import csr_matrix, hstack
    from scipy.sparse.linalg import lsqr
    r_codes, r_levels = pd.factorize(panel.route, sort=True)
    t_codes, t_levels = pd.factorize(panel.t, sort=True)
    n = len(panel)
    route_dummies = csr_matrix((np.ones(n), (np.arange(n), r_codes)), shape=(n, len(r_levels)))
    time_dummies = csr_matrix((np.ones(n), (np.arange(n), t_codes)), shape=(n, len(t_levels)))[:, 1:]
    X = hstack([csr_matrix(panel[['did']].to_numpy()), route_dummies, time_dummies], format='csr')
    independent_beta = lsqr(X, panel.log_fare_proxy.to_numpy(), atol=1e-12, btol=1e-12)[0][0]
    assert abs(independent_beta - main.params['did']) < 1e-7
    assert not panel.duplicated(['route', 't']).any()
    assert np.isfinite(results[['Coefficient', 'Cluster SE', 'Effect %']].to_numpy()).all()
    assert event.params.shape[0] == 19
    summary = {'data_sha256': source_hash, 'source_rows': len(carrier), 'retained_rows': len(panel),
               'routes': int(panel.route.nunique()), 'treated_routes': len(treated_routes),
               'comparison_routes': len(control_routes), 'fractional_passenger_values': fractional,
               'baseline': main_row, 'pretest_chi2': float(pretest.stat), 'pretest_df': len(lead_terms),
               'pretest_p': float(pretest.pval), 'balanced_pretest_p': float(bal_pretest.pval),
               'placebo': placebo_row, 'threshold_test_p': p_threshold,
               'independent_beta_error': float(abs(independent_beta - main.params['did'])),
               'linearmodels_version': linearmodels.__version__, 'python_version': platform.python_version()}
    (OUTPUT / 'analysis_summary.json').write_text(json.dumps(summary, indent=2))
    print('Verification passed: input identity, sample keys, finite estimates, and independent fixed-effect coefficient recovery.')
    print(json.dumps(summary, indent=2))
    return locals()


def robustness_value(t_stat, dof, q=1.0):
    """RV_q using conventional OLS geometry, not a clustered t statistic."""
    f = q * abs(float(t_stat)) / np.sqrt(float(dof))
    return float(0.5 * (np.sqrt(f**4 + 4 * f**2) - f**2))


def _row(label, beta, se, low, high, pvalue, n, routes):
    return {'Specification': label, 'Coefficient': float(beta), 'SE': float(se),
            'Effect %': float(100*np.expm1(beta)), '95% low': float(100*np.expm1(low)),
            '95% high': float(100*np.expm1(high)), 'p value': float(pvalue),
            'Rows': int(n), 'Routes': int(routes)}


def _sm_row(label, data, columns, term):
    x=sm.add_constant(data[columns].astype(float), has_constant='add')
    fit=sm.OLS(data.log_fare_proxy,x).fit(cov_type='cluster',
        cov_kwds={'groups': data.route, 'use_correction': True}, use_t=True)
    low,high=fit.conf_int().loc[term]
    return _row(label,fit.params[term],fit.bse[term],low,high,fit.pvalues[term],fit.nobs,data.route.nunique())


def _panel_row(label,data,columns,term,time_effects=False):
    d=data.set_index(['route','t']).sort_index()
    fit=PanelOLS(d.log_fare_proxy,d[columns],entity_effects=True,time_effects=time_effects).fit(
        cov_type='clustered',cluster_entity=True,group_debias=True,debiased=True)
    low,high=fit.conf_int().loc[term]
    return _row(label,fit.params[term],fit.std_errors[term],low,high,fit.pvalues[term],fit.nobs,data.route.nunique())


def _sensitivity_geometry(panel, core):
    """Residualize explicit fixed-effect dummies, then compute exact partial R2."""
    r,_=pd.factorize(panel.route,sort=True);t,_=pd.factorize(panel.t,sort=True);n=len(panel)
    nr=panel.route.nunique();nt=panel.t.nunique()
    fe=hstack([csr_matrix((np.ones(n),(np.arange(n),r)),shape=(n,nr)),
               csr_matrix((np.ones(n),(np.arange(n),t)),shape=(n,nt))[:,1:]],format='csr')
    def within(v):
        v=np.asarray(v,float)
        return v-fe@lsqr(fe,v,atol=1e-12,btol=1e-12)[0]
    base=panel.loc[panel.post==0].groupby('route').agg(
        pre_fare=('fare_proxy','mean'),pre_distance=('distance','mean'),pre_codes=('carrier_count','mean'))
    z=pd.DataFrame(index=panel.index)
    for name,values in [('baseline_fare_x_post',np.log(base.pre_fare)),
                        ('baseline_distance_x_post',np.log(base.pre_distance)),
                        ('baseline_codes_x_post',base.pre_codes)]:
        z[name]=panel.route.map(values-values.mean()).to_numpy()*panel.post.to_numpy()
    Y=within(panel.log_fare_proxy);D=within(panel.did)
    Z=np.column_stack([within(z[c]) for c in z])
    def ols_res(y,x):
        if x.shape[1]==0:return y.copy()
        return y-x@np.linalg.lstsq(x,y,rcond=None)[0]
    beta=float(D@Y/(D@D));res=Y-beta*D;dof=int(n-nr-(nt-1)-1)
    se=float(np.sqrt((res@res/dof)/(D@D)))
    assert abs(beta-core['main'].params['did'])<1e-7
    rv=robustness_value(beta/se,dof)
    assert abs(robustness_value(4.18,783)-.13864)<.0003
    # Observed benchmark for the original model: each pre-feature-by-post candidate,
    # conditional on the ORIGINAL route and calendar effects (and D for Y).
    eY=ols_res(Y,D[:,None]);bench=[]
    for i,name in enumerate(z):
        Zi=Z[:,i];eZi=ols_res(Zi,D[:,None])
        r2d=float((D@Zi)**2/((D@D)*(Zi@Zi)))
        r2y=float((eY@eZi)**2/((eY@eY)*(eZi@eZi)))
        bound=float(se*np.sqrt(dof*r2y*r2d/(1-r2d)))
        bench.append({'Benchmark':name,'Partial R2 with treatment':r2d,
                      'Partial R2 with outcome':r2y,'Bias bound (log units)':bound,
                      'Bound / abs(beta)':bound/abs(beta)})
    # Also estimate a measured-control extension and benchmark each INCLUDED control
    # conditional on the other included controls. Its RV is reported separately.
    XX=np.column_stack([D,Z]);coef=np.linalg.lstsq(XX,Y,rcond=None)[0]
    er=Y-XX@coef;df_full=int(dof-Z.shape[1]);V=(er@er/df_full)*np.linalg.inv(XX.T@XX)
    se_full=float(np.sqrt(V[0,0]));rv_full=robustness_value(coef[0]/se_full,df_full)
    full_bench=[]
    for i,name in enumerate(z):
        other=np.delete(Z,i,axis=1)
        dres=ols_res(D,other);zres=ols_res(Z[:,i],other)
        yres=ols_res(Y,np.column_stack([D,other]));zz=ols_res(Z[:,i],np.column_stack([D,other]))
        rd=float((dres@zres)**2/((dres@dres)*(zres@zres)))
        ry=float((yres@zz)**2/((yres@yres)*(zz@zz)))
        bound=float(se_full*np.sqrt(df_full*ry*rd/(1-rd)))
        full_bench.append({'Benchmark':name,'Partial R2 with treatment':rd,
                           'Partial R2 with outcome':ry,'Bias bound (log units)':bound,
                           'Bound / abs(beta)':bound/abs(float(coef[0]))})
    enriched=panel.copy()
    for c in z:enriched[c]=z[c]
    adj_row=_panel_row('TWFE plus pre-characteristics x post',enriched,['did',*z.columns],'did',True)
    terms=[c for c in enriched if c.startswith('event_')]
    ed=enriched.set_index(['route','t']).sort_index()
    event_fit=PanelOLS(ed.log_fare_proxy,ed[[*terms,*z.columns]],entity_effects=True,time_effects=True).fit(cov_type='clustered',cluster_entity=True,group_debias=True,debiased=True)
    RR=np.zeros((7,len(event_fit.params)))
    for k in range(7):RR[k,list(event_fit.params.index).index(f'event_{k}')]=1
    extended_pretest=event_fit.wald_test(restriction=RR,value=np.zeros(7))

    return {'rv':rv,'ols_se':se,'ols_t':float(beta/se),'dof':dof,'benchmark':pd.DataFrame(bench),
            'extended_rv':rv_full,'extended_beta':float(coef[0]),'extended_ols_se':se_full,
            'extended_dof':df_full,'extended_pretrend_p':float(extended_pretest.pval),'extended_benchmark':pd.DataFrame(full_bench),
            'extended_row':adj_row}


def _add_revision(core, output_dir, root):
    out=Path(output_dir);panel=core['panel'];overlap=panel.loc[panel.treated==1].copy()
    naive=_sm_row('Naive: overlap after vs before',overlap,['post'],'post')
    within=_panel_row('Overlap before-after + route FE',overlap,['post'],'post')
    post=panel.loc[panel.post==1]
    post_gap=_sm_row('Naive: overlap vs others, post only',post,['treated'],'treated')
    pooled=_sm_row('Pooled DiD: group + post + interaction',panel,['treated','post','did'],'did')
    common_post=_panel_row('DiD: route FE + common post',panel,['post','did'],'did')
    baseline=core['main_row']
    progression=pd.DataFrame([naive,within,pooled,common_post,
        _row('DiD: route + calendar-quarter FE',baseline['Coefficient'],baseline['Cluster SE'],
             np.log1p(baseline['95% low']/100),np.log1p(baseline['95% high']/100),baseline['p value'],len(panel),panel.route.nunique())])
    means=panel.groupby(['treated','post']).agg(
        mean_fare=('fare_proxy','mean'),mean_log_fare=('log_fare_proxy','mean'),N=('fare_proxy','size')).reset_index()
    means['geometric_fare']=np.exp(means.mean_log_fare)
    geometry=_sensitivity_geometry(panel,core)
    geometry['benchmark'].to_csv(out/'sensitivity_benchmarks.csv',index=False)
    geometry['extended_benchmark'].to_csv(out/'extended_benchmarks.csv',index=False)
    progression.to_csv(out/'naive_adjusted_comparison.csv',index=False)
    means.to_csv(out/'group_period_means.csv',index=False)
    pd.DataFrame([post_gap]).to_csv(out/'post_only_naive.csv',index=False)
    gap=baseline['Effect %']-naive['Effect %']
    gaplog=baseline['Coefficient']-naive['Coefficient']
    # Scenario outputs are deterministic translations of the saved model estimate.
    # Positive bias means the fitted coefficient overstates the merger effect:
    # counterfactual beta = fitted beta - assumed bias / 100.
    results={
        'question':'How sensitive is the estimated merger fare-proxy effect to hidden bias?',
        'design':'Difference-in-differences with route and calendar-quarter fixed effects',
        'estimand':'Selected-route log carrier-fare proxy; provisional association pending identification',
        'estimate':float(baseline['Coefficient']),'se':float(baseline['Cluster SE']),
        'ci_low':float(core['main'].conf_int().loc['did'].iloc[0]),
        'ci_high':float(core['main'].conf_int().loc['did'].iloc[1]),
        'n':int(len(panel)),'routes':int(panel.route.nunique()),
        'unit':'log equal-weight carrier-fare proxy per route-quarter',
        'baseline':float(means.loc[(means.treated==1)&(means.post==0),'mean_fare'].iloc[0]),
        'robustness_value':geometry['rv'],'robustness_value_convention':'conventional OLS geometry, not clustered significance',
        'pretrend_p':float(core['pretest'].pval),'data_sha256':core['source_hash'],
        'decision_threshold_pct':5.0,'naive':naive,'post_only_naive':post_gap,
        'naive_adjusted_gap_pp':float(gap),'naive_adjusted_gap_log':float(gaplog),
        'sensitivity_bound':{k:v for k,v in geometry.items() if k not in ['benchmark','extended_benchmark']},
        'strongest_benchmark':geometry['benchmark'].sort_values('Bound / abs(beta)',ascending=False).iloc[0].to_dict(),
        'strongest_extended_benchmark':geometry['extended_benchmark'].sort_values('Bound / abs(beta)',ascending=False).iloc[0].to_dict(),
        'scope_warning':'Passenger weighting and affiliates are unvalidated; pretrends reject. Scenarios do not establish causality.',
        'default_scenario':{'assumed_bias_log_points':0.0,'illustrative_baseline_fare':200.0},
    }
    scenarios=[]
    for bias in [-2.0,0.0,2.0]:
        b=results['estimate']-bias/100;lo=results['ci_low']-bias/100;hi=results['ci_high']-bias/100
        scenarios.append({'Assumed bias (log points)':bias,'Effect %':float(100*np.expm1(b)),
                          '95% low':float(100*np.expm1(lo)),'95% high':float(100*np.expm1(hi)),
                          'Illustrative fare':200.0,'Counterfactual fare':float(200*np.exp(b)),
                          'Fare low':float(200*np.exp(lo)),'Fare high':float(200*np.exp(hi))})
    pd.DataFrame(scenarios).to_csv(out/'scenario_examples.csv',index=False)
    (Path(root)/'results.json').write_text(json.dumps(results,indent=2))
    core['summary']['revision']=results
    (out/'analysis_summary.json').write_text(json.dumps(core['summary'],indent=2))
    return results


def run_analysis(input_path='data/airline_panel.csv', output_dir='analysis_outputs', results_root='.', verbose=False):
    """Reproduce all estimates, diagnostics, tables, charts and results.json."""
    with contextlib.redirect_stdout(io.StringIO()) if not verbose else contextlib.nullcontext():
        core=_run_core(input_path,output_dir)
        results=_add_revision(core,output_dir,results_root)
    return results


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--data',default='data/airline_panel.csv')
    parser.add_argument('--output',default='analysis_outputs')
    args=parser.parse_args()
    result=run_analysis(args.data,args.output,verbose=False)
    print(json.dumps(result,indent=2))
