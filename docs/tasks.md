# TerraScan Task List

Status: Draft v0.2 (2026-12-13), for proposal v2.
Related: [spec.md](spec.md), [plan.md](plan.md)

Each task has an ID, a done condition and its dependencies. Tick the box when the done condition is met. Tasks can be copied into GitHub Issues with the ID in the title.

## M0 Foundations

- [x] **T-0.1** Python project: a conda env from `environment.yml` (Python 3.13, GDAL, rasterio, pyproj and shapely from conda-forge), the requirements files (`requirements.txt`, `-dev`, `-ml`), and `pyproject.toml` (`requires-python >=3.13`) for package and tool config. Pin exact versions in `requirements-lock.txt` so CI and Docker match.
  Done: from a fresh clone, `conda env create -f environment.yml`, `pip install -r requirements-dev.txt`, then `pytest` and `pre-commit run --all-files` pass.
  Status (2026-12-13): done. All hooks and tests pass. Locks were generated on Linux (`python:3.13-slim`): `requirements-lock.txt` (runtime, for images) and `requirements-dev-lock.txt` (CI). `pip-audit` finds no known vulnerabilities. The ML requirements are not locked, because Colab and Kaggle need their own GPU torch builds.
- [x] **T-0.2** Package layout as in `CLAUDE.md` (empty modules).
  Done: imports work. Depends: T-0.1.
- [x] **T-0.3** `docker-compose.yml` with `postgis/postgis:16-3.4` and a healthcheck.
  Done: `SELECT postgis_version()` works.
- [x] **T-0.4** CI workflow: lint, type check and tests on every PR. Depends: T-0.1.
- [x] **T-0.5** ADR template and ADRs from proposal Table VI (sensors, training area, test area, wording, compute, queue/cache, serving, status).
  Done: `docs/adr/template.md`, the index `docs/adr/README.md`, and ADRs 0001–0009.
- [x] **T-0.6** Grid module: UTM zone from centroid, tile ID ↔ bounds, tiles covering a polygon. ADR for the grid and CRS (spec §4).
  Done: unit tests for the round trip, a zone-edge polygon and the 120-tile cap. Depends: T-0.2.
- [x] **T-0.7** ADRs for the severity classes and label rule (spec §6.3) and for the splits (spec §6.4).
- [x] **T-0.8** Canada boundary (StatCan) + 5 km buffer and NL boundary in `config/region/`, with the source and licence noted.
- [x] **T-0.9a** `gitleaks` CI workflow (`.github/workflows/gitleaks.yml`).
- [x] **T-0.9b** `gitleaks` pre-commit hook, GitHub secret scanning and push protection on, `.env.example`.
  Done: a fake key is blocked locally.
- [x] **T-0.10** Dependabot (pip, npm, actions, docker). Actions pinned to SHA. Minimal `permissions:`. Depends: T-0.4.
- [x] **T-0.11** Security baseline ADR (spec §15).

## M1 Data spike (Kingston first)

- [x] **T-1.1** Notebook: STAC search for `sentinel-2-l2a` and `sentinel-1-rtc` over the Kingston 2025 area, from Jun 2025 to Sep 2026.
  Done: scene tables with dates and cloud cover.
- [x] **T-1.2** S2 composite: harmonise, SCL mask, median, obs count. Pre, initial post and extended windows.
  Done: true-colour PNGs look clean.
- [x] **T-1.3** Kingston dNBR (initial and extended) and severity classes. Compare with the CNFDB/NBAC perimeter.
  Done: maps and histograms in `docs/reviews/M1.md`.
- [x] **T-1.4** Smoke-suspect mask on Kingston post-fire scenes. Tune the thresholds (spec Q4).
- [x] **T-1.5** S1 RTC: orbit selection, pre/post composites, VH log ratio over Kingston.
  Done: the burn area is visible in the log ratio. Coverage and latency (first scene after fire start) recorded (spec Q3).
- [x] **T-1.6** Repeat T-1.3 and T-1.5 quickly on 2 other fires (1 NL, 1 outside NL).
- [x] **T-1.7** Time one tile end to end (S2 + S1, pre + post, with halo), 10 tiles, p50/p90. Gate G1 decided.
- [x] **T-1.8** Move the composite code into `terrascan/pipeline/` (`s2.py`, `s1.py`, `indices.py`, `ImageSource` interface) with golden-file tests on small fixtures. Depends: T-1.2, T-1.5.

## M2 Dataset

- [x] **T-2.1** Fire catalogue: load NBAC + CNFDB into `fires`, with ecozone, area and dates.
- [x] **T-2.2** Fire selection script (spec §6.2) with clear-composite checks.
  Done: list of fires with reasons for each one dropped.
- [x] **T-2.3** Label builder: extended dNBR classes inside NBAC, unburned ring, ignore rules, radar labels.
  Done: unit tests on a synthetic raster cover every rule. Depends: T-1.8.
  Also: ground burned in the May 2025 Adam's Cove fire is ignored in the Kingston labels (decided after the M1 review, ADR 0018).
- [x] **T-2.4** Chip exporter: optical 25-channel and radar 6-channel inputs, plus labels, per tile, for each selected fire.
- [x] **T-2.5** Splits: NL test, 15% validation by fire and ecozone, 10 km exclusion buffer. Frozen in `config/splits.toml`.
  Done: a test asserts no fire or tile appears in two splits, and no non-NL tile is within 10 km of an NL fire.
- [x] **T-2.6** DVC init, Azure Blob remote, push.
  Done: a fresh clone + `dvc pull` gives identical data.
  Local part done: `dvc init`, `data/chips` and `data/models` tracked with a hardlink cache, MLflow runs log the chips hash. On 2026-12-29 everything was pushed to a private container in Azure, and a fresh clone + `dvc pull` gave all 14,696 files back, each with the right md5 (`docs/cloud.md`).
- [x] **T-2.7** Dataset report: fires and pixels per class per split. Gate G2 decided.
- [x] **T-2.8** Normalisation stats from train only.

## M3 Baselines

- [x] **T-3.1** MLflow tracking (local file store). MLflow 3 uses a local SQLite file (ADR 0020).
- [x] **T-3.2** Metrics module: mIoU, per-class IoU, F1, confusion matrix, ignore handling.
  Done: unit tests on hand-computed cases.
- [x] **T-3.3** Baseline 1: initial dNBR thresholds, evaluated on NL test fires.
- [x] **T-3.4** Baseline 2: Random Forest on the 25 features.
- [x] **T-3.5** Radar baseline: VH log-ratio threshold, tuned on validation.
- [ ] **T-3.6** Hand-check 300 label pixels on 3 NL fires (spec §9.2).
  An AI model has judged all 300: the same class for 243 of 297, burned or not the same for 282 of 297
  (`docs/evaluation.md`). A check by a person is still missing. The page for it:
  `python -m terrascan.labels.handcheck_page`.
  Sample drawn (`python -m terrascan.labels.handcheck sample`). Waiting for the sheet to be filled in, then `score`.

## M4 Models

- [x] **T-4.1** PyTorch datasets with paired pre/post augmentation.
- [x] **T-4.2** Optical U-Net training script (local GPU, ADR 0021). One full run logged.
- [x] **T-4.3** Optical sweep, max 10 runs.
- [x] **T-4.4** Radar U-Net training and a short sweep.
- [x] **T-4.5** Test-set evaluation on NL fires for all models. Gates G3 and G4 decided.
- [x] **T-4.6** ONNX export, parity test and sha256 file for both models.
- [x] **T-4.7** Model cards (data, metrics, known limits, NBAC independence caveat).
- [x] **T-4.8** 50-tile regression set (validation fires) and the CI model gate.
  Regression set and local gate done (`config/regression_tiles.csv`, `config/models.toml`). The CI scores both registered models again on every push to `main`, and nothing is deployed if one of them got worse (ADR 0046).

## M5 Pipeline (local)

- [x] **T-5.1** Alembic and the schema (spec §11), with GiST indexes and the DB roles (`terrascan_migrate`, `terrascan_api`, `terrascan_worker`).
  The roles cannot log in (ADR 0022). The API's local login came with T-5.2. The worker's comes with T-5.7.
- [x] **T-5.2** FastAPI skeleton: settings, health/ready, error shape, OpenAPI.
  Also the API's local database login (`python -m terrascan.db.logins`).
- [x] **T-5.3** Auth: JWT validation (local test issuer), owner-scoped queries, UUIDs, and a startup guard against `AUTH_DISABLED` outside local.
- [x] **T-5.4** Polygon validation and `/windows/suggest` with the season rule and previous-year shift.
  Done: unit tests for every error code and season edge case.
- [x] **T-5.5** `/fires` endpoint (bbox and year filter).
- [x] **T-5.6** `POST /jobs`: tiling, cache lookup, queue rows.
- [x] **T-5.7** Worker: SKIP LOCKED claim, lease, reaper, retry, dead-letter.
  The merge is a task of its own, which also covers fully cached jobs (ADR 0023).
  Done: an integration test kills a worker mid-task, and the task completes elsewhere.
- [x] **T-5.8** Tile processor: composites (with cache and the freshness rule), smoke mask, both models via ONNX with halo, best-available layer.
  It uses the models of M4, so the dNBR stand-in was not needed.
- [x] **T-5.9** Model loading with the sha256 check. `torch.load(weights_only=True)` wherever torch is used.
- [x] **T-5.10** Merge: mosaic, uncertainty, `severity_stats`, newest-image dates.
  Done: golden test on a 4-tile job.
- [x] **T-5.11** Status endpoints, `/severity`, `/layers`, SSE `/events`.
- [x] **T-5.12** TiTiler in Compose, internal network only, behind the owner-checked layer proxy. (Replaced by T-8.12.)
  Done: no host port, and only fixed blob paths are passed.
- [x] **T-5.13** Rate and daily limits.
- [x] **T-5.14** API hardening: body limit, strict CORS, safe errors, log redaction.
- [x] **T-5.15** IDOR test suite for every owned route.
- [x] **T-5.16** Structured logs and OpenTelemetry (console exporter).
- [x] **T-5.17** End to end: a 100 km² Kingston job in Compose, cold then warm. Timings recorded.
- [ ] **T-5.18** Send the practitioner feedback request (spec Q6). Drafted in `docs/reviews/user-feedback.md`.
- [x] **T-5.19** Hard time limit per tile: run each tile in a process that can be killed (`terrascan/pipeline/isolate.py`), then retry it. Test the image loader on Linux. From the M1 review.
- [x] **T-5.20** Add the Sentinel-1 orbit to the composite cache key (spec §10.4), with an ADR. Two jobs could otherwise share a composite from the wrong orbit. From the M1 review. Before T-5.8.

## M6 Exposure + recovery

- [x] **T-6.1** Asset loader: OSM NL buildings and roads (Geofabrik), Microsoft Canadian Building Footprints for NL, dedupe rule, source dates.
  Done: counts per source logged. Re-running the load is idempotent.
- [x] **T-6.2** Polygonise the best-available layer into `severity_polygons`.
- [x] **T-6.3** Exposure join: buffered buildings with max class, road km per class, `affected_assets`.
  Done: unit test on a synthetic severity raster and hand-made footprints.
- [x] **T-6.4** `/jobs/{id}/assets` with counts, km and GeoJSON. Owner-only, no personal data.
- [x] **T-6.5** Kingston building count vs the official ~200, by source, written up in `docs/reviews/kingston.md`.
- [x] **T-6.6** Recovery job type: (tile, year) tasks, summer composites, per-class means, control ring, recovery index.
- [x] **T-6.7** `POST/GET /jobs/{id}/recovery`.
- [x] **T-6.8** Wording test: no "destroyed" or "damaged" for buildings in the API schema or UI strings.
- [x] **T-6.9** Square edges and too much Low in the optical map (M5 review): compare fixes on validation fires, then decide.
  Decided: no change for now (`docs/reviews/M6.md`). A better model is T-9.10.

## M7 Frontend

- [x] **T-7.1** Vite + React + TypeScript (strict) + MapLibre GL. ESLint, Jest. Add `npm` to `.github/dependabot.yml`.
- [x] **T-7.2** Fire picker (from `/fires`) and polygon draw with area and region checks.
- [x] **T-7.3** Window picker with suggestions, season warning and previous-year shift.
- [x] **T-7.4** Progress: fetch-based SSE with the header token, polling fallback, tile overlay.
- [x] **T-7.5** Layers: before/after true colour, severity, radar, best-available, source. Swipe slider. Newest image dates.
- [x] **T-7.6** Severity stats chart and likely-affected assets table and map, with the disclaimer. Show Low ("possibly affected") apart, and the dates of the building data next to the counts (`docs/reviews/kingston.md`). Extend the wording test (T-6.8) to the UI strings.
- [x] **T-7.7** Recovery chart (per class, with the control line).
- [x] **T-7.8** Grad-CAM overlay (explain worker, `POST /jobs/{id}/explain`).
- [x] **T-7.9** Credits and privacy page: all data licences (ODbL for OSM and Microsoft). Say that map tiles come from Natural Resources Canada, which sees the visitor's IP address (ADR 0025).
- [x] **T-7.10** Security headers in `staticwebapp.config.json`.
- [x] **T-7.11** Playwright test of the main flow against Compose.
- [x] **T-7.12** Choice of background: plain, street or satellite (ADR 0028).
- [x] **T-7.13** Easier drawing with instructions, facts about the area, and a map that answers (ADR 0029).
- [x] **T-7.14** The map in 3D, with real heights (ADR 0030).
- [x] **T-7.15** Header with the steps, explanations of the technical words, and results that start with the main answers (ADR 0027).
- [x] **T-7.16** What burned: areas per kind of land, a forest layer, a property card and new marks on the map (ADR 0031).
- [x] **T-7.17** Faster jobs: neighbouring tiles share their downloads (ADR 0032).
- [x] **T-7.18** Stop a job, and go on with it later (ADR 0032).
- [x] **T-7.19** Recovery on the map: its progress, and one map per summer (ADR 0033).
- [x] **T-7.20** New colours for the progress and the tabs, and a larger title (ADR 0027).

## M8 Cloud

- [x] **T-8.1** By hand in the portal: resource group, PostgreSQL Flexible Server + PostGIS, Blob, Container Apps env, Static Web App, Log Analytics. Write the settings and their checks in `docs/cloud.md` (ADR 0035).
  Done: all of them exist, with their settings in `docs/cloud.md`. The database has its tables and data.
- [x] **T-8.2** Images built in CI, scanned and pushed to GHCR (ADR 0040). (`docker` is already in `.github/dependabot.yml`.)
  Done: the job `images` in `ci.yml` has pushed both images. They are public, and can be downloaded without signing in.
- [x] **T-8.3** Container Apps: api, worker (sleeps without work, max 1, ADR 0041), explain (internal). The API can only read Blob, the worker can also write.
  Done: the environment, the API, the explain service and the worker. A real job woke the worker, which made the map and went to sleep again. On 2026-12-29 the website showed two "Reasons" pictures made in Azure. The first took 39 s, because the explain service was asleep, and the API waits at most 60 s. The next took 1 s.
- [x] **T-8.4** Entra External ID setup and JWT config. In the web app: sign up, sign in and out, and a page for visitors (ADR 0034).
  Done: signing in to a local TerraScan works with a real tenant, by email and by Google. Google lets in only listed test users until T-8.11.
- [x] **T-8.5** Managed identity for Blob and PostgreSQL. Private containers. No account keys.
  Done: the code (ADR 0035), the identities with their roles, the private container, and the database logins of the API and the worker. Account keys are off. In Azure, the worker has read and written files and the database with its identity, the API has read map tiles, and the explain service has read the weights and the images.
- [x] **T-8.6** GitHub OIDC deploy identity scoped to the resource group. Deploy workflow on merge to `main`, after the tests (ADR 0042). The model check in the CI came with T-4.8 (ADR 0046).
  Done: the first deployment, on 2026-12-28, changed the three apps and the website. The website opens the real sign-in page.
- [x] **T-8.7** Network: database firewall with only our addresses (ADR 0039), TLS enforced, internal-only ingress for MLflow and explain. OpenAPI docs off.
  Done when the checks in `docs/cloud.md` confirm it. On 2026-12-28 every check passed: the firewall, TLS, the storage account, the internal ingress of the explain service, and the API without its docs. MLflow is not in Azure. On 2027-01-01 three tries from an address that was not on the list timed out. For this, the developer's rule was removed for two minutes and then added back.
- [x] **T-8.8** Budget alert and Azure Monitor dashboard. Gate G5 decided.
  Done: the budget alert and the dashboard (`config/dashboard.json`). G5 decided on 2026-12-29: yes, the cost is within the budget of 5 CAD per month, and the daily limit stays at 20 maps. The owner moves the subscription to pay-as-you-go before the free account ends, around 2027-01-26 (`docs/cloud.md`).
- [x] **T-8.9** `GET /jobs` and a "My maps" list, so that users find their earlier results again. A map has the name of the known fire with the same area, because a job does not store a name.
- [x] **T-8.10** Delete my account, on the profile page: remove the user's details (ADR 0037), areas, jobs and results, and explain how to remove the account at Microsoft. Before the app is public (ADR 0034).
  Done: the web app, the API and the worker, tested with a stand-in for Microsoft, and with real test accounts on the local app and on the website (ADR 0043). On the website the account had a map, and its files were gone from Azure within a minute. The owner deletes the sign-in by hand.
- [x] **T-8.11** A public privacy policy page. Then complete the branding of the Google app and publish it, so that everybody can sign in with Google (ADR 0034).
  Done: the policy at `/privacy`, open without an account (ADR 0044). The Google app is published since 2027-01-01, and a Google account that is not a test user signed in on the website without a warning.
- [x] **T-8.12** Map tiles from Blob: TiTiler cannot use the identity of a container app (ADR 0035). The API draws the tiles itself, and TiTiler is removed (ADR 0038). Tried in Azure on 2026-12-29.
- [x] **T-8.13** Profile page, with first and last name for every new account, and optional details and a picture (ADR 0036, ADR 0037).
  Done: the web app and the API, tested with a stand-in for Microsoft. With a real account: the names, a profile that is seconds old, and deleting. The city, state and country moved to our database, also in Azure. On the website, a new account got its name, and a city could be added and removed. Since 2027-01-01 Microsoft's sign-up page asks only for the two names, and no account has a city, state or country there any more.

## M9 Evaluation + hardening

- [x] **T-9.1** Kingston case study: severity, radar early estimate, buildings vs the official count, time to first estimate.
  Done: `docs/reviews/kingston.md`. The first map, 12 days after the start, finds 57% of the burned ground, and the one after 30 days 99%.
- [x] **T-9.2** Time-to-first-estimate table for all NL test fires, radar vs optical.
  Done: `docs/reviews/first-estimate.md`. The median is 8 days for radar, 9 for optical and 4 for the first of both. 7 fires in Labrador never got a usable radar image.
- [x] **T-9.3** Recovery results for 2+ NL fires.
  Done: `docs/reviews/recovery.md`, for five fires. After nine summers the worst burned ground of the oldest fire is still at 0.05 of the level of the forest.
- [x] **T-9.4** Locust scenarios for each NFR (spec §13).
  Done: `docs/reviews/load.md`, with `tests/load/run.py`. All targets are met on one computer with the limits of Azure: 73 s for 100 km² with nothing cached, and 1.7 s for the same request again.
  The target of 2 s counts only while the worker is awake (ADR 0041). In Azure a repeat request to a sleeping worker took 47 s on 2026-12-29.
  In a browser, the main flow test (`frontend/e2e/main.spec.ts`) checks that the first map tile comes within 2 s.
- [x] **T-9.5** Cloud fault test: kill a worker replica mid-job.
  Done: `docs/reviews/cloud-fault.md`. The worker was killed while it held 13 of 25 squares. Azure started it again, and no square was lost. The map waited about 10 minutes for the reserved squares.
- [x] **T-9.6** Security scans in CI: `pip-audit`, `npm audit`, Trivy, waivers file. (Start the audits as soon as dependencies land.)
  Done: all four run in `ci.yml`, and pass.
- [x] **T-9.7** ZAP baseline scan and a security review against spec §15.10.
  Done: `docs/reviews/security.md`. No high finding. Three smaller problems were found and fixed: the error page of Azure, no limit for the "Reasons" pictures, and two missing headers. The try from another network is still open in T-8.7.
- [x] **T-9.8** Reproducibility audit of 3 results.
  Done: `docs/reviews/reproducibility.md`. All three chains are complete, and all three results could be made again. The second copy of the training data and MLflow came later the same day (T-2.6).
- [ ] **T-9.9** Practitioner feedback written up, with changes decided.
- [x] **T-9.10** Optical model: decide whether to retrain it, for example on larger crops, against square edges and too much Low (M6 review). Choose on validation fires only.
  Decided: retrain with milder class weights, not with larger crops (`docs/reviews/optical-trials.md`).
- [x] **T-9.11** Train the optical model with milder class weights, score it once on the test fires, and put it live if it is not worse than `sev-r34-1.0.0`.
  It is worse (test mIoU 0.547 against 0.567), so `sev-r34-1.0.0` stays live (`docs/reviews/optical-trials.md`).
- [x] **T-9.12** Square edges: decide whether the optical model gets 512 instead of 320 pixels per square. Measure the time of a map first. Changes the spec (§4, §7.6) and needs an ADR.
  Decided: no. The score stays the same, maps take longer, and the worker runs out of memory (`docs/reviews/optical-trials.md`). So the spec does not change.

## M10 Deliverables

- [x] **T-10.1** Evaluation report: model metrics, baselines, label check, Kingston case study, time to first estimate, limits.
  `docs/evaluation.md`. It says that the label check is missing. Add its result once T-3.6 is scored.
- [x] **T-10.2** README with the architecture diagram, setup and a live link.
- [ ] **T-10.3** 3–5 minute demo video.
  Recorded with `frontend/demo/record.mjs` and `voice.py`: 3 min 27 s of the real app, with captions and a computer voice. Buildings are not marked in it, because likely affected buildings are never public (spec §15.5). Open: publish it, and link it in the README.
- [x] **T-10.4** Final ADR review.
  Done: all 46 records were compared with the code and the spec, and are accepted. Notes point to later changes, and outdated sentences are corrected.
