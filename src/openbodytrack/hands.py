"""MediaPipe Hands adapter for RGB camera feasibility tests."""

import logging
from time import perf_counter

import cv2

logger = logging.getLogger(__name__)


class MediaPipeHandsDetector:
    def __init__(self, max_num_hands: int = 2, detection_confidence: float = 0.5,
                 tracking_confidence: float = 0.5) -> None:
        try:
            import mediapipe as mp
        except ImportError as exc:
            raise RuntimeError("MediaPipe is missing. Install with: pip install -e .") from exc
        self._mp = mp
        self._hands = mp.solutions.hands.Hands(
            static_image_mode=False, max_num_hands=max_num_hands, model_complexity=0,
            min_detection_confidence=detection_confidence,
            min_tracking_confidence=tracking_confidence,
        )
        logger.info("MediaPipe Hands initialized max_num_hands=%s", max_num_hands)

    def process_detailed(self, image_bgr: object):
        """Return image landmarks, model-relative 3D landmarks, handedness, and latency."""
        started = perf_counter()
        rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        result = self._hands.process(rgb)
        elapsed_ms = (perf_counter() - started) * 1000.0
        hands = result.multi_hand_landmarks or []
        world_hands = result.multi_hand_world_landmarks or []
        handedness = result.multi_handedness or []
        logger.debug(
            "hand inference elapsed_ms=%.2f detected_hands=%d world_hands=%d",
            elapsed_ms, len(hands), len(world_hands),
        )
        return hands, world_hands, handedness, elapsed_ms

    def process(self, image_bgr: object):
        """Backward-compatible image-landmark API used by existing CLI tools."""
        hands, _world_hands, handedness, elapsed_ms = self.process_detailed(image_bgr)
        return hands, handedness, elapsed_ms

    def draw(self, image_bgr: object, hands: list) -> object:
        for landmarks in hands:
            self._mp.solutions.drawing_utils.draw_landmarks(
                image_bgr, landmarks, self._mp.solutions.hands.HAND_CONNECTIONS)
        return image_bgr

    def close(self) -> None:
        self._hands.close()
        logger.info("MediaPipe Hands closed")
