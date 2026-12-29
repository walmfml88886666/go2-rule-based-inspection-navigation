"""Public results audit and small synthetic checks for the offline XT16 tools."""

import json
import struct
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from tools.xt16 import front, overlap

DATA = Path(__file__).resolve().parents[1] / "docs/data/xt16"


class MappingTests(unittest.TestCase):
    def test_published_scores(self):
        counts = np.zeros(4, dtype=int)
        for scene in json.loads((DATA / "results.json").read_text())[
            "recordings"
        ].values():
            path = DATA / scene["scores"]
            self.assertEqual(front.digest(path), scene["scores_sha256"])
            v = np.loadtxt(path, delimiter=",", skiprows=1)
            deskew = scene["deskew"]
            self.assertEqual(v.shape, (deskew["kept"], 3))
            self.assertTrue((v >= 0).all())
            self.assertEqual((v[:, 2] < v[:, 0]).sum(), deskew["improved"])
            for p, key in [(50, "median_mm"), (95, "p95_mm")]:
                np.testing.assert_allclose(
                    np.percentile(v, p, axis=0), deskew[key], atol=5.01e-6, rtol=0
                )
            counts += [
                scene["clock"]["test"],
                deskew["attempted"],
                deskew["kept"],
                deskew["improved"],
            ]
            if "overlap" in scene:
                z = scene["overlap"]
                self.assertEqual(sum(z["fold_counts"]), z["pairs"])
        np.testing.assert_array_equal(counts, [6684195, 2939, 2934, 2267])

    def test_drift_and_holdout(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.pcap"
            with path.open("wb") as f:
                f.write(bytes.fromhex("d4c3b2a1") + bytes(20))
                for t in (0, 60, 120):
                    for j in range(4001):
                        # Exactly one held-out packet per window. Inject 1 ms
                        # only there to catch accidental use of test offsets.
                        sec = 1000 + t + (10 if j == 4000 else 0)
                        row = bytearray(626)
                        us = 399900 if j == 4000 else j * 200
                        host_us = us + 2 * (sec - 1000) + (1000 if j == 4000 else 0)
                        struct.pack_into("<IIII", row, 0, sec, host_us, 610, 610)
                        struct.pack_into(">I", row, 613, sec)
                        struct.pack_into("<I", row, 617, us)
                        f.write(row)
            r = front.clock(path)
            self.assertEqual(r["test"], 3)
            self.assertAlmostEqual(r["ppm"], 2, places=3)
            self.assertAlmostEqual(r["p95_ms"][1], 1, places=3)
            with path.open("ab") as f:
                f.write(b"x")
            with self.assertRaises(ValueError):
                front.clock(path)

    def test_rotating_lidar(self):
        # A level plane seen with increasing roll about LiDAR X (body Y).
        t = np.linspace(0, 0.1, 1440)
        x = 2.5 * np.cos(20 * np.pi * t)
        y = 2.5 * np.sin(20 * np.pi * t)
        c, s = np.cos(0.6 * t), np.sin(0.6 * t)
        data = np.zeros(len(t), dtype=[("xyz", "<f4", 3), ("pad", "V6"), ("t", "<f8")])
        data["xyz"] = np.column_stack([x, c * y - 0.485 * s, -s * y - 0.485 * c])
        data["t"] = t
        fields = [
            SimpleNamespace(name=k, offset=o)
            for k, o in zip(
                ("x", "y", "z", "intensity", "ring", "timestamp"), (0, 4, 8, 12, 16, 18)
            )
        ]
        cloud = SimpleNamespace(
            height=1,
            point_step=26,
            is_bigendian=False,
            fields=fields,
            data=data.tobytes(),
        )
        imu = np.zeros((23, 4))
        imu[:, 0] = np.linspace(-0.005, 0.105, 23)
        imu[:, 2] = 0.6
        raw, identity, aligned = front.scan_scores(cloud, imu)
        self.assertGreater(min(raw, identity), 1)
        self.assertLess(aligned, 0.001)
        self.assertIsNone(front.scan_scores(cloud, imu[4:]))
        self.assertIsNone(front.scan_scores(cloud, np.delete(imu, [4, 5, 6], axis=0)))

    def test_sloping_surface_and_frame_offsets(self):
        obs = np.array(
            [
                [k * 10, 0, i, k * 0.2 + bias]
                for k in range(-10, 10)
                for i, bias in enumerate([0.0, 0.04, -0.03])
            ]
        )
        stats = overlap.evaluate(obs, 4)
        self.assertEqual(stats["fold_counts"], [8] * 5)
        self.assertLess(stats["p50_mm"][2], 3)
        i, j, d, _ = overlap.pairs(obs)
        self.assertEqual(overlap.solve(i, j, d, 4, True)[3], 0)
        with self.assertRaises(ValueError):
            overlap.evaluate(obs[:6], 4)

    def test_outlier_influence(self):
        d = np.array([0.02] * 20 + [0.32])
        i = np.zeros(len(d), dtype=int)
        ls, robust = (overlap.solve(i, i + 1, d, 2, flag) for flag in [False, True])
        self.assertLess(abs(robust[1] - 0.02), abs(ls[1] - 0.02))


if __name__ == "__main__":
    unittest.main()
