# Run once from the root of the restaurant-agent repo:
#     python setup_project.py
# Creates the folder layout and starter files from the technical plan.
# It never overwrites a file that already exists.
from pathlib import Path

APP = '''import streamlit as st
import yaml
from pathlib import Path

ROOT = Path(__file__).parent
CLIENT_DIR = ROOT / "clients" / "olive_thyme"
config = yaml.safe_load((CLIENT_DIR / "config.yaml").read_text(encoding="utf-8"))

st.set_page_config(page_title=config["name"] + " assistant", layout="wide")
st.title(config["name"] + " assistant")

if "messages" not in st.session_state:
    st.session_state.messages = []

chat_col, inside_col = st.columns([2, 1])

with chat_col:
    for m in st.session_state.messages:
        with st.chat_message(m["role"]):
            st.write(m["content"])

with inside_col:
    st.subheader("Inside view")
    st.caption("Agent, confidence and checks will show here.")
    st.write("Agents on:", ", ".join(config["agents"]))

prompt = st.chat_input("Ask about the menu, bookings or opening hours")
if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    # Placeholder until the orchestrator exists: echo the message back.
    st.session_state.messages.append({"role": "assistant", "content": "(echo) " + prompt})
    st.rerun()
'''

STAFF = '''import streamlit as st

st.set_page_config(page_title="Staff panel", layout="wide")
st.title("Staff panel")
st.caption("Chats handed off to a person will show here.")
'''

CHECK = '''# Checks that the libraries are installed and that the embedding model works.
# The first run downloads a small model (about 80 MB), so it needs internet once.
import numpy as np
import rdflib
import chromadb
import yaml
import rapidfuzz
import streamlit
from chromadb.utils import embedding_functions

print("rdflib", rdflib.__version__, "| chromadb", chromadb.__version__, "| streamlit", streamlit.__version__)

embed = embedding_functions.DefaultEmbeddingFunction()  # all-MiniLM-L6-v2, runs locally
sentences = [
    "Is the hummus sesame-free?",
    "Does the hummus have sesame in it?",
    "Table for 4 tomorrow at 8 pm",
]
try:
    v = np.array(embed(sentences), dtype=float)
except Exception as err:
    raise SystemExit("Libraries OK, but the embedding model could not be downloaded:\\n"
                     + str(err) + "\\nCheck your internet connection and run this script again.")
v = v / np.linalg.norm(v, axis=1, keepdims=True)
print("similar questions:  ", round(float(v[0] @ v[1]), 2))
print("different questions:", round(float(v[0] @ v[2]), 2))
print("Setup OK: the first number should be clearly higher than the second.")
'''

FILES = {
    "requirements.txt": "streamlit\nrdflib\nchromadb\npyyaml\npython-dotenv\nrapidfuzz\npytest\n",
    "clients/olive_thyme/config.yaml": (
        "# One file per client: the agent factory reads this.\n"
        'name: "Olive & Thyme"\n'
        "menu_file: menu.ttl\n"
        "policies_dir: policies\n"
        "examples_file: examples.yaml\n"
        "agents: [menu, booking, info]\n"
        "thresholds:          # starting values, tuned on the test set\n"
        "  route: 0.75\n"
        "  ask: 0.50\n"
        "  min_gap: 0.10\n"
        "  max_transfers: 3\n"
    ),
    "clients/olive_thyme/menu.ttl": "# Dishes, ingredients and allergens (Day 2)\n",
    "clients/olive_thyme/examples.yaml": "# 4-5 example phrasings per intent (Day 2)\n",
    "clients/olive_thyme/policies/.gitkeep": "",
    "agent_platform/__init__.py": "",
    "agent_platform/llm.py": "# The only file that calls the LLM API.\n",
    "agent_platform/kg.py": "# Load the knowledge graph, run the allergen rule, run queries.\n",
    "agent_platform/router.py": "# Similarity score per intent and the confidence decision.\n",
    "agent_platform/orchestrator.py": "# Runs one turn: guard, route, agent, safety check, handoff.\n",
    "agent_platform/safety.py": "# Allergen check and the 'I don't know' rules.\n",
    "agent_platform/handoff.py": "# Handoff summary, staff queue, learning loop.\n",
    "agent_platform/logger.py": "# One JSON line per step.\n",
    "agent_platform/agents/__init__.py": "",
    "agent_platform/agents/menu.py": "# Menu agent: answers from the knowledge graph.\n",
    "agent_platform/agents/booking.py": "# Booking agent: check, book, cancel in SQLite.\n",
    "agent_platform/agents/info.py": "# Info agent: answers from the policy documents.\n",
    "eval/cases.yaml": "# Test cases (Day 2)\n",
    "eval/run_eval.py": "# Runs every test case without the interface.\n",
    "app.py": APP,
    "pages/staff.py": STAFF,
    "scripts/check_setup.py": CHECK,
}

root = Path(__file__).parent
for rel, content in FILES.items():
    path = root / rel
    if path.exists():
        print("kept    ", rel)
        continue
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    print("created ", rel)
print("Done.")