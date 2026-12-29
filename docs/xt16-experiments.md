# XT16 mapping experiments

[Mapping pipeline](mapping.md) · [Summary and input digests](data/xt16/results.json) · [Analysis tools](../tools/xt16/)

These offline tests use four Go2 recordings. S and L label the small and large scenes in each environment. The three tests start from different products of the pipeline. Their gains cannot be added together or used to explain individual portions of the [1,040 s end-to-end comparison](mapping.md#matched-indoor-mapping-comparison).

![Before and after residuals for the four recordings](../assets/xt16-components.png)

## Packet timing

The laser and receiving computer keep separate clocks. For each packet we compute host arrival time minus sensor time. We compare a single median offset with a line fitted to the offset over time. Both use the same training packets.

| Recording | Duration (s) | Test packets | Slope (ppm) | Fixed P95 (ms) | Drift model P95 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: |
| Indoor S | 312.104 | 704,479 | 2.710 | 0.417 | 0.033 |
| Indoor L | 1,096.855 | 2,501,200 | 3.604 | 1.879 | 0.044 |
| Outdoor S | 670.096 | 1,524,122 | 2.769 | 0.876 | 0.046 |
| Outdoor L | 857.202 | 1,954,394 | 2.045 | 0.829 | 0.032 |

Divide elapsed sensor time into one-minute windows. Take up to the first 4,000 packets in each window with at least 50 packets. The fixed model pools their offsets. The drift model fits a slope and intercept by least squares to the window medians of elapsed host time and offset. Test on remaining packets at least five seconds into each window. P95 is the 95th percentile of the absolute residual.

The line uses information from the whole recording, including future windows. Arrival times include transport and scheduling delays. The comparison measures how well the model predicts the observed offset offline. It cannot measure absolute synchronization to the IMU or establish an online latency guarantee.

## Rotational deskew

Each dot below represents one scan. The horizontal axis shows its original plane residual. The vertical axis shows the residual after applying the gyro in LiDAR coordinates. Points below the white diagonal improved. Both axes use the same logarithmic scale in all panels.

[![Paired scan residuals. Indoor S has the weakest improvement rate, with 167 of 312 below the diagonal. Outdoor L has 756 of 856 below it.](../assets/xt16-scans.png)](../assets/xt16-scans.png)

| Recording and paired scores | Kept / sampled | Raw (mm) | Body axes (mm) | LiDAR axes (mm) | Lower than raw | P95 raw → LiDAR (mm) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Indoor S](data/xt16/indoor-s.csv) | 312 / 313 | 8.53 | 9.32 | 6.50 | 167 | 27.57 → 23.26 |
| [Indoor L](data/xt16/indoor-l.csv) | 1,096 / 1,097 | 9.45 | 11.02 | 6.63 | 818 | 26.81 → 25.18 |
| [Outdoor S](data/xt16/outdoor-s.csv) | 670 / 671 | 7.97 | 9.10 | 3.81 | 526 | 21.59 → 18.10 |
| [Outdoor L](data/xt16/outdoor-l.csv) | 856 / 858 | 8.21 | 9.66 | 3.42 | 756 | 19.73 → 15.83 |

The three central columns report medians over retained scans. Simply applying the body gyro in the wrong frame increased every recording's median. After axis alignment, **2,267 scans improved and 667 worsened** relative to raw. A smaller median can coexist with many regressions, especially in Indoor S.

1. Read every tenth scan in bag timestamp order, starting with the first. Require a duration strictly between 90 and 110 ms, IMU coverage bracketing the scan within a 10 ms margin and no IMU gap over 10 ms. Keep the bag timestamps fixed for all three conditions.
2. Select near-ground returns once in the raw frame. Horizontal range must be between 1.25 and 3.75 m and Z within 0.18 m of −0.485 m. Alternate 15° azimuth sectors between fitting and testing. Require at least 100 returns in each split. Five of 2,939 sampled scans failed the combined eligibility checks.
3. Compare raw returns, gyro rotation with unchanged axes, and gyro rotation with the [mounting transform](mapping.md#mounting-transform-and-attitude-fusion). Integrate each angular-rate component over IMU intervals and interpolate the accumulated angles at each return. Apply rotations in X, Y, Z order. This isolates rotation and omits translation, pose optimization and any additional clock refit.
4. Fit a separate plane $z=ax+by+c$ in the training sectors for each condition, using five weighted least-squares passes. Above 20 mm perpendicular distance, weight each return by 20 mm divided by its distance. Score the median absolute perpendicular distance in the withheld sectors. Summarize those scan scores without weighting dense scans more heavily.

Slopes, steps, moving objects and non-ground returns can affect this local planarity measure. Consecutive scans share scene structure. These are paired descriptive statistics on four recordings.

## Keyframe height alignment

**Offline research prototype.** Different passes may assign the same patch of ground different heights. Estimate one vertical shift per keyframe from those disagreements. Each patch can have its own elevation, so a ramp need not become a flat floor. The experiment scores proposed shifts in memory and leaves the original poses, maps and navigation inputs intact.

| Map | Keyframes | Held-out pairs | Median (mm) | P95 (mm) |
| --- | ---: | ---: | ---: | ---: |
| Indoor S | 385 | 70,268 | 12.47 → 6.47 → **5.81** | 54.02 → **50.41** → 50.53 |
| Outdoor S | 1,349 | 332,204 | 16.54 → 8.42 → **8.34** | 61.34 → 35.48 → **35.38** |
| Outdoor L | 2,483 | 603,413 | 14.66 → 10.04 → **10.00** | 60.35 → **42.80** → 42.88 |

Values read left to right as **original → regularized least squares → robust fit**. Indoor L lacks the matching dense frame archive required for this test. Most of the median reduction comes from estimating the shifts. Robust weighting further reduces all three medians, but ordinary least squares gives slightly smaller P95 values on two maps.

### Constructing and fitting overlaps

- Use full, mapped returns within 3 m horizontally of each pose and within 0.20 m of its expected ground height (pose Z minus 0.485 m). In each 0.20 m XY cell and frame, require five or more returns and an interquartile range at most 50 mm. Take the median height. For each quantile, round the zero-based rank $(n-1)p$ to the nearest integer, rounding ties up.
- Require at least three observing frames per cell. Pair the earliest frame $i$ with each later frame $j$ in that cell. Let $d_{ij}$ be their observed height difference, earlier minus later. For vertical shifts $b$, minimize the following objective in metres.

```math
\min_b \sum_{(i,j)} \rho(d_{ij}+b_i-b_j) + \tfrac{1}{2}\sum_i \lambda_i b_i^2
\qquad
\lambda_0=2500,\quad \lambda_{i>0}=1
```

The first pose provides a soft anchor. A frame with no training edges retains zero shift. Use half squared error for the ordinary fit and Huber loss with a 50 mm threshold for the robust fit (eight iteratively reweighted sparse solves, starting with unit weights).

### Testing on withheld map tiles

Group cells into 2 m square tiles. For integer cell indices $(u,v)$ assign the entire tile to fold `(floor(u/10) + 3*floor(v/10)) mod 5`. Train on four folds, evaluate on the fifth and repeat for all five. Pool absolute out-of-fold pair residuals before computing percentiles. All observations of a cell stay together. Keyframes can still be shared between training and testing.

**Where it fails.** On Indoor S the robust P95 increased in folds 1 and 2 (zero-based), from 60.01 to 61.57 mm and from 55.32 to 59.14 mm. Repeated observations can agree on a biased height. The test cannot validate absolute elevation, distinguish every step from a registration error or justify deploying the correction on the robot.

## Reproducing the checks

From the repository root with Python 3.12, the public data support a scan-by-scan audit and both plots. The plots also need Pillow and the DejaVu Sans regular and bold fonts.

```bash
python -m pip install -r requirements.txt
python -m unittest tests.test_xt16_mapping
python -m pip install Pillow
python -m tools.xt16.plot
```

The test verifies the CSV digests, recomputes the scan medians, P95 and improvement counts, and exercises synthetic clock drift, rotating scans, sloped terrain, missing data and outliers. CSV rows keep the three scores paired and are sorted by raw score. They omit time, location and point coordinates.

### Reprocessing compatible raw inputs

The original PCAPs, IMU bags and dense frame archives are private. The public XYZ maps lack the timing and frame correspondence needed for a full rerun. With compatible inputs, run the following in a separate environment with NumPy, SciPy and `rosbags` installed. The recorded runs used Python 3.12.16, NumPy 2.5.5, SciPy 1.18.1 and rosbags 0.11.10.

```bash
python -m tools.xt16.front lidar.pcap bag_0.db3 --scores new-scores.csv
python -m tools.xt16.overlap dense-map-directory
```

- [Packet and scan analysis](../tools/xt16/front.py) expects a little-endian microsecond PCAP of fixed 610-byte XT16 Ethernet frames and a closed ROS 2 Humble SQLite bag with CDR messages on `/imu/data` and `/lidar_points`. Each little-endian 26-byte point contains XYZ, intensity, ring and an absolute timestamp in seconds. The optional score file must be new.
- [Overlap analysis](../tools/xt16/overlap.py) expects uncompressed binary `GlobalMap_Dense.pcd` (XYZ and intensity), `transformations.pcd` (XYZ, intensity, roll, pitch, yaw and double-precision time) and `DenseGeometry.frames.tsv` (header, then zero-based frame index, time in seconds and point count). Points must be contiguous in frame order.
- Both commands print JSON. Compare the metrics and input SHA-256 values to the [recording summaries](data/xt16/results.json). A second pass matched all four packet/scan reports and all three overlap reports. Raw input digests document identity, while independent recomputation of timing and overlap statistics still requires those inputs.
