"""MediaPipe Pose adapter. Import is delayed until detector construction."""

from time import perf_counter

import cv2

from openbodytrack.skeleton import Landmark2D, Pose2D


class MediaPipePoseDetector:
    def __init__(self, model_complexity: int = 1, min_detection_confidence: float = 0.5,
                 min_tracking_confidence: float = 0.5) -> None:
        try:
            import mediapipe as mp
            from mediapipe.framework.formats import landmark_pb2
        except ImportError as exc:
            raise RuntimeError("MediaPipe is missing. Install with: pip install -e .") from exc
        self._mp = mp
        self._landmark_pb2 = landmark_pb2
        self._pose = mp.solutions.pose.Pose(
            static_image_mode=False,
            model_complexity=model_complexity,
            smooth_landmarks=True,
            enable_segmentation=False,
            min_detection_confidence=min_detection_confidence,
            min_tracking_confidence=min_tracking_confidence,
        )
        self._landmark_names = [item.name.lower() for item in mp.solutions.pose.PoseLandmark]

    def detect(self, image_bgr: object) -> Pose2D | None:
        rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        result = self._pose.process(rgb)
        if not result.pose_landmarks:
            return None
        points = []
        for index, point in enumerate(result.pose_landmarks.landmark):
            name = self._landmark_names[index]
            points.append(Landmark2D(name, float(point.x), float(point.y),
                                     float(point.z), float(point.visibility)))
        return Pose2D.from_iterable(perf_counter(), points)

    def draw(self, image_bgr: object, pose: Pose2D | None) -> object:
        if pose is not None:
            proto = self._landmark_pb2.NormalizedLandmarkList(
                landmark=[self._landmark_pb2.NormalizedLandmark(
                    x=p.x, y=p.y, z=p.z, visibility=p.visibility) for p in pose.landmarks]
            )
            self._mp.solutions.drawing_utils.draw_landmarks(
                image_bgr, proto, self._mp.solutions.pose.POSE_CONNECTIONS)
        return image_bgr

    def close(self) -> None:
        self._pose.close()
