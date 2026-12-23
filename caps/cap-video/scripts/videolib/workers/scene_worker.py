"""The second cut reader: PySceneDetect's AdaptiveDetector, run in the venv's Python, one video per call.

    python -I scene_worker.py VIDEO FLOOR RATIO MIN_SHOT_S      prints one JSON document on stdout:
        {"cuts": [seconds, ...], "frames": N, "fps": F, "versions": {"scenedetect": "0.7.2", "opencv": "4.13.0"}}

It imports nothing of the pack (the venv has none of it on its path) and reads no environment: everything it is told
comes as arguments. A cut is the first frame of a new scene. The detector scores each frame's change from the one before
in HSV colour space (hue, saturation and brightness, the whole frame averaged) and calls it a cut when that change is at
least FLOOR and at least RATIO times the average change of the two frames on each side of it. The ratio is what tells a
cut from steady motion (a handheld camera, a whip, something crossing the lens), where every neighbour changes as much;
a change of colour that brightness alone does not show (the outfit change inside one camera spot that ffmpeg's score
misses, the first reader, videolib/dissect.py) still stands out. Two cuts closer than MIN_SHOT_S are one
(PySceneDetect's min_scene_len, in frames at the video's own rate).

Exit 0 and the document on success; any other exit is a failure and the last line of stderr says why. A video OpenCV
decodes no frame of is a failure, not "no cuts".

From video-creatives-skill-pack@ee2bb571:recipes/lib/workers/scene_worker.py.
"""

import json
import sys


def main(argv: list[str]) -> int:
    if len(argv) != 5:
        print("usage: scene_worker.py VIDEO FLOOR RATIO MIN_SHOT_S", file=sys.stderr)
        return 2
    video, floor, ratio, min_shot_s = argv[1], float(argv[2]), float(argv[3]), float(argv[4])
    import cv2
    import scenedetect
    from scenedetect import AdaptiveDetector, SceneManager, open_video

    clip = open_video(video)
    fps = float(clip.frame_rate)
    manager = SceneManager()
    manager.add_detector(AdaptiveDetector(adaptive_threshold=ratio, min_content_val=floor,
                                          min_scene_len=max(1, round(fps * min_shot_s))))
    frames = int(manager.detect_scenes(clip, show_progress=False) or 0)
    if frames <= 0:
        print("OpenCV decoded no frame of this video", file=sys.stderr)
        return 1
    scenes = manager.get_scene_list()
    cuts = [round(start.seconds, 3) for start, _ in scenes[1:]]
    print(json.dumps({"cuts": cuts, "frames": frames, "fps": round(fps, 3),
                      "versions": {"scenedetect": scenedetect.__version__, "opencv": cv2.__version__}}))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
