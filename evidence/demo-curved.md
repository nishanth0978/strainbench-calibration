# StrainBench calibration report

Data origin — seeded synthetic curved experiment. Seed 17.

## Model selection

**Quadratic**. Quadratic met the required cross-validation improvement.

Split method **group**. 10 development trials and 2 final test trials.

| Candidate | Validation RMSE (N) | Folds scored |
| --- | ---: | ---: |
| linear | 2.630577 | 3 |
| quadratic | 0.4884255 | 3 |

Quadratic RMSE improvement 81.4%. Selection threshold 10%.

Final test RMSE **0.4556017 N** across 18 readings. 0 were outside the development signal range.

Final test trials — trial-07, trial-03.

Fit domain [-0.008860277, 4.008378] mV.

The force estimate is a polynomial in `z = (signal_mv - (1.999759)) / 2.008619`. Coefficients in ascending order are [31.21872, 36.56313, 7.133881] N.

## Out-of-fold residual flags

1 of 90 validation readings flagged. MAD 0.2169283 N. Rule — absolute modified z-score &gt; 3.5.
Every reading was retained.

| CSV line | Trial | Residual (N) | Modified z |
| ---: | --- | ---: | ---: |
| 42 | trial-05 | 3.770508 | 11.81567 |

## Uncertainty at the requested reading

Signal 2.8 mV. Resolution step 0.02 mV.
Deflection 42.6 mm. Resolution step 0.2 mm. Stiffness uses force divided by deflection in metres.
Whole-trial bootstrap accepted 600/600 draws from 10 development trials. 0 unstable fits and 0 out-of-range fits were discarded.

| Resolution multiplier | Quantity | Estimate | 95% percentile interval | Standard uncertainty |
| ---: | --- | ---: | ---: | ---: |
| 0x | force (N) | 46.91794 | [46.73118, 47.14545] | 0.1048558 |
| 0x | stiffness (N/m) | 1101.36 | [1096.976, 1106.701] | 2.461405 |
| 1x | force (N) | 46.91794 | [46.61338, 47.23612] | 0.1641335 |
| 1x | stiffness (N/m) | 1101.36 | [1093.683, 1109.839] | 4.210519 |
| 2x | force (N) | 46.91794 | [46.4338, 47.39753] | 0.2709944 |
| 2x | stiffness (N/m) | 1101.36 | [1088.621, 1115.14] | 7.154379 |

The intervals combine fitted-curve variation with independent uniform rounding errors of ±half a resolution step. They assume exchangeable development trials and condition on the selected model and accepted bootstrap fits. They exclude separate future-reading error, reference-standard uncertainty, and systematic effects such as drift.

## Synthetic truth

Generating force at 2.8 mV was 46.912 N. Generating spring stiffness was 1100 N/m.
The injected outlier on CSV line 42 was flagged.
