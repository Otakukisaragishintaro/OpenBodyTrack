from openbodytrack.skeleton import Landmark2D, Pose2D


def test_pose_stores_landmarks_as_immutable_tuple():
    point = Landmark2D("nose", 0.5, 0.2, -0.1, 0.99)
    pose = Pose2D.from_iterable(1.25, [point])
    assert pose.timestamp == 1.25
    assert pose.landmarks == (point,)
    assert isinstance(pose.landmarks, tuple)
