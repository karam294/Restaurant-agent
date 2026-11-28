# Versions: the owner saves the client's knowledge (menu, policies, router examples, learned
# answers) as a numbered version, and rolls back to one if a change made things worse
# (slide 2: "numbered versions, each client can roll back"; slide 7: "rollback").
import json
import shutil
from datetime import datetime

from agent_platform import client, learning

VERSIONS_DIR = client.CLIENT_DIR / "versions"
LIVE_FILE = VERSIONS_DIR / "live.txt"
CLIENT_FILES = ["menu.ttl", "menu.csv", "ingredients.csv", "examples.yaml", "learned.yaml"]
CASES_KEY = "eval/cases.yaml"      # the learned answers' test cases go with the learned answers


def path_of(key):
    return learning.CASES_FILE if key == CASES_KEY else client.CLIENT_DIR / key


def current_files():
    """The files a version holds, as keys like 'menu.ttl' or 'policies/policies.md'."""
    keys = [name for name in CLIENT_FILES if (client.CLIENT_DIR / name).exists()]
    keys += [f"policies/{p.name}" for p in sorted((client.CLIENT_DIR / "policies").glob("*.md"))]
    if learning.CASES_FILE.exists():
        keys.append(CASES_KEY)
    return keys


def all_versions():
    """Saved versions, newest first."""
    found = []
    for info_file in VERSIONS_DIR.glob("v*/version.json"):
        found.append(json.loads(info_file.read_text(encoding="utf-8")))
    return sorted(found, key=lambda version: version["number"], reverse=True)


def live():
    return LIVE_FILE.read_text(encoding="utf-8").strip() if LIVE_FILE.exists() else None


def save(note=""):
    """Copy the current knowledge files into a new numbered version."""
    number = max((version["number"] for version in all_versions()), default=0) + 1
    folder = VERSIONS_DIR / f"v{number}"
    keys = current_files()
    for key in keys:
        target = folder / key
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(path_of(key), target)
    info = {"number": number, "name": f"v{number}", "saved": datetime.now().strftime("%Y-%m-%d %H:%M"),
            "note": note.strip() or "no note", "files": keys}
    (folder / "version.json").write_text(json.dumps(info, indent=2), encoding="utf-8")
    LIVE_FILE.write_text(info["name"], encoding="utf-8")
    return info


def rollback(name):
    """Put a saved version back. The current files are saved first, so a rollback can be undone.
    Returns the automatic backup version."""
    folder = VERSIONS_DIR / name
    info = json.loads((folder / "version.json").read_text(encoding="utf-8"))
    backup = save(f"automatic backup before rolling back to {name}")
    for key in info["files"]:
        target = path_of(key)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(folder / key, target)     # a new modification time, so every agent reloads it
    LIVE_FILE.write_text(name, encoding="utf-8")
    return backup


# This part only runs when you start this file directly, to try it out.
if __name__ == "__main__":
    print("Live version:", live() or "none saved yet")
    for version in all_versions():
        print(f"  {version['name']:4} {version['saved']}  {version['note']}  ({len(version['files'])} files)")
