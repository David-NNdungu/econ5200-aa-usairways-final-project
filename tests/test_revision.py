"""Check actual scenario behavior, not only that the app can be imported."""
from pathlib import Path
import json, math, sys, unittest
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from src.scenarios import scenario
from streamlit.testing.v1 import AppTest

class RevisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.r=json.loads((ROOT/'results.json').read_text())
    def test_original_estimate_and_interval_at_zero_bias(self):
        s=scenario(self.r,0,200,5)
        self.assertAlmostEqual(s['effect_pct'],100*math.expm1(self.r['estimate']),10)
        self.assertAlmostEqual(s['low_pct'],100*math.expm1(self.r['ci_low']),10)
        self.assertAlmostEqual(s['high_pct'],100*math.expm1(self.r['ci_high']),10)
    def test_erasing_point_estimate_does_not_erase_uncertainty(self):
        s=scenario(self.r,100*self.r['estimate'],200,5)
        self.assertAlmostEqual(s['effect_pct'],0,10)
        self.assertLess(s['low_pct'],0);self.assertGreater(s['high_pct'],0)
    def test_bias_sign_and_reference_scaling(self):
        zero=scenario(self.r,0,200,5);up=scenario(self.r,2,200,5)
        self.assertLess(up['effect_pct'],zero['effect_pct'])
        doubled=scenario(self.r,2,400,5)
        self.assertAlmostEqual(doubled['counterfactual_fare'],2*up['counterfactual_fare'])
        self.assertAlmostEqual(doubled['effect_pct'],up['effect_pct'])
    def test_quarterly_fares_reconcile_with_group_period_means(self):
        import pandas as pd
        q=pd.read_csv(ROOT/'analysis_outputs/quarterly_fares.csv')
        saved=pd.read_csv(ROOT/'analysis_outputs/group_period_means.csv')
        self.assertEqual(len(q),40)
        self.assertEqual(int(q.route_quarters.sum()),self.r['n'])
        self.assertNotIn(2013,set(q.year))
        q['post']=(q.year>=2014).astype(int)
        for row in saved.itertuples():
            g=q.loc[(q.treated==row.treated)&(q.post==row.post)]
            self.assertEqual(int(g.route_quarters.sum()),row.N)
            self.assertAlmostEqual((g.mean_fare*g.route_quarters).sum()/g.route_quarters.sum(),row.mean_fare,9)

    def test_streamlit_inputs_change_counterfactual(self):
        at=AppTest.from_file(str(ROOT/'app.py'),default_timeout=30).run()
        at.radio(key='dashboard_view').set_value('Airline pricing research').run()
        self.assertEqual(len(at.exception),0)
        self.assertEqual(len(at.slider),2)
        metric=lambda label: next(m for m in at.metric if m.label==label)
        first=metric('Scenario fare-proxy effect').value
        interval_before=metric('95% conditional interval').value
        self.assertEqual(len(at.get('plotly_chart')),5)
        at.slider(key='bias').set_value(2.0).run()
        self.assertEqual(len(at.exception),0)
        self.assertNotEqual(first,metric('Scenario fare-proxy effect').value)
        self.assertNotEqual(interval_before,metric('95% conditional interval').value)
        expected=scenario(self.r,2,200,5)
        self.assertEqual(metric('Scenario fare-proxy effect').value,f"{expected['effect_pct']:+.2f}%")
        self.assertEqual(metric('95% conditional interval').value,f"[{expected['low_pct']:+.2f}%, {expected['high_pct']:+.2f}%]")
        at.number_input(key='reference').set_value(400.0).run()
        self.assertEqual(metric('Illustrative fare under this effect').value,f"${2*expected['counterfactual_fare']:.2f}")
        at.slider(key='bias').set_value(-5.0).run()
        at.slider(key='threshold').set_value(0.0).run()
        self.assertIn('exceeds',at.info[0].value)
        at.slider(key='threshold').set_value(15.0).run()
        self.assertIn('below',at.info[0].value)
        self.assertEqual(len(at.exception),0)

if __name__=='__main__':unittest.main(verbosity=2)
