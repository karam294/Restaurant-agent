# Menu import: turns a client's spreadsheet (menu.csv, plus an optional ingredients.csv)
# into the knowledge graph file menu.ttl (slide 5: "messy files: the pipeline cleans and converts").
# The owner edits the spreadsheet in Excel and saves it as CSV, then runs:
#     python -m agent_platform.menu_import cedar_cafe
#
# menu.csv         dish, category, price, ingredients, verified, free_of, alias
# ingredients.csv  ingredient, made_with, allergens
# Lists inside a cell are separated by ";"  (for example: "chickpeas; tahini; lemon").
# An ingredient name the knowledge base does not know is written without a label, so the
# knowledge check flags it and the dish answers "can't confirm", never "free of".
import csv
import re
import sys
from pathlib import Path

from rdflib import Graph, RDF, RDFS, URIRef

from agent_platform import kg

ROOT = Path(__file__).parent.parent
SHARED_DIR = ROOT / "clients" / "_shared"
MENU = "http://agentfactory.example/menu#"
YES = {"yes", "y", "true", "1", "verified"}


def items(cell):
    """ "chickpeas; tahini ;lemon" -> ["chickpeas", "tahini", "lemon"] """
    return [part.strip().lower() for part in (cell or "").split(";") if part.strip()]


def name_of(label):
    """ "cheese croissant" -> "CheeseCroissant" (the name used inside the graph file) """
    return "".join(word.capitalize() for word in re.findall(r"[a-z0-9]+", label.lower())) or "Unnamed"


def text(value):
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def read_rows(path):
    if not path.exists():
        return []
    with open(path, newline="", encoding="utf-8-sig") as file:     # utf-8-sig: Excel's CSV files
        return [{k.strip().lower(): (v or "").strip() for k, v in row.items() if k} for row in csv.DictReader(file)]


def known_names():
    """Labels the shared knowledge already knows: ingredients and allergens, kept apart
    (\"milk\" is both an allergen and an ingredient)."""
    shared = Graph()
    for path in sorted(SHARED_DIR.glob("*.ttl")):
        shared.parse(path, format="turtle")
    allergen_class = URIRef(MENU + "Allergen")
    allergens, ingredients = {}, {}
    for thing, label in shared.subject_objects(RDFS.label):
        target = allergens if (thing, RDF.type, allergen_class) in shared else ingredients
        target[str(label).lower()] = str(thing).replace(MENU, "")
    return allergens, ingredients


def build(client_dir):
    """Returns (the text of menu.ttl, problems that stop the import, notes for the owner)."""
    allergens, ingredients = known_names()
    own = read_rows(client_dir / "ingredients.csv")
    dishes = read_rows(client_dir / "menu.csv")
    problems, notes = [], []
    if not dishes:
        problems.append(f"No dishes found in {client_dir / 'menu.csv'}.")

    def safe_name(label):
        """A new ingredient's node name, never the same as an allergen's ("eggs" is not :Eggs)."""
        return name_of(label) + ("Ingredient" if label in allergens else "")

    for row in own:                                    # this restaurant's own ingredients
        if row.get("ingredient"):
            ingredients[row["ingredient"].lower()] = safe_name(row["ingredient"].lower())

    named_after_allergen = {}                          # an ingredient called "eggs" contains eggs

    def ingredient(label):
        if label in ingredients:
            return ingredients[label]
        if label in allergens:
            named_after_allergen[label] = safe_name(label)
            return named_after_allergen[label]
        notes.append(f"'{label}' is not a known ingredient: its dish will answer \"can't confirm\".")
        return "Unknown" + name_of(label)              # a new name with no label: the knowledge check flags it

    def allergen(label, where):
        if label not in allergens:
            problems.append(f"'{label}' in {where} is not one of the 14 allergens.")
            return None
        return allergens[label]

    lines = ["# GENERATED from menu.csv and ingredients.csv by agent_platform/menu_import.py.",
             "# Edit the spreadsheet, then run the import again, instead of editing this file.",
             "@prefix : <http://agentfactory.example/menu#> .",
             "@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .", "",
             "# ---------- This restaurant's own ingredients ----------"]
    for row in own:
        label = row.get("ingredient", "").lower()
        if not label:
            continue
        facts = [f":{safe_name(label)} a :Ingredient", f"rdfs:label {text(label)}"]
        parts = [f":{ingredient(part)}" for part in items(row.get("made_with"))]
        found = [allergen(a, f"ingredients.csv ({label})") for a in items(row.get("allergens"))]
        if label in allergens:
            found.append(allergens[label])             # an ingredient called "sesame" has sesame
        if parts:
            facts.append(":contains " + ", ".join(parts))
        if any(found):
            facts.append(":hasAllergen " + ", ".join(f":{a}" for a in found if a))
        lines.append(" ;\n    ".join(facts) + " .")

    lines += ["", "# ---------- Menu ----------"]
    seen = set()
    for number, row in enumerate(dishes, start=2):     # row 1 is the header in Excel
        label = row.get("dish", "").lower()
        where = f"menu.csv row {number}"
        if not label:
            continue
        if label in seen:
            problems.append(f"'{label}' appears twice ({where}).")
        seen.add(label)
        try:
            price = float(row.get("price", "").replace("$", "").replace(",", "."))
        except ValueError:
            problems.append(f"The price of '{label}' is not a number ({where}).")
            continue
        facts = [f":{name_of(label)} a :Dish", f"rdfs:label {text(label)}",
                 f":category {text(row.get('category', '').lower() or 'other')}", f":price {price}"]
        facts += [f":alias {text(alias)}" for alias in items(row.get("alias"))]
        facts.append(f":ingredientsVerified {'true' if row.get('verified', '').lower() in YES else 'false'}")
        free = [allergen(a, where) for a in items(row.get("free_of"))]
        if any(free):
            facts.append(":claimsFreeOf " + ", ".join(f":{a}" for a in free if a))
        parts = [f":{ingredient(part)}" for part in items(row.get("ingredients"))]
        if not parts:
            problems.append(f"'{label}' has no ingredients ({where}).")
            continue
        facts.append(":contains " + ", ".join(parts))
        lines.append(" ;\n    ".join(facts) + " .\n")
    if named_after_allergen:
        lines += ["# ---------- Ingredients named after an allergen ----------"]
        for label, name in named_after_allergen.items():
            lines.append(f":{name} a :Ingredient ;\n    rdfs:label {text(label)} ;\n    :hasAllergen :{allergens[label]} .")
    return "\n".join(lines) + "\n", problems, notes


def run(client_name):
    client_dir = ROOT / "clients" / client_name
    if not client_dir.exists():
        raise SystemExit(f"No client folder called '{client_name}' in clients/.")
    turtle, problems, notes = build(client_dir)
    if problems:                                       # never replace a good menu with a broken one
        print("Nothing was changed. Please fix the spreadsheet first:")
        for problem in problems:
            print("  -", problem)
        raise SystemExit(1)
    trial = client_dir / "menu.import-check.ttl"
    trial.write_text(turtle, encoding="utf-8")
    try:
        graph = kg.load_graph(trial)                   # does the new file load, and what does the rule find?
    finally:
        trial.unlink()
    (client_dir / "menu.ttl").write_text(turtle, encoding="utf-8")
    dishes = kg.all_dishes(graph)
    print(f"menu.ttl written for {client_name}: {len(dishes)} dish{'es' if len(dishes) != 1 else ''}.")
    for note in dict.fromkeys(notes):
        print("  note:", note)
    warnings = kg.warnings(graph)
    print(f"Knowledge warnings: {len(warnings)}")
    for warning in warnings:
        print("  -", warning)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("Usage: python -m agent_platform.menu_import <client folder name>, e.g. cedar_cafe")
    run(sys.argv[1])
