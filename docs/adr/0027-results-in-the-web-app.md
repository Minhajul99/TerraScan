# ADR 0027: Results in the web app: photos, explanations and colours

- Status: Accepted. In Azure, the explain service reads Blob Storage with its own identity ([ADR 0035](0035-manual-azure-setup-and-identities.md)).
- Date: 2026-12-24
- Spec: §3 (main flow), §7.7 (explainability), §10.4 to §10.6 (caches, merge, files), §11 (data model), §12 (API), §15.3 (headers), §15.9 (not exposed)
- Builds on: [ADR 0009](0009-sse-for-job-status.md), [ADR 0023](0023-local-pipeline.md), [ADR 0025](0025-frontend-tools-and-basemap.md)

## Context

The main flow shows images from before and after the fire, and Grad-CAM for one tile. Neither existed: `results` had no image layers (ADR 0023), and the workers have only the ONNX model, which gives no gradients. The severity colours were the usual green to red. For people who do not see red and green apart, Unburned and High looked almost the same.

## Decision

**Photos**

- The worker writes two more files per tile, `before` and `after`: bands B04, B03 and B02 of the same composites that the model saw. Reflectance 0 to 0.3 becomes 1 to 255 with a gamma of 1.6. 0 means no image.
- The merge joins them without clipping to the polygon, so that the ground around the fire is visible. A job has photos only if all its merged tiles have them.
- The paths are new columns in `tile_results` and `results` (migration `0005`). Optical tile results from before this change have no photos. New jobs compute those tiles again. The composites do not change, so `pipeline_version` stays.

**Explanations (Grad-CAM)**

- A service of its own, `python -m terrascan.explain`, in its own image with PyTorch for the CPU. The other images stay small.
- It has no sign-in. So, like TiTiler: no port, no internet, storage read-only. Only the API can reach it.
- The API checks the owner. It then sends paths and a sha256 from our own records, never anything that the user typed. The service accepts only paths in the form that we write.
- `ml/register.py` copies the weights next to the ONNX file, and `model_versions.weights_sha256` holds their hash. The service checks it before it loads them, with `weights_only=True`.
- Grad-CAM uses the last decoder block, as §7.7 says. The score of a class is the sum of its logits over the pixels where the model chose that class. If there are none, the answer is 422 `class_not_there`.
- The composites have to be in the cache. For windows that ended less than 5 days before the job they are not, and the answer is 409 `images_not_kept`.
- The service handles one request at a time.

**Live progress**

- The web app reads the event stream with `fetch` and a small reader of its own, about 40 lines. When the stream stops before the job is finished, it asks `GET /jobs/{id}` and then tries the stream again, every 5 seconds.
- The job id is in the address after `#`, so the page can be loaded again. It is not a secret: the API shows a job only to its owner.
- The token goes only to requests for our own API, never to the server of the basemap. A test checks this.

**Colours**

- Severity: `#5b9aa6` Unburned, `#f0c33c` Low, `#e9762b` Moderate, `#9c1c2e` High, `#5b4bb7` Burned, severity unknown. From Low to High they also get darker. The closest pair has a colour difference (OKLab × 100) of 14.5 for people with red or green blindness. It was 5.1.
- Yellow and orange have little contrast with a light page. So every class also has its name, and the statistics have numbers and outlined bars.
- The page takes its colours from map lichen and fireweed: `#d9dc6a` for the panel, `#2b1230` for text and `#a80f58` for what the user can do. The font is National Park (OFL licence), served by us. This replaces the colours and the font of ADR 0025.
- The basemap is almost grey, so that the results have the strongest colours.
- The squares of a running analysis have colours that nothing else on the page uses: `#2358c9` for ready and `#f7a600` for in progress. The ones in progress breathe slowly, but not for people who asked their system for less motion.

Changed on 26 December 2026: the squares that were ready had the colour of the panel, so a user could not tell them apart. The user also found the title hard to see, and did not notice that the results have several parts. A pale grey panel was tried, but the user preferred lichen. The tabs are dark now, and the open one is white. The title is larger now and stays in view above the results. All text grows with the window, up to 1.5 times on very large screens.

**Panel**

- Every step of the panel has the same order: the way back, the title, the groups of the step, and the main button. The main button stays in view, except on very low screens. The suggested days and the models are shown in short, and the fields and versions unfold.

**Header and help** (added 25 December 2026, after a user found it hard to get information from the page)

- A header over the whole page has the name, the three steps with the one of now marked, and "How it works".
- The results start with the main answers: how much burned, with the disclaimer, and then two cards for the forest and for property (ADR 0031). One sentence says it in plain words, for example "Most plants are gone on 40% of the burned ground", and also how much was hidden by clouds or smoke. The details are in the tabs below. The app therefore asks for the buildings at once, not only when their tab opens.
- The map key and the note at a clicked place say in a few words what a severity class means on the ground, such as "Most plants are gone". The radar layer has other classes, so it does not use these words.
- A question mark explains each technical word, with the mouse, the keyboard or a tap. "How it works" lists the same words. All these texts are in `frontend/src/terms.ts`.

**Small screens**

- An upright phone or tablet, up to 52rem wide: the map stays at the top and the panel scrolls under it. Everything else, also a phone on its side: the panel is beside the map.
- On a small map the key moves to the top and loses its list of colours. The panel has the same classes and colours. On the smallest phones the note at a clicked place leaves out the coordinates.
- `e2e/responsive.spec.ts` checks eight screen sizes, from 320 × 568 to 2560 × 1440, with made-up answers. It needs no services, so the CI runs it.

**Security headers**

- `frontend/staticwebapp.config.json` is the template. The build puts the address of the API into the content security policy. `npm run preview` sends the same headers, so the Playwright test runs with them.

## Alternatives considered

- **Photos from the composites, drawn by TiTiler:** no new files. Rejected: composites are per tile, some are not kept, and their bands need the harmonisation and mask steps first.
- **PyTorch in the worker:** no extra service. Rejected: 1.3 GB more in every worker, for something that few users open.
- **Grad-CAM as a job in the queue:** the same path as other work. Rejected: it takes seconds, and the queue adds waiting and tables.
- **A package for the event stream:** ADR 0009 expected one. Rejected: the format that we use is one line per event.
- **A swipe plug-in for MapLibre:** less code. Rejected: it cannot be used with the keyboard. Ours is a normal slider over a second map.

## Consequences

- A tile result takes two more files.
- Explanations need the weights in storage. Run `python -m terrascan.ml.register` again after migration `0005`.
- Sign-in (T-8.4) has to give its token to `frontend/src/api/token.ts`, and has to add its own address to the content security policy.
- Grad-CAM shows where the model looked. It does not show that the result is right. The page says so.
- Without the explain service, everything else works. Dropping it is an option at gate G5.
