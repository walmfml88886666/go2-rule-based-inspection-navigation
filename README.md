# Go2 Patrol: Rule-Based Navigation for Indoor and Outdoor Quadruped Inspection

Rule-based quadruped navigation and inspection on Unitree Go2 EDU. The supervised workflow uses measured LIO-SAM maps, dual-layer geometric constraints and Dijkstra routes, linked to recorded trajectories and inspection photographs.

![ROS 2 Humble field stack](https://img.shields.io/badge/Field%20stack-ROS%202%20Humble-334b80)
![Python 3.11 audit](https://img.shields.io/badge/Route%20audit-Python%203.11-2776aa)
![MuJoCo 3.10.0](https://img.shields.io/badge/Simulation-MuJoCo%203.10.0-087e72)
[![Repository rights and attribution](https://img.shields.io/badge/License-Rights%20notice-9a6240)](LICENSE)

[Overview](#overview) · [Mapping](#xt16-lidar-inertial-mapping) · [Datasets](#datasets) · [Field demos](#field-demos) · [Simulation](#slam-map-physical-simulation) · [Route audit](#run-the-route-audit) · [Acknowledgments](#acknowledgments) · [License](#license)

## Overview

[![Measured outdoor map with eight planned observation stops, paired field views and inspection workflow](assets/system-overview-555c7b5c4d08.png)](docs/system.md)

[Full-size overview](assets/system-overview-555c7b5c4d08.png) · [Inspection workflow](assets/figure-panels/inspection-workflow.png)

### Measured scenes in 3D

| Indoor roof cutaway | Outdoor environment |
| :---: | :---: |
| [![Oblique orbit of the measured indoor scan with a display-only roof cutaway](assets/indoor-scene-tour.webp)](assets/indoor-scene-tour.mp4?raw=1) | [![Oblique orbit of the measured outdoor scan showing building facades, supports and vegetation](assets/outdoor-scene-tour.webp)](assets/outdoor-scene-tour.mp4?raw=1) |

Height encodes measured map Z in metres. The orbit reveals the original scan geometry. The indoor display removes overhead points to expose interior walls and room layout. [Rendering methods and comparisons](docs/visual-comparison.md)

<a name="xt16-mapping-calibration"></a>

## XT16 LiDAR-inertial mapping

The Go2 can roll and pitch while the XT16 completes a single scan. To place each return in the map, our LIO-SAM pipeline estimates when it arrived, how the robot moved during the scan and how the sensor was oriented.

| Stage | What changed | What we checked |
| --- | --- | --- |
| Packet timing | Fit clock drift across the recording instead of applying one fixed offset. | Held-out packet timing residuals fell in all four recordings. |
| Motion compensation | Convert each return's timestamp to scan time, rotate Go2 angular rates into the LiDAR frame and correct each point for motion. | The near-ground plane residual fell in **2,267 of 2,934 scans**. Using the original body axes raised the median in every recording. |
| Pose estimation | Align the IMU axes and tune the roll/pitch fusion weight on a short indoor segment. | The estimated trajectory's vertical span fell from **5.97 m to 0.89 m** in a matched indoor replay. |

### Indoor lap before and after calibration

The white line traces the estimated trajectory over 1,040 seconds. Both runs used the same recording and executable. The right panel combines a −90° rotation about Z with a weight change from 0.01 to 0.15. Both views magnify height by 4×.

![Side views of the same indoor lap. The baseline trajectory slopes across the room and the calibrated trajectory stays closer to level.](assets/mapping-calibration-ab.jpg)

### Component tests across four recordings

The first two tests compare a fixed offset with a drift model, and raw scans with gyro-corrected scans. The third evaluates an **offline prototype** that adjusts keyframe heights where different scans observe the same patch of ground. It reduced median disagreement on all three available dense maps. Two indoor test folds had larger 95th-percentile residuals.

[![Before and after values for packet timing, within-scan planarity and between-keyframe height agreement across small and large indoor and outdoor recordings](assets/xt16-components.png)](docs/xt16-experiments.md)

S and L denote the small and large scenes. Each column measures a different form of internal consistency. Absolute map accuracy requires independent ground truth. The prototype leaves the field maps unchanged.

[Mapping pipeline and calibration sweep](docs/mapping.md) · [Paired scan plots, controls and limitations](docs/xt16-experiments.md) · [Results](docs/data/xt16/) · [Analysis code](tools/xt16/)

## Navigation and line-of-sight layers

[![3D height bands and grounded Go2 candidate poses with camera-to-target viewing rays](assets/navigation-sight-layers-414ad3e25f94.png)](docs/mapping.md)

The planner estimates local ground from the point cloud and the nearest recorded mapping pose. Near the trajectory, a height ceiling filters canopy and overhead returns before the ground percentile is computed. Here $g_k=z_k-0.485$ m and $d_c$ is the horizontal distance from cell $c$ to that pose.

```math
\begin{aligned}
z_{\max}(c) &= g_k+d_c\tan(25^\circ)+0.16+0.05,\\
\hat g_c &= Q_{0.15}\bigl(\{z_i : z_i\le z_{\max}(c),\ i\in c\}\bigr).
\end{aligned}
```

In each 0.15 m cell, the two masks count returns in different bands above $\hat g_c$. The navigation layer checks body clearance. The line-of-sight layer samples XY rays through the higher-obstruction mask. Candidate poses are drawn from the recorded trajectory first, with grid searches as fallbacks; distance and camera elevation also affect selection. Some fallback stages relax visibility, so the diagram illustrates the checks rather than a universal safety guarantee. [Pose-selection rules](docs/mapping.md#observation-pose-selection)

```math
\begin{aligned}
n_c(a,b) &= \sum_{i\in c}\mathbf{1}(a\lt z_i-\hat g_c\lt b),\\
N(c) &= \mathbf{1}(n_c(0.16,0.6296)\ge 2),\\
V(c) &= \mathbf{1}(n_c(0.90,2.20)\ge 2).
\end{aligned}
```

## Datasets

Download the [indoor and outdoor datasets](datasets/). Each includes a metric XYZ point cloud, planned route and ordered observation poses in a shared local frame.

## Field demos

| Indoor inspection | Outdoor gravel crossing |
| :---: | :---: |
| [![Go2 walking to an indoor inspection target](assets/field-exterior-indoor.webp)](assets/field-exterior-indoor.mp4?raw=1) | [![Go2 walking from pavement onto gravel](assets/field-exterior-outdoor.webp)](assets/field-exterior-outdoor.mp4?raw=1) |

### Indoor mission replay · 22/22 captures

[![Full recorded indoor trajectory and capture timeline through 22 of 22](assets/indoor-mission-replay.webp)](assets/indoor-mission-replay.mp4?raw=1)

## SLAM-map physical simulation

MuJoCo simulations evaluate Go2 navigation on terrain and obstacle models derived from measured indoor and outdoor SLAM maps. In each run, the task is to follow a planned inspection route, pause at designated observation poses, and return to the start. [Recorded simulation results](docs/data/slam-physics-results.json)

**Outdoor · 8/8 inspection stops and return**

[![Enlarged outdoor measured scene with the simulated Go2 and a synchronized mission-context inset](assets/slam-outdoor-route.webp)](assets/slam-outdoor-route.mp4?raw=1)

**Indoor · safety stop and field obstacle response**

[![One continuous video: logged simulation stop, field wait and resume, and field backoff and bypass](assets/indoor-obstacle-response-b233cb4b2a8e.webp)](assets/indoor-obstacle-response.mp4?raw=1)

[Play MP4](assets/indoor-obstacle-response.mp4?raw=1) · [Evidence and event timings](docs/obstacle-response.md)

The video combines three clearly marked recordings. The simulation ends at its logged contact at 193.258 s after 4/22 observations. The two field runs show the controller waiting and resuming after clearance, or backing up and bypassing a persistent blockage.

## Navigation comparison

[![Recorded indoor and outdoor comparison of the project stack, NavFn A* and NavFn Dijkstra](assets/archived-comparison.webp)](docs/navigation-comparison.md)

## Run the route audit

```bash
python -m pip install -r requirements.txt
python -m examples.offline_audit
```

## Acknowledgments

- [Unitree Robotics](https://support.unitree.com/home/zh/developer/about_Go2) for the official Go2 developer documentation.
- [Hesai Technology](https://www.hesaitech.com/product_downloads/xt32-16/) for the official XT16 LiDAR documentation.
- [University of Electronic Science and Technology of China (UESTC)](https://en.uestc.edu.cn/) for providing equipment and resource support.

## License

The [LICENSE](LICENSE) file describes rights and attribution for the code, documentation, datasets and media. It does not grant a general right to modify or redistribute those materials. See the notice for dataset evaluation and reuse terms. Third-party components remain governed by their respective upstream licenses.
