"""Convert UCSD Ped2 Test004 TIFF image sequence into a single MP4 video (10 FPS).

Safety rules:
- Converts ONLY Test004.
- Never overwrites an existing output MP4.
- Never resizes, crops, alters, or reorders frames.
"""
from __future__ import annotations

from pathlib import Path
import re
import sys

try:
    import cv2
except ImportError:
    print(
        "Error: OpenCV (cv2) is not installed in this Python environment.\n"
        "Install it using:\n"
        "  .\\.venv\\Scripts\\pip.exe install opencv-python-headless"
    )
    sys.exit(1)


PROJECT_ROOT = Path(__file__).resolve().parents[1]
SOURCE_DIR = PROJECT_ROOT / "data" / "datasets" / "ucsd_ped2" / "Test" / "Test004"
OUTPUT_DIR = PROJECT_ROOT / "data" / "samples"
OUTPUT_MP4 = OUTPUT_DIR / "ucsd_ped2_Test004.mp4"
TARGET_FPS = 10.0


def _numeric_key(path: Path) -> tuple[int, str]:
    match = re.search(r"(\d+)", path.stem)
    if match:
        return (int(match.group(1)), path.name)
    return (0, path.name)


def main() -> None:
    if not SOURCE_DIR.exists() or not SOURCE_DIR.is_dir():
        print(f"Error: Source folder does not exist: {SOURCE_DIR}")
        sys.exit(1)

    tif_files = sorted(
        [p for p in SOURCE_DIR.iterdir() if p.is_file() and p.suffix.lower() in {".tif", ".tiff"}],
        key=_numeric_key,
    )
    if not tif_files:
        print(f"Error: No .tif frames found in: {SOURCE_DIR}")
        sys.exit(1)

    if OUTPUT_MP4.exists():
        print(
            f"Stopped: Output file already exists and will not be overwritten:\n  {OUTPUT_MP4}\n"
            "Remove or rename the existing file first if you want to regenerate it."
        )
        sys.exit(1)

    first_frame = cv2.imread(str(tif_files[0]))
    if first_frame is None:
        print(f"Error: Unable to read first frame: {tif_files[0]}")
        sys.exit(1)

    height, width = first_frame.shape[:2]
    print(f"Source folder : {SOURCE_DIR}")
    print(f"Frames found  : {len(tif_files)} ({tif_files[0].name} -> {tif_files[-1].name})")
    print(f"Dimensions    : {width}x{height} @ {TARGET_FPS} FPS")

    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    writer = cv2.VideoWriter(
        str(OUTPUT_MP4),
        cv2.VideoWriter_fourcc(*"mp4v"),
        TARGET_FPS,
        (width, height),
    )
    if not writer.isOpened():
        writer.release()
        print(f"Error: OpenCV VideoWriter could not open output file: {OUTPUT_MP4}")
        sys.exit(1)

    written = 0
    try:
        for idx, img_path in enumerate(tif_files, start=1):
            frame = cv2.imread(str(img_path))
            if frame is None:
                print(f"Error: Failed to read frame #{idx}: {img_path}")
                sys.exit(1)
            fh, fw = frame.shape[:2]
            if (fh, fw) != (height, width):
                print(
                    f"Error: Inconsistent dimensions at {img_path.name}: "
                    f"expected {width}x{height}, got {fw}x{fh}."
                )
                sys.exit(1)

            writer.write(frame)
            written += 1
            if idx % 45 == 0 or idx == len(tif_files):
                print(f"Progress: {idx}/{len(tif_files)} frames written...")
    finally:
        writer.release()

    if not OUTPUT_MP4.exists() or OUTPUT_MP4.stat().st_size == 0:
        print("Error: Output MP4 file was not created or is empty.")
        sys.exit(1)

    print("\n--- Conversion Summary ---")
    print("Status        : SUCCESS")
    print(f"Source frames : {written}")
    print(f"Dimensions    : {width}x{height}")
    print(f"FPS           : {TARGET_FPS}")
    print(f"Output path   : {OUTPUT_MP4}")


if __name__ == "__main__":
    main()
