"""Quick script to evaluate local TrOCR recognition on sample handwriting crops."""

import time
import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

# Add project root to sys.path
PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from ink2excel.core.handwriting_recognition import HandwritingRecognitionService

def main():
    service = HandwritingRecognitionService()

    # Create test samples
    samples = {}

    # Sample 1: Word
    img1 = Image.new("RGB", (180, 60), color=(255, 255, 255))
    d1 = ImageDraw.Draw(img1)
    d1.text((20, 15), "Invoice", fill=(20, 20, 30))
    samples["Word: Invoice"] = img1

    # Sample 2: Number / Amount
    img2 = Image.new("RGB", (180, 60), color=(255, 255, 255))
    d2 = ImageDraw.Draw(img2)
    d2.text((25, 15), "94200", fill=(10, 10, 20))
    samples["Number: 94200"] = img2

    # Sample 3: Date
    img3 = Image.new("RGB", (200, 60), color=(255, 255, 255))
    d3 = ImageDraw.Draw(img3)
    d3.text((20, 15), "22/11/2026", fill=(30, 20, 40))
    samples["Date: 22/11/2026"] = img3

    # Sample 4: Blank cell
    img4 = Image.new("RGB", (180, 60), color=(255, 255, 255))
    samples["Blank Cell"] = img4

    print("=== EVALUATION OF OFFLINE HANDWRITING RECOGNITION ===")
    for label, crop in samples.items():
        t0 = time.time()
        res = service.recognize_crop(crop)
        dt = time.time() - t0
        print(f"\n[{label}] (Took {dt:.2f}s)")
        print(f"  Recognized : '{res.text}'")
        print(f"  Confidence : {res.confidence}")
        print(f"  Is Empty   : {res.is_empty}")
        print(f"  Uncertain  : {res.is_uncertain}")

if __name__ == "__main__":
    main()
