# StrainBench calibration report

Data origin — seeded synthetic linear experiment. Seed 17.

## Model selection

**Linear**. Quadratic did not meet the required cross-validation improvement.

Split method **time**. 10 development trials and 2 final test trials.

| Candidate | Validation RMSE (N) | Folds scored |
| --- | ---: | ---: |
| linear | 0.2565176 | 3 |
| quadratic | 0.2641751 | 3 |

Quadratic RMSE improvement -3.0%. Selection threshold 10%.

Final test RMSE **0.1414156 N** across 18 readings. 0 were outside the development signal range.

Final test trials — trial-11, trial-12.

Fit domain [-0.008860277, 4.008378] mV.

The force estimate is a polynomial in `z = (signal_mv - (1.999759)) / 2.008619`. Coefficients in ascending order are [23.98382, 22.10266] N.

## Out-of-fold residual flags

0 of 27 validation readings flagged. MAD 0.1497747 N. Rule — absolute modified z-score &gt; 3.5.
Every reading was retained.

## Uncertainty at the requested reading

Signal 2.8 mV. Resolution step 0.02 mV.
Deflection 29.8 mm. Resolution step 0.2 mm. Stiffness uses force divided by deflection in metres.
Whole-trial bootstrap accepted 600/600 draws from 10 development trials. 0 unstable fits and 0 out-of-range fits were discarded.

| Resolution multiplier | Quantity | Estimate | 95% percentile interval | Standard uncertainty |
| ---: | --- | ---: | ---: | ---: |
| 0x | force (N) | 32.7896 | [32.61877, 32.9852] | 0.09441295 |
| 0x | stiffness (N/m) | 1100.322 | [1094.59, 1106.886] | 3.16822 |
| 1x | force (N) | 32.7896 | [32.56543, 33.02814] | 0.1171705 |
| 1x | stiffness (N/m) | 1100.322 | [1091.951, 1109.06] | 4.449665 |
| 2x | force (N) | 32.7896 | [32.48978, 33.10343] | 0.1640317 |
| 2x | stiffness (N/m) | 1100.322 | [1088.302, 1113.671] | 6.992026 |

The intervals combine fitted-curve variation with independent uniform rounding errors of ±half a resolution step. They assume exchangeable development trials and condition on the selected model and accepted bootstrap fits. They exclude separate future-reading error, reference-standard uncertainty, and systematic effects such as drift.

## Synthetic truth

Generating force at 2.8 mV was 32.8 N. Generating spring stiffness was 1100 N/m.
The injected outlier on CSV line 42 was outside the validation folds.
