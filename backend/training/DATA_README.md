# Synthetic raw serial captures (DEMO)

The supplied captures and manifest are preserved unchanged: 26 train and 12 test sessions at 0.5 seconds/frame. Each text file contains nine raw sensor fields; the manifest supplies labels or hazard onset. These are synthetic, not measurements from a real landslide.

From `backend/`:

```powershell
python -m training.ingest_captures --captures-dir captures
python -m training.train_model --data-dir training/data/train
python -m training.evaluate_holdout --train-dir training/data/train --test-dir training/data/test
```

Ingestion uses the same causal `SensorPipeline` as live monitoring and discards the calibration interval. The trainer compares random forest and logistic regression using grouped cross-validation on train sessions only, then saves `risk/trained_model_DEMO.joblib`. Evaluation loads that artifact without fitting on test. Replay/simulation can load the demo model; real hardware cannot. A missing or incompatible artifact results in explicitly labelled illustrative rules only.

Regenerate a separate dataset without overwriting supplied captures: `python -m training.make_train_test_data --raw captures_regenerated`. The synthetic label is 1 after the first instant at which the generator's noise-free moisture >= 70% AND (rain-pad wetness >= 50% OR tilt >= 2 degrees OR displacement >= 2 cm). Labels remain positive. Both splits use the same invented physics; high scores cannot establish field reliability.

For real data, save raw serial output and record independent experimental observations of the actual physical test and onset (do not label using the model score). Start with a known stable baseline. Example:

```powershell
python -m training.collect_data --session REAL_rest_01 --label 0 --from-file path/to/capture.txt --interval 0.5 --out-dir training/data/real
```

Use `--hazard-from` instead of `--label` for a documented hazard onset in seconds. The current trainer intentionally refuses non-DEMO sessions; design a real-data validation protocol before enabling real inference. See the root README.
