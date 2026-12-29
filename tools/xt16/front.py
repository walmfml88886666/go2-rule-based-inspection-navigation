"""Independent read-only component checks for the XT16 packet and ROS 2 formats."""

import argparse
import calendar
import hashlib
import json
import sqlite3
from pathlib import Path

import numpy as np
from scipy.spatial.transform import Rotation

CLOUD = "sensor_msgs/msg/PointCloud2"
IMU = "sensor_msgs/msg/Imu"


def clock(path):
    """Host reception vs sensor time. Fixed-size Ethernet XT16 captures only."""
    dtype = np.dtype(
        {
            "names": ["sec", "us", "size", "utc", "micro"],
            "formats": ["<u4", "<u4", "<u4", "V6", "<u4"],
            "offsets": [0, 4, 8, 611, 617],
            "itemsize": 626,
        }
    )
    if (path.stat().st_size - 24) % dtype.itemsize:
        raise ValueError("Expected 610-byte frames with 16-byte PCAP headers")
    with path.open("rb") as stream:
        if stream.read(4) != bytes.fromhex("d4c3b2a1"):
            raise ValueError("Expected little-endian microsecond PCAP")
    data = np.memmap(path, mode="r", offset=24, dtype=dtype)
    if not (data["size"] == 610).all():
        raise ValueError("Unexpected packet size")
    host = data["sec"] + data["us"] * 1e-6
    codes, idx = np.unique(data["utc"], return_inverse=True)

    def seconds(code):
        u = bytes(code)
        if not u[0]:
            return int.from_bytes(u[2:], "big")
        return calendar.timegm((u[0] + (1900 if u[0] >= 70 else 2000), *u[1:], 0, 0, 0))

    sensor = np.array([seconds(k) for k in codes])[idx] + data["micro"] * 1e-6
    offset = host - sensor
    if np.max(np.abs(np.diff(offset))) > 1 or np.any(np.diff(host) < 0):
        raise ValueError("Clock discontinuity")
    elapsed = sensor - sensor[0]
    # Train both estimators on identical packets. No samples from the
    # evaluation portion of a minute are used for fitting.
    minute = (elapsed // 60).astype(int)
    train = np.zeros(len(data), bool)
    centers = []
    for k in np.unique(minute):
        ix = np.flatnonzero(minute == k)[:4000]
        if len(ix) >= 50:
            train[ix] = True
            centers.append([np.median(host[ix]) - host[0], np.median(offset[ix])])
    if len(centers) < 3:
        raise ValueError("At least three usable time windows required")
    x, y = np.array(centers).T
    slope, intercept = np.polyfit(x, y, 1)
    fixed = np.median(offset[train])
    test = ~train & (elapsed % 60 >= 5)
    if not test.any():
        raise ValueError("No held-out packets")
    r = (
        np.stack(
            (
                offset[test] - fixed,
                offset[test] - intercept - slope * (host[test] - host[0]),
            )
        )
        * 1e3
    )
    return {
        "packets": len(data),
        "train": int(train.sum()),
        "test": int(test.sum()),
        "seconds": round(float(elapsed[-1]), 3),
        "ppm": round(float(slope * 1e6), 4),
        "p95_ms": np.percentile(abs(r), 95, axis=1).round(6).tolist(),
        "median_ms": np.median(abs(r), axis=1).round(6).tolist(),
    }


def floor_score(points, test):
    # Fit each arm independently on alternating azimuth sectors, then
    # evaluate the same held-out returns, including outliers.
    A = np.column_stack((points[:, :2], np.ones(len(points))))
    z = points[:, 2]
    weights = (~test).astype(float)
    for _ in range(5):
        beta = np.linalg.lstsq(
            A.T @ (weights[:, None] * A), A.T @ (weights * z), rcond=None
        )[0]
        dist = abs(A @ beta - z) / np.linalg.norm([*beta[:2], 1.0])
        weights = (~test) * np.minimum(1.0, 0.02 / np.maximum(dist, 1e-9))
    return float(np.median(dist[test]) * 1000)


def scan_scores(msg, imu):
    if (
        msg.height != 1
        or msg.point_step != 26
        or msg.is_bigendian
        or [(f.name, f.offset) for f in msg.fields]
        != [
            ("x", 0),
            ("y", 4),
            ("z", 8),
            ("intensity", 12),
            ("ring", 16),
            ("timestamp", 18),
        ]
    ):
        raise ValueError("Unsupported XT16 layout")
    pts = np.frombuffer(
        msg.data, dtype=[("xyz", "<f4", 3), ("pad", "V6"), ("t", "<f8")]
    )
    p = pts["xyz"].astype(float)
    t = pts["t"]
    if len(t) == 0 or not np.isfinite(t).all():
        return None
    start = t[0]
    if not 0.09 < t.max() - start < 0.11:
        return None
    a, b = np.searchsorted(imu[:, 0], [start - 0.01, t.max() + 0.01])
    g = imu[a:b]
    if (
        len(g) < 2
        or g[0, 0] > start
        or g[-1, 0] < t.max()
        or np.max(np.diff(g[:, 0])) > 0.01
    ):
        return None
    # A single mask in the raw scan for all three arms.
    mask = (np.abs(p[:, 2] + 0.485) < 0.18) & (
        np.abs(np.linalg.norm(p[:, :2], axis=1) - 2.5) < 1.25
    )
    p = p[mask]
    test = np.floor(np.arctan2(p[:, 1], p[:, 0]) * 12 / np.pi).astype(int) % 2 == 1
    if min(test.sum(), len(p) - test.sum()) < 100:
        return None
    angles = np.cumsum(g[:, 1:] * np.diff(g[:, 0], prepend=g[0, 0])[:, None], axis=0)
    rpy = np.column_stack([np.interp(t[mask], g[:, 0], v) for v in angles.T])

    # A constant transform to the first return would leave distances unchanged.
    def rotate(a):
        return Rotation.from_euler("xyz", a).apply(p)

    corrected = rpy[:, [1, 0, 2]] * [1, -1, 1]
    return [floor_score(q, test) for q in (p, rotate(rpy), rotate(corrected))]


def deskew(db, score_path=None):
    from rosbags.typesys import Stores, get_typestore

    store = get_typestore(Stores.ROS2_HUMBLE)
    with sqlite3.connect(
        db.resolve().as_uri() + "?mode=ro&immutable=1", uri=True
    ) as con:
        ids = {n: i for i, n in con.execute("SELECT id,name FROM topics")}

        def messages(topic, kind, stride):
            rows = con.execute(
                "SELECT data FROM messages WHERE topic_id=? ORDER BY timestamp",
                (ids[topic],),
            )
            for i, (blob,) in enumerate(rows):
                if i % stride == 0:
                    yield store.deserialize_cdr(blob, kind)

        gyro = []
        for m in messages("/imu/data", IMU, 1):
            w = m.angular_velocity
            gyro.append(
                [m.header.stamp.sec + m.header.stamp.nanosec * 1e-9, w.x, w.y, w.z]
            )
        imu = np.asarray(gyro)
        if (
            len(imu) < 2
            or not np.isfinite(imu).all()
            or np.any(np.diff(imu[:, 0]) <= 0)
        ):
            raise ValueError("Non-monotonic IMU stamps")
        scores = []
        attempts = 0
        for m in messages("/lidar_points", CLOUD, 10):
            attempts += 1
            row = scan_scores(m, imu)
            if row is not None:
                scores.append(row)
    if not scores:
        raise ValueError("No eligible scans")
    v = np.array(scores)
    if score_path is not None:
        # Keep the three paired values together, without timestamps or coordinates.
        with score_path.open("x") as stream:
            np.savetxt(
                stream,
                v[np.argsort(v[:, 0])],
                delimiter=",",
                fmt="%.10f",
                header="raw_mm,identity_mm,aligned_mm",
                comments="",
            )
    return {
        "attempted": attempts,
        "kept": len(v),
        "improved": int((v[:, 2] < v[:, 0]).sum()),
        "median_mm": np.median(v, axis=0).round(5).tolist(),
        "p95_mm": np.percentile(v, 95, axis=0).round(5).tolist(),
    }


def digest(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


if __name__ == "__main__":
    arg = argparse.ArgumentParser()
    arg.add_argument("pcap", type=Path)
    arg.add_argument("db", type=Path)
    arg.add_argument("--scores", type=Path, help="Write paired errors to a new CSV")
    a = arg.parse_args()
    print(
        json.dumps(
            {
                "clock": clock(a.pcap),
                "deskew": deskew(a.db, a.scores),
                "sha256": [digest(a.pcap), digest(a.db)],
            },
            indent=2,
        )
    )
