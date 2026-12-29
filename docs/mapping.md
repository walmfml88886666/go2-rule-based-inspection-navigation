# XT16 mapping adaptation and planning layers

The field system builds on [Shan et al., LIO-SAM (2020)](https://arxiv.org/abs/2007.00258) and the [upstream ROS 2 implementation](https://github.com/TixiaoShan/LIO-SAM/tree/237878d58de0e371b95cbcf2944d095a7bd1c70c). LIO-SAM already uses IMU preintegration, scan motion compensation and factor graph optimization. The project adapted that pipeline for the Go2 gait, the XT16 packet format and the sensor mounting geometry.

## From packet time to a dense map

| Stage | Go2 implementation | Why it matters |
| --- | --- | --- |
| Time base | Estimate the trend in host reception time minus LiDAR time across an offline capture. Convert absolute Hesai return timestamps to seconds from the start of each scan. | A constant offset leaves a growing timing discrepancy when the clocks run at different rates. |
| Per-point motion | Integrate angular velocity in LiDAR axes. When odometry brackets the scan, interpolate displacement within it. | Points from opposite ends of a scan see different body poses. The [three-way comparison](xt16-experiments.md#rotational-deskew) isolates the rotation term. |
| Inertial estimation | Use incremental odometry for preintegration, guard against nonpositive time steps and blend roll/pitch toward the onboard attitude estimate. | The blend limits tilt drift. Its weight depends on the mounting transform and IMU behavior. |
| Feature selection | Allow up to 60 edge features per ring sector. Use 0.10 m corner and 0.20 m surface map voxels and a 0.30 m keyframe distance threshold. | This retains more candidate geometry for a 16-channel scanner, with a cost in storage and processing. |
| Dense reconstruction | Transform full deskewed keyframes by their optimized poses and retain frame boundaries separately from the feature map. | Repeated observations can be compared before downsampling. The [experimental height correction](xt16-experiments.md#keyframe-height-alignment) uses this representation. |

The table describes implementation choices. Feature density, translation and preintegration changes have no separate accuracy estimate here. The published analysis tools evaluate recorded data independently of the field executable.

## Mounting transform and attitude fusion

For IMU vectors in frame I, the installed geometry maps body Y to LiDAR X and negative body X to LiDAR Y. Apply this convention to vectors. An attitude quaternion also depends on which direction the software defines its frame transform.

```math
\mathbf{v}_{L}
=\begin{bmatrix}
0 & 1 & 0 \\
-1 & 0 & 0 \\
0 & 0 & 1
\end{bmatrix}\mathbf{v}_{I},
\qquad \Delta z = \max_i z_i-\min_i z_i
```

The project swept the roll/pitch weight after aligning the axes. Each run covered the same 200 s interval starting 400 s into an indoor recording. A stronger attitude correction eventually increased vertical span again.

| Roll/pitch weight | 0 | 0.01 | 0.05 | 0.10 | **0.15** | 0.20 | 0.30 | 0.50 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Trajectory Z span (m) | 1.02 | 0.85 | 0.47 | 0.26 | **0.18** | 0.24 | 0.25 | 0.26 |

These rounded values come from the archived XT16 configuration's tuning log (SHA-256 of the configuration file `6a52495cfb36943670607ff716fb4e83d69e7534e022e23eaa7429ae2ef4beb2`). The minimum is specific to this segment. The archive does not establish an independent test split for the longer comparison below.

## Matched indoor mapping comparison

Both runs processed the first 1,040 s of the same indoor LiDAR and IMU recording, using the same executable. The input rotation and the IMU roll/pitch fusion weight changed together. The white line in the figure is the archived SLAM trajectory projected along the same horizontal axis in both panels. Surface returns are colored by map Z using one palette and the same limits. The plot exaggerates the vertical axis by 4×.

| Configuration | IMU vector rotation | Roll/pitch weight | Keyframes | Estimated trajectory Z span |
| --- | --- | ---: | ---: | ---: |
| Baseline | Identity | 0.01 | 1,162 | 5.966 m |
| Calibrated | −90° about Z | 0.15 | 1,145 | 0.891 m |

The Z span is the difference between the maximum and minimum estimated trajectory elevations. It summarizes this paired run. Absolute height error would require an independent reference. This longer comparison changed both settings together. It cannot isolate the effect of the rotation. [Measured values and source digests](data/mapping-calibration-ab.json)

![Same-scale indoor replay with paired surface clouds and trajectories](../assets/mapping-calibration-ab.jpg)

[Four-recording component experiments](xt16-experiments.md) · [Back to the overview](../README.md#xt16-lidar-inertial-mapping)

## Planner implementation

The delivered indoor and outdoor `inspection_planner.py` compute a local ground surface on a 0.15 m XY grid. For a populated cell within 3.0 m of the nearest mapping pose, the algorithm subtracts the 0.485 m LiDAR mount height from that pose and allows elevation change up to a 25° slope plus 0.16 m step and 0.05 m noise margins. It then takes the 15th percentile of returns below that ceiling. Cells with no surviving returns use the trajectory ground estimate within the supported radius. Cells beyond the radius use the uncapped percentile, and empty cells are unknown at the estimator stage.

The navigation mask counts returns within (0.16, 0.6296) m above the estimated ground. The upper limit is the sum of the 0.485 m mount height, 0.0296 m offset to the LiDAR cap, and 0.115 m clearance margin. The visibility mask counts returns within (0.90, 2.20) m. Each raw mask activates at two returns. The navigation layer can be inflated for footprint clearance; the view layer supports ray sampling from an observation pose towards a target and stops short of the target itself. These are planning rules for the project's geometry model.

## Observation-pose selection

The 3D [principle diagram](../assets/navigation-sight-layers-414ad3e25f94.png) separates two operations: classifying a grid cell by height-band return counts, and screening possible observation positions around an annotated target. Its A/B/C positions and obstacle geometry are illustrative, not measurements or an exhaustive planner trace.

The checked original `observation_point` implementation prefers positions from the recorded mapping trajectory. It screens target distance, the XY line-of-sight mask and camera elevation, scoring accepted positions by their distance from the desired observation range. Three stages widen the search: the preferred distance band with the standard sight test; a wider distance band with a shorter target exclusion margin; then a stage that can omit the sight test. A trajectory position is not rechecked with `is_free` in this branch.

If no trajectory candidate is accepted, grid-ring and spiral fallbacks check the inflated navigation obstacle mask with `is_free`, the visibility mask along the XY ray, and camera elevation against half the vertical field of view. The sight sampler excludes the final segment next to the target (normally 0.5 m, or 0.35 m in the relevant fallback). This is a height-band occupancy heuristic, not a 3D optical ray tracer. If all searches fail, the planner returns an invalid fallback pose for review.

Thus the navigation layer influences grid-based stance clearance and the visibility layer influences target-facing sight checks, alongside distance, local ground height, camera limits and candidate source. Passing a count test alone does not prove physical reachability or image visibility. The diagram places Go2 meshes on the ground at candidate base poses, with ground arrows for yaw and upward camera-to-target lines for elevation. Front-camera anchors are illustrative, not calibrated; the 3D lines explain orientation while the implemented sight check remains a height-band XY-mask test. The diagram's accepted C represents a successful illustrative case; it does not imply that every recorded pose passed both masks without relaxation.

The route uses Dijkstra graph distances for waypoint legs and applies visit-order and observation checks separately. [System workflow](system.md)
