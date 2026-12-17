"""Assemble the Vercel site and its synthetic-data reporting endpoint."""
import argparse
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[2]


def stage(output):
    output = output.resolve()
    if output.exists() and any(output.iterdir()):
        raise ValueError("Choose a new or empty staging directory.")
    shutil.copytree(ROOT / "showcase", output, dirs_exist_ok=True)
    shutil.copytree(ROOT / "marketing", output / "marketing_core", ignore=shutil.ignore_patterns(
        "__pycache__", "*.pyc", "search_review.py", "requirements.txt", "__main__.py"))
    # Keep the Python package separate from the public /marketing routes.
    shutil.copytree(Path(__file__).with_name("api"), output / "api", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copyfile(ROOT / "marketing" / "requirements.txt", output / "requirements.txt")
    config_path = output / "vercel.json"
    config = json.loads(config_path.read_text())
    config["rewrites"] = [{"source": "/marketing/api/:view", "destination": "/api/report_view?view=:view"}]
    config["functions"] = {"api/report_view.py": {"includeFiles": "marketing_core/sql/**"}}
    config_path.write_text(json.dumps(config, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    stage(parser.parse_args().output)
