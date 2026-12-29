"""Experimental Z-only alignment on repeated near-ground measurements.

Each occupied XY cell has its own implicit height. Comparing observations
within a cell removes that nuisance variable without assuming a flat floor.
No writes to the source map or navigation state.
"""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np
from scipy import sparse
from scipy.sparse.linalg import spsolve


def read_pcd(path, fields, dtype):
    with path.open("rb") as f:
        header = {}
        for line in f:
            k, _, v = line.strip().partition(b" ")
            header[k] = v
            if k == b"DATA":
                break
        if (
            header[b"DATA"] != b"binary"
            or header[b"FIELDS"].split() != fields.split()
            or header.get(b"COUNT", b"1 " * len(dtype)).split() != [b"1"] * len(dtype)
            or header[b"HEIGHT"] != b"1"
            or header[b"TYPE"].split() != [b"F"] * len(dtype)
            or list(map(int, header[b"SIZE"].split()))
            != [f.itemsize for f, _ in dtype.fields.values()]
        ):
            raise ValueError("Unexpected PCD layout")
        size = int(header[b"POINTS"])
        if f.tell() + size * dtype.itemsize != path.stat().st_size:
            raise ValueError("Payload size mismatch")
        return np.memmap(path, dtype=dtype, mode="r", offset=f.tell(), shape=(size,))


def observations(p, pose, i):
    x, y, z = (p[k].astype(float) for k in "xyz")
    use = (np.hypot(x - pose["x"], y - pose["y"]) <= 3) & (
        abs(z - pose["z"] + 0.485) <= 0.20
    )
    if not use.any():
        return np.empty((0, 4))
    u, v = np.floor(np.array([x[use], y[use]]) / 0.2).astype(np.int64)
    z = z[use]
    # Order within a cell by height to extract robust quantiles.
    ix = np.lexsort((z, v, u))
    u, v, z = u[ix], v[ix], z[ix]
    starts = np.flatnonzero(np.r_[True, (np.diff(u) != 0) | (np.diff(v) != 0)])
    n = np.diff(np.r_[starts, len(z)])
    starts, n = starts[n >= 5], n[n >= 5]

    def q(p):
        return z[starts + np.floor((n - 1) * p + 0.5).astype(int)]

    good = (q(0.75) - q(0.25)) <= 0.05
    return np.column_stack((u[starts], v[starts], np.full(len(n), i), q(0.5)))[good]


def pairs(obs):
    """One edge from the earliest observer to each later one per shared cell."""
    u, v, i, z = obs[np.lexsort((obs[:, 2], obs[:, 1], obs[:, 0]))].T
    starts = np.flatnonzero(np.r_[True, (np.diff(u) != 0) | (np.diff(v) != 0)])
    n = np.diff(np.r_[starts, len(i)])
    left = np.repeat(starts, n)
    right = np.arange(len(i))
    select = (left != right) & (np.repeat(n, n) >= 3)
    left, right = left[select], right[select]
    # Five disjoint spatial folds. Ten 20 cm cells per side of a tile.
    fold = ((u[left] // 10 + 3 * (v[left] // 10)) % 5).astype(int)
    return i[left].astype(int), i[right].astype(int), z[left] - z[right], fold


def solve(i, j, d, n, robust):
    """Minimize pair residuals plus a zero-translation prior in metres."""
    A = sparse.csr_matrix(
        (
            np.tile([-1.0, 1.0], len(i)),
            (np.repeat(np.arange(len(i)), 2), np.column_stack((i, j)).ravel()),
        ),
        shape=(len(i), n),
    )
    prior = np.ones(n)
    prior[0] = 2500
    w = np.ones(len(i))
    for _ in range(8 if robust else 1):
        AtW = A.T @ sparse.diags(w)
        b = spsolve(AtW @ A + sparse.diags(prior), AtW @ d)
        w = np.minimum(1.0, 0.05 / np.maximum(abs(A @ b - d), 1e-12))
    return b


def evaluate(obs, n):
    if not len(obs) or not np.isfinite(obs).all():
        raise ValueError("No valid observations")
    i, j, d, fold = pairs(obs)
    residuals = [abs(d)]
    counts = np.bincount(fold, minlength=5)
    if not counts.min():
        raise ValueError("Missing spatial folds")
    for robust in (False, True):
        r = np.empty_like(d)
        for k in range(5):
            tr = fold != k
            b = solve(i[tr], j[tr], d[tr], n, robust)
            r[~tr] = abs(d[~tr] + b[i[~tr]] - b[j[~tr]])
        residuals.append(r)
    values = np.array(residuals) * 1000
    return {
        "keyframes": n,
        "pairs": len(i),
        "fold_counts": counts.tolist(),
        "p50_mm": np.median(values, axis=1).round(5).tolist(),
        "p95_mm": np.percentile(values, 95, axis=1).round(5).tolist(),
        "fold_p95_mm": [
            np.percentile(values[:, fold == k], 95, axis=1).round(5).tolist()
            for k in range(5)
        ],
    }


def run(path):
    files = [
        path / name
        for name in (
            "GlobalMap_Dense.pcd",
            "transformations.pcd",
            "DenseGeometry.frames.tsv",
        )
    ]
    p = read_pcd(
        files[0], b"x y z intensity", np.dtype("f4,f4,f4,f4").newbyteorder("<")
    )
    p.dtype.names = ("x", "y", "z", "intensity")
    poses = read_pcd(
        files[1],
        b"x y z intensity roll pitch yaw time",
        np.dtype("f4,f4,f4,f4,f4,f4,f4,f8").newbyteorder("<"),
    )
    poses.dtype.names = ("x", "y", "z", "intensity", "roll", "pitch", "yaw", "time")
    frames = np.loadtxt(files[2], skiprows=1, ndmin=2)
    if (
        frames.shape[1] != 3
        or not np.isfinite(frames).all()
        or np.any(frames[:, 2] < 0)
        or np.any(frames[:, 2] % 1)
        or not np.isfinite(poses["time"]).all()
        or len(frames) != len(poses)
        or not np.array_equal(frames[:, 0], np.arange(len(poses)))
        or np.max(abs(poses["time"] - frames[:, 1])) > 1e-5
        or frames[:, 2].sum() != len(p)
    ):
        raise ValueError("Frame correspondence failed")
    ends = np.cumsum(frames[:, 2].astype(int))
    obs = np.vstack(
        [
            observations(p[a:b], pose, i)
            for i, (a, b, pose) in enumerate(zip(np.r_[0, ends[:-1]], ends, poses))
        ]
    )
    report = evaluate(obs, len(poses))
    report["points"] = len(p)
    report["sha256"] = []
    for f in files:
        with f.open("rb") as stream:
            report["sha256"].append(hashlib.file_digest(stream, "sha256").hexdigest())
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("map_directory", type=Path)
    print(json.dumps(run(parser.parse_args().map_directory), indent=2))
