"""Arithmetic-only counterfactuals for the Streamlit prototype; no model fitting."""
import math


def scenario(results, assumed_bias_log_points=0.0, reference_fare=200.0, threshold_pct=5.0):
    if not math.isfinite(reference_fare) or reference_fare <= 0:
        raise ValueError('Reference fare must be positive and finite.')
    if not math.isfinite(assumed_bias_log_points):
        raise ValueError('Assumed bias must be finite.')
    shift=assumed_bias_log_points/100.0
    beta=results['estimate']-shift
    low=results['ci_low']-shift
    high=results['ci_high']-shift
    effect=100*math.expm1(beta);lo=100*math.expm1(low);hi=100*math.expm1(high)
    if lo>threshold_pct:
        assessment='The whole conditional interval exceeds the selected threshold.'
    elif hi<threshold_pct:
        assessment='The whole conditional interval is below the selected threshold.'
    else:
        assessment='The conditional interval crosses the selected threshold.'
    return {'effect_pct':effect,'low_pct':lo,'high_pct':hi,
            'reference_fare':reference_fare,'counterfactual_fare':reference_fare*math.exp(beta),
            'fare_low':reference_fare*math.exp(low),'fare_high':reference_fare*math.exp(high),
            'fare_change':reference_fare*math.expm1(beta),'assessment':assessment}
