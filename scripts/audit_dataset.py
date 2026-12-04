"""Non-destructive plant disease dataset audit script (duplicates, corrupt files, split leakage, class balance)."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

import imagehash
from PIL import Image, UnidentifiedImageError

IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


def audit_dataset(dataset_dir: Path, run_cleanvision: bool = False) -> dict:
    if not dataset_dir.is_dir():
        raise FileNotFoundError(f"Dataset working copy directory not found: {dataset_dir}")

    class_counts: Counter[str] = Counter()
    split_counts: Counter[str] = Counter()
    corrupt_files: list[str] = []
    hash_to_locations: dict[str, list[tuple[str, str]]] = defaultdict(list)

    for path in dataset_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in IMAGE_EXTS:
            continue
        rel = path.relative_to(dataset_dir)
        parts = rel.parts
        split_name = parts[0] if len(parts) >= 3 else "all"
        class_name = parts[-2] if len(parts) >= 2 else "unknown"

        try:
            with Image.open(path) as img:
                img.verify()
            with Image.open(path) as img:
                phash = str(imagehash.phash(img.convert("RGB")))
            split_counts[split_name] += 1
            class_counts[class_name] += 1
            hash_to_locations[phash].append((split_name, str(rel)))
        except (UnidentifiedImageError, OSError, ValueError):
            corrupt_files.append(str(rel))

    duplicate_groups = [locs for locs in hash_to_locations.values() if len(locs) > 1]
    leakage_groups = [locs for locs in duplicate_groups if len({split for split, _ in locs}) > 1]

    min_class = min(class_counts.values()) if class_counts else 0
    max_class = max(class_counts.values()) if class_counts else 0

    report = {
        "dataset_dir": str(dataset_dir),
        "splits": dict(split_counts),
        "num_classes": len(class_counts),
        "min_images_per_class": min_class,
        "max_images_per_class": max_class,
        "imbalance_ratio": round(max_class / min_class, 2) if min_class else None,
        "corrupt_count": len(corrupt_files),
        "corrupt_sample": corrupt_files[:20],
        "duplicate_groups_count": len(duplicate_groups),
        "cross_split_leakage_groups_count": len(leakage_groups),
        "leakage_sample": leakage_groups[:10],
    }

    if run_cleanvision:
        from cleanvision import Imagelab

        lab = Imagelab(data_path=str(dataset_dir))
        lab.find_issues()
        report["cleanvision_summary"] = lab.issue_summary.to_dict(orient="records")

    return report


def main() -> None:
    parser = argparse.ArgumentParser(description="Audit AgriTech working-copy dataset for quality & leakage.")
    parser.add_argument("--dataset-dir", required=True, help="Path to working copy dataset directory.")
    parser.add_argument("--cleanvision", action="store_true", help="Also run CleanVision image quality checks.")
    args = parser.parse_args()
    print(json.dumps(audit_dataset(Path(args.dataset_dir), run_cleanvision=args.cleanvision), indent=2))


if __name__ == "__main__":
    main()

