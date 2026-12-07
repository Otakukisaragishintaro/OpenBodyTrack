"""Interactive hand tracking test for webcams and Windows Hello camera devices."""

import argparse
import logging
from time import perf_counter

import cv2

from openbodytrack.capture import BACKENDS
from openbodytrack.hands import MediaPipeHandsDetector
from openbodytrack.logging_utils import configure_logging

logger = logging.getLogger(__name__)


def main() -> None:
    parser = argparse.ArgumentParser(description="OpenBodyTrack hand tracking camera test")
    parser.add_argument("--source", type=int, default=0)
    parser.add_argument("--backend", choices=sorted(BACKENDS), default="any")
    parser.add_argument("--width", type=int, default=1280)
    parser.add_argument("--height", type=int, default=720)
    parser.add_argument("--log-level", choices=["DEBUG", "INFO", "WARNING", "ERROR"],
                        default="INFO")
    parser.add_argument("--log-file", action="store_true")
    args = parser.parse_args()
    configure_logging(args.log_level, args.log_file)
    capture = cv2.VideoCapture(args.source, BACKENDS[args.backend])
    if not capture.isOpened():
        raise RuntimeError(f"Cannot open camera {args.source} with {args.backend}")
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, args.width)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, args.height)
    logger.info("opened source=%s backend=%s actual_backend=%s", args.source,
                args.backend, capture.getBackendName())
    detector = MediaPipeHandsDetector()
    last_report, frame_count, detections = perf_counter(), 0, 0
    try:
        while True:
            ok, frame = capture.read()
            if not ok:
                logger.warning("camera frame read failed source=%s", args.source)
                cv2.waitKey(100)
                continue
            hands, handedness, infer_ms = detector.process(frame)
            detections += len(hands)
            frame_count += 1
            detector.draw(frame, hands)
            for index, classification in enumerate(handedness):
                if index < len(hands) and classification.classification:
                    wrist = hands[index].landmark[0]
                    label = classification.classification[0].label
                    cv2.putText(frame, label,
                                (int(wrist.x * frame.shape[1]), int(wrist.y * frame.shape[0])),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (40, 220, 40), 2)
            cv2.putText(frame, f"Hands: {len(hands)} | inference: {infer_ms:.1f} ms",
                        (16, 32), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (40, 220, 40), 2)
            cv2.imshow("OpenBodyTrack - Hand Tracking Test", frame)
            now = perf_counter()
            if now - last_report >= 5:
                logger.info("summary frames=%d avg_hands_per_frame=%.3f",
                            frame_count, detections / max(frame_count, 1))
                last_report = now
            if cv2.waitKey(1) & 0xFF in (ord("q"), 27):
                break
    finally:
        detector.close()
        capture.release()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
