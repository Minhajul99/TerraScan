# TerraScan

Maps of what a wildfire burned, made from free satellite images.

**Live: <https://blue-mud-041568e0f.4.azurestaticapps.net>** (a map needs a free account; the first page and the credits do not)

After a wildfire, people need to know what burned and where to look first, often while smoke and danger still block checks on the ground. Pick a known fire in Canada or draw an area of up to 500 km², and TerraScan makes:

- **A severity map** (unburned, low, moderate, high) from Sentinel-2 images.
- **An early map of the burned area** from Sentinel-1 radar, which sees through smoke and cloud.
- **A list of buildings and roads that are likely affected,** in Newfoundland and Labrador.
- **The recovery:** how the plants grow back in each summer after the fire.

![The Kingston fire of 2025: the reference made from images of the next summer, the optical map and the radar map](docs/reviews/m10/kingston.png)

*The Kingston fire of 2025. The maps show well where it burned. The optical map calls too much of it Low, see the [evaluation](docs/evaluation.md).*

> TerraScan is a prototype that supports decisions. It does not replace an official damage assessment. One pixel is 10 m wide, so it cannot say whether a single building was damaged.

## How good is it?

Trained on 280 fires across Canada, and tested on 43 fires in Newfoundland and Labrador that the models never saw.

| | Result |
|---|---|
| Severity map | Mean IoU 0.567. A Random Forest gets 0.558, and fixed dNBR thresholds 0.483 |
| Radar map | Mean IoU 0.547, against 0.310 for a threshold. More than a quarter of the test pixels have no radar image |
| First usable image | 4 days after the start of the fire (median), by whichever satellite comes first. 12 days at Kingston |
| Time for a map of 100 km² | 73 s (median) in the load test. On the website, the worker first needs about 40 s to wake up |

The [evaluation report](docs/evaluation.md) has the details, and what the maps get wrong.

## How it works

```mermaid
flowchart LR
    user([Browser]) -->|loads| web[Web app<br/>React, MapLibre]
    user -->|signs in| entra[Entra External ID]
    user -->|asks for maps,<br/>sees the progress| api[API<br/>FastAPI]
    api -->|jobs and results| db[(PostgreSQL<br/>+ PostGIS)]
    api -->|draws map tiles from| files[(Files)]
    api -->|wakes| worker[Worker<br/>ONNX Runtime]
    worker -->|takes tasks,<br/>stores results| db
    worker -->|images, models, maps| files
    worker -->|satellite images| pc[Microsoft<br/>Planetary Computer]
    api -->|why this class?| explain[Explain service<br/>Grad-CAM, not public]
    explain -->|reads| files
```

1. The API cuts the area into squares of 2.56 km and stores one task for each square.
2. The worker takes the tasks, gets the images before and after the fire, and removes clouds and smoke.
3. Two U-Nets predict each square: one severity from optical images, one burned or not from radar. The map uses the optical one wherever there is a clear view, and radar for the rest.
4. The squares are joined, and compared with the buildings and roads.

Squares and images are kept, so the same request takes about 2 seconds the second time, while the worker is awake. In the cloud everything runs on Azure Container Apps, with identities instead of passwords. The worker stops when there is nothing to do.

## Run it on your computer

You need Docker, conda, and Node 22.13 or newer. The commands are for PowerShell.

**The models and training data are not public.** They are in a private container in Azure, so step 3 needs access to it. Without the models, the tests and the web app run, but no map can be made.

```powershell
# 1. Python and its packages
conda env create -f environment.yml
conda activate terrascan
pip install -r requirements-dev.txt -r requirements-ml.txt
pip install -e .

# 2. Settings: then choose three passwords in .env (the first one stands there twice)
Copy-Item .env.example .env

# 3. The models (only with access, see docs/cloud.md)
az login
dvc remote modify --local azure account_name <account>
dvc pull data/models.dvc

# 4. The database, its logins and its data
docker compose up -d
alembic upgrade head
python -m terrascan.db.logins
python -m terrascan.ml.register
python -m terrascan.labels.catalogue
python -m terrascan.exposure.assets <date of a recent Geofabrik extract, like 2026-12-23>

# 5. The API, the worker and the explain service
docker compose --profile app up -d --build

# 6. The web app, on http://localhost:5173
cd frontend
npm ci
npm run dev
```

Locally there is no sign-in: everybody is the same user. [CLAUDE.md](CLAUDE.md) lists every other command, also for training.

**Tests:** `pytest` for Python, and `npm test` in `frontend/`. The tests that need the database are skipped without `.env`.

## Read more

| | |
|---|---|
| [Evaluation](docs/evaluation.md) | How good the maps are, and their limits |
| [Specification](docs/spec.md) | What it does, in detail |
| [Decisions](docs/adr/README.md) | What was chosen, what was rejected, and why |
| Model cards | [Severity](docs/models/sev-r34-1.0.0.md) and [radar](docs/models/sar-r34-1.0.0.md) |
| [Security review](docs/reviews/security.md) | What was checked before the app went public |
| [Cloud settings](docs/cloud.md) | How Azure is set up |
| [Plan](docs/plan.md) and [tasks](docs/tasks.md) | What is done and what is open |
| [Project proposal](docs/terrascan_proposal.pdf) | Where it started |

## Data

Sentinel-1 and Sentinel-2 (Copernicus, through the Microsoft Planetary Computer), the National Burned Area Composite and the Canadian National Fire Database (Natural Resources Canada), ESA WorldCover, OpenStreetMap, and the Canadian building footprints of Microsoft. Each has its own licence. The app lists them all under Credits.
