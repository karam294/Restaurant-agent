# Which client (restaurant) the platform is running for. Every other file asks this
# file for its paths, so a new client only needs its own folder under clients/.
import os
from pathlib import Path

import yaml

ROOT = Path(__file__).parent.parent
CLIENT = os.getenv("CLIENT", "olive_thyme")      # to run another client: set CLIENT=its_folder
CLIENT_DIR = ROOT / "clients" / CLIENT           # this client's knowledge: menu, policies, examples
SHARED_DIR = ROOT / "clients" / "_shared"        # public knowledge every client uses (allergens)
DATA_DIR = ROOT / "data" / CLIENT                # this client's bookings, handoffs and log, kept apart

if not CLIENT_DIR.exists():
    raise SystemExit(f"No client folder called '{CLIENT}' in clients/. Check the CLIENT setting.")


def config():
    return yaml.safe_load((CLIENT_DIR / "config.yaml").read_text(encoding="utf-8"))