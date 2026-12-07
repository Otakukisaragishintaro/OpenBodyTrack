import math

import pytest

from openbodytrack.ik import (
    Bone,
    SkeletonDefinition,
    estimate_bone_ratio_profile,
    solve_fabrik,
)


def test_fabrik_preserves_segment_lengths_and_fixed_root():
    points = [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0), (2.0, 0.0, 0.0)]
    solved = solve_fabrik(points, [1.0, 1.0], (1.0, 1.0, 0.0))
    assert solved[0] == points[0]
    lengths = [
        math.dist(solved[index], solved[index + 1])
        for index in range(len(solved) - 1)
    ]
    assert lengths == pytest.approx([1.0, 1.0], abs=1e-4)
    assert math.dist(solved[-1], (1.0, 1.0, 0.0)) < 1e-3


def test_fabrik_extends_chain_when_target_is_unreachable():
    solved = solve_fabrik(
        [(0.0, 0.0, 0.0), (1.0, 0.0, 0.0)],
        [0.5],
        (2.0, 0.0, 0.0),
    )
    assert solved == [(0.0, 0.0, 0.0), (0.5, 0.0, 0.0)]


def test_bone_profile_uses_scale_normalized_median_ratios():
    definition = SkeletonDefinition(
        name="test",
        joints=("root", "joint", "scale"),
        bones=(Bone("root", "joint"),),
        root="root",
    )
    frames = [
        {"root": (0.0, 0.0, 0.0), "joint": (scale * 0.5, 0.0, 0.0),
         "scale": (scale, 0.0, 0.0)}
        for scale in (1.0, 2.0, 3.0, 4.0)
    ]
    profile = estimate_bone_ratio_profile(definition, frames, ("root", "scale"))
    assert profile.sample_count == 4
    assert profile.ratios[("root", "joint")] == pytest.approx(0.5)
