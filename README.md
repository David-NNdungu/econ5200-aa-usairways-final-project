# American Airlines–US Airways merger: fare monitoring

David Njihia Ndungu | ECON 5200 | December 2026

**Question:** Did the merger increase fares on pre-merger overlap routes enough to warrant closer review by the DOJ Antitrust Division?

**Finding:** The route- and quarter-fixed-effects difference-in-differences estimate is −0.89% (95% route-clustered CI −2.80% to +1.06%). The naive overlap-route before/after estimate is +2.59%. However, the joint pretrend test rejects (p = 0.00050), the pre-period placebo is +2.02%, and an alternative adjustment produces +3.94%. These are fare-proxy associations, not established causal effects. Recommend targeted monitoring and rebuilding the data before applying the illustrative 5% review trigger.

## Links

- Dashboard: [Live Streamlit app](https://aa-usairways-merger-david-ndungu.streamlit.app/)
- Presentation video: [Watch the ECON 5200 presentation](https://youtu.be/Whn2PmSu_Qg).
- - AI methodology: [AI Methodology Appendix (PDF)](./Airline_Merger_AI_Methodology_Appendix_FINAL.pdf)

## Data and design

The input is a previously collapsed BTS DB1B-derived carrier-route-quarter panel (2011–2012 and 2014–2016; 2013 excluded). The analysis includes 25,737 route-quarters, 418 overlap routes and 1,235 comparison routes. AA and US must appear together at least once before the merger to define overlap; comparison routes have neither code before the merger.

The outcome is the equal-weight average of stored carrier fares, not a passenger-weighted average. The supplied passenger field was produced using analytic-weighted sums and is not a raw passenger count. Affiliate classifications and aggregation remain unvalidated. The treatment package includes merger and remedies.

Source: [BTS DB1B](https://www.transtats.bts.gov/DatabaseInfo.asp?QO_VQ=EFI&Yv0x=D). The included compressed input is the exact derived version used in the milestone, not the full raw DB1B database.

## Reproduce

Python 3.12 recommended. From the repository root:

```bash
python -m pip install -r requirements.txt
python -c "import gzip, shutil; f=gzip.open('data/airline_panel.csv.gz','rb'); o=open('data/airline_panel.csv','wb'); shutil.copyfileobj(f,o); f.close(); o.close()"
python -m src.analysis --data data/airline_panel.csv
python -m unittest discover -s tests -v
streamlit run app.py
```

The expected SHA-256 of the decompressed input is `2d525397a8073eb0c2650b0cc890d027bbf993e15869474e11e1038483596759`. The analysis regenerates `results.json` and tables/figures in `analysis_outputs/`. The dashboard reads only the saved results and diagnostic tables; it never fits models. Its executive overview, event study, quarterly group trends, robustness and decision-support sections preserve the original baseline estimate. The quarterly descriptive chart is exported by the estimation module from the exact analysis sample. Its bias and reference-fare controls change the counterfactual and interval; the assumed bias is fixed within each scenario, not estimated.

The live Streamlit Community Cloud app is deployed from this repository, branch `main`, entrypoint `app.py`. No secret or API key is needed.

## Repository structure

- `Airline_Merger_EDA.ipynb`: original EDA.
- `Airline_Merger_Milestone2_Resubmission.ipynb`: executed technical analysis and diagnostics underlying the final report.
- `src/analysis.py`: estimation, robustness, sensitivity and results export.
- `src/scenarios.py`: reusable scenario arithmetic.
- `app.py`: consulting-style Streamlit dashboard with live counterfactuals, historical diagnostics, robustness and recommendations.
- `results.json`: verified saved estimates.
- `data/airline_panel.csv.gz`: compressed analysis panel.
- `analysis_outputs/`: reproducible numerical diagnostics, including quarterly fare-proxy means.
- `tests/test_revision.py`: arithmetic, quarterly reconciliation and Streamlit interaction tests.
- AI methodology appendix: submitted separately as a PDF, with four P.R.I.M.E. entries.

## Assistance and limitations

I used ChatGPT to help identify and debug errors in my code when I encountered issues. The appendix identifies actual interactions and verification steps; . The final interpretation retains the failed pretrend and placebo diagnostics.
