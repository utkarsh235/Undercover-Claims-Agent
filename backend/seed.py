"""Rebuild the UnderCover database from data/: uv run -m backend.seed"""

from backend.db import db_path, seed

if __name__ == "__main__":
    path = db_path()
    counts = seed(path)
    print(
        f"Seeded {counts['claims']} claims, {counts['policies']} policies, "
        f"{counts['customers']} customers and {counts['handlers']} handlers "
        f"into {path}"
    )
