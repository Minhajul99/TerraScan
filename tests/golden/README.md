# Golden files

Real Sentinel-1 and Sentinel-2 pixels from tile `32622-0133-2071`, on the edge of the 2025 Kingston burn, with the composites the pipeline made from them. The tests fail when the pipeline output changes.

- `kingston_s2.npz`: up to 4 scenes per window, 10 bands plus SCL, and the expected median and observation count.
- `kingston_s1.npz`: VV and VH passes per window, and the expected log ratios.

If a change in output is intended, run `python tests/golden/build_fixtures.py` (needs the network), bump `PIPELINE_VERSION`, and check what moved. The files load with `allow_pickle=False`.

Contains modified Copernicus Sentinel data 2025, from Microsoft Planetary Computer.
