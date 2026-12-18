# Landslide Detection System — continuation (v2 demo)

Arduino raw JSON → shared causal sensor pipeline → trained demo classifier + independent rules → debounced prototype alert → SQLite / FastAPI → specialist agents → source-labelled retrieval → explanation.

This version merges the two supplied ZIPs while retaining the original backend layout. **This is an engineering prototype, not a validated landslide prediction or public warning system.** The packaged dataset is entirely synthetic and the model learns the synthetic labelling rule. Do not deploy it for actual safety decisions.

## Quick start (Windows PowerShell)

Extract this ZIP once, open the extracted project in VS Code, and run:

```powershell
cd backend
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
python -m uvicorn main:app --host 127.0.0.1 --port 8000
```

The included model was generated with scikit-learn 1.8.0 on Python 3.13.5; use Python 3.13 and the pinned dependencies or retrain if the model version differs. Only load this trusted, locally generated joblib artifact. The API is for local development only (no authentication). Run one worker, not multiple workers sharing the serial port or replay file. Open `http://127.0.0.1:8000/docs` for Swagger UI. Default mode is steady synthetic sensor input. Leave it stable for at least 10 seconds to calibrate.

### Replay the supplied test failure without hardware

Stop the server, edit `backend/.env` and set:

```dotenv
SIMULATE_HARDWARE=True
REPLAY_FILE=captures/test/DEMO_test_failure_ramp_01.txt
REPLAY_SPEED=20
ENABLE_DEMO_MODEL=True
```

Restart the server. Playback runs once and stops at end of file; 20x speed affects wall-clock time only (sample time is always 0.5 seconds). This capture has a labelled onset at 258.5 seconds in sample time. The API will display replay rather than hardware, and after replay ends its last reading is explicitly not current. Use a fresh database or acknowledge old alerts if running repeated demos. Other capture names are listed in `captures/manifest.csv`.

### API

| Endpoint | Purpose |
| --- | --- |
| GET `/api/status` | Source, current run ID, calibration/quality/replay status, model, freshness and active alarm |
| GET `/api/sensors/latest` | Current run's last processed values, source and freshness |
| GET `/api/risk/current` | Current run's last assessment with feature and model metadata |
| GET `/api/risk/history?limit=50` | Recent stored assessments across runs |
| GET `/api/sensors/recent?limit=50` | Recent stored sensor samples across runs |
| GET `/api/alerts/` | Unacknowledged stored alerts, including earlier runs |
| POST `/api/alerts/{id}/acknowledge` | Acknowledge an alert (does not reset the physical alarm gate) |
| POST `/api/ai/explain` | Explain current run's last assessment, with retrieved local sources |

If `current` is false, the reading is historical or unavailable, not a current condition. The database is `backend/landslide_v2.db` by default. Existing original databases are untouched.

## Reproduce training and testing

From `backend/` with the environment activated:

```powershell
python -m training.ingest_captures --captures-dir captures
python -m training.train_model --data-dir training/data/train
python -m training.evaluate_holdout --train-dir training/data/train --test-dir training/data/test
python -m unittest tests.test_pipeline -v
python -m tests.test_api_replay
```

The raw captures, manifest, processed CSVs, and generated model are included. The test script evaluates the already-fitted artifact; no test frames are used in fitting or model selection. Five-fold stratified group cross-validation on train sessions selects the model by mean hazard F1. There are no duplicate raw capture file hashes or session IDs across splits.

| Metric | Result |
| --- | ---: |
| Raw train / test frames | 14,160 / 6,600 |
| Usable train / test rows | 13,621 / 6,354 |
| Train CV F1, random forest | 99.15% |
| Train CV F1, logistic regression | 59.51% |
| Held-out demo accuracy | 99.81% |
| Hazard precision / recall / F1 | 99.44% / 99.44% / 99.44% |
| True negative / false positive / false negative / true positive | 5273 / 6 / 6 / 1069 |
| Safe sessions with alarm | 0 of 6 |
| Hazard sessions missed | 0 of 6 |
| Mean first-alarm lead relative to synthetic onset | -1.33 s (late) |
| Lead-time range | -3.5 to -0.5 s (all late) |

The six hazard sessions were detected, but not before the supplied label onset. Do not call this a demonstrated early prediction capability. See `training/raw_audit.json`, `train_report.json`, `holdout_report.json`, `unit_tests.txt`, and `api_test.txt` under `backend/training/` for actual run outputs.

## Processing and design changes

- Higher ADC means wetter for both analog sensors, matching the provided raw data contract. Soil percent is a normalized wetness proxy, not calibrated volumetric moisture. The old API name `rain_mm_hr` is retained for compatibility but represents a 0–40 wetness proxy; `rain_wetness_pct` exposes the 0–100 version.
- A new per-session pipeline uses 20 valid startup samples for median distance, gravity direction and gyro bias. Start from a known stable setup, not during movement; there is no automatic recalibration during a run. It rejects nonfinite/out-of-range data, excludes echoes outside 2–150 cm, tolerates up to three consecutive invalid distances (marked degraded), and stops scoring on longer dropout or invalid IMU data. The limits, 5-frame smoothing, and relative displacement magnitude are demo engineering choices, not sensor or field calibration.
- Relative tilt uses vector angle rather than assuming gravity on Z. Vibration is the magnitude of the gyro residual, not a seismic identification. This model assumes actual MPU6050-compatible gyro measurements; an accelerometer-only board emitting fabricated zeros is not validated.
- Training and inference share the same nine features and ordering. Rules are shown independently from the classifier score. The demo classifier score determines risk bands in demo mode; illustrative rules alone drive the hardware fallback. Scores are not calibrated probabilities. Three consecutive scores >=50 raise a prototype alert; five below 40 clear the active gate. Invalid frames reset consecutive counts and freshness is explicit.
- Explicit steady simulation, replay or serial hardware modes replace silent fallback. Replay uses 0.5 s sample spacing. For serial, the firmware must emit one JSON object per 0.5 s at 115200 baud. Physical timing jitter and device communication are not validated here.
- Agents are modular deterministic sensor/rain/movement interpreters with geology and historical retrieval, and optional Groq generation. The default RAG is local TF-IDF cosine retrieval, filtered by category and returning source filenames/chunk IDs/text. The knowledge base has internal prototype notes and synthetic scenario descriptions only, not a verified scientific corpus or real regional event inventory. The original neural embedding modules remain in the repo for future development; they are not used by the default retrieval path.

### Optional LLM explanation

Install `python -m pip install -r requirements-ai.txt` and set `GROQ_API_KEY` in `.env` only if you want to send the assessment and retrieved notes to Groq. The deterministic explanation remains authoritative within this demo; the optional generated text is separate and must be reviewed. No live Groq or external embedding service was tested. Never commit `.env`.

### Physical Arduino mode (not validated)

Stop the server. Set `SIMULATE_HARDWARE=False`, clear `REPLAY_FILE`, and set `SERIAL_PORT=COM3` (replace with your actual port), `SERIAL_BAUDRATE=115200`. Close Arduino Serial Monitor before starting. The demo model is never loaded in hardware mode. A missing serial library/port causes startup to fail rather than simulating data. Check actual chip type, analog polarity, mounting, baseline stability, ultrasonic geometry, null handling and firmware first. The original ZIP contained no `.ino` firmware, so this release does not claim any firmware changes or hardware tests.

## Next real milestone

Collect independent labelled hardware sessions across conditions and days, with known safe starts and independently recorded onset times. Validate sensor calibrations, failure handling, long-term false alarms and prediction lead time. Add verified geological documents and genuine historical inventory with location/provenance to the retrieval corpus. Only after a separate real-data validation protocol should the team consider changing the hardware-mode model restriction. A production system would additionally need authentication, robust storage/telemetry, operational monitoring, field validation and review by qualified geotechnical professionals.
