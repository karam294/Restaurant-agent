# The knowledge graph: loads the menu facts and applies the allergen rule.
from pathlib import Path
from rdflib import Graph, Literal

from agent_platform import client

MENU_FILE = client.CLIENT_DIR / "menu.ttl"

PREFIXES = """
PREFIX : <http://agentfactory.example/menu#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
"""

# The rule: IF a dish contains an ingredient (directly, or inside another ingredient,
#           like sesame seeds inside zaatar) AND that ingredient has an allergen,
#           THEN the dish has that allergen.   ("contains+" means: one or more steps)
RULE = PREFIXES + """
CONSTRUCT { ?dish :dishHasAllergen ?allergen }
WHERE {
    ?dish a :Dish ;
          :contains+ ?ingredient .
    ?ingredient :hasAllergen ?allergen .
}
"""

# Which allergens does this dish have, and where do they come from?
ALLERGENS_OF = PREFIXES + """
SELECT DISTINCT ?allergen ?source WHERE {
    ?dish rdfs:label ?name ;
          :dishHasAllergen ?a ;
          :contains ?part .
    ?part :contains* ?i .                 # the part itself, or something inside it
    ?i :hasAllergen ?a ;
       rdfs:label ?ingredient .
    ?part rdfs:label ?partLabel .
    ?a rdfs:label ?allergen .
    BIND(IF(?part = ?i, ?ingredient, CONCAT(?ingredient, " in the ", ?partLabel)) AS ?source)
}
"""

IS_VERIFIED = PREFIXES + """
ASK { ?dish rdfs:label ?name ; :ingredientsVerified true . }
"""

ALL_DISHES = PREFIXES + """
SELECT ?name ?price ?category WHERE {
    ?dish a :Dish ; rdfs:label ?name ; :price ?price ; :category ?category .
}
ORDER BY ?name
"""

# Every name a customer might use for a dish: its label and its aliases
DISH_NAMES = PREFIXES + """
SELECT ?name ?label WHERE {
    ?dish a :Dish ; rdfs:label ?label .
    { ?dish rdfs:label ?name } UNION { ?dish :alias ?name }
}
"""

# ---------- Knowledge checks (slide 5: rules flag conflicts, the owner decides) ----------
# 1. A label on the menu says "free of X", but the rule found X in the recipe.
LABEL_CONFLICTS = PREFIXES + """
SELECT ?dishName ?allergenName WHERE {
    ?dish a :Dish ; rdfs:label ?dishName ;
          :claimsFreeOf ?allergen ;
          :dishHasAllergen ?allergen .
    ?allergen rdfs:label ?allergenName .
}
ORDER BY ?dishName
"""

# 2. A dish uses an ingredient the knowledge base knows nothing about (a typo, or a
#    missing file), so its allergens cannot be known.
UNKNOWN_INGREDIENTS = PREFIXES + """
SELECT DISTINCT ?dishName ?ingredient WHERE {
    ?dish a :Dish ; rdfs:label ?dishName ; :contains+ ?ingredient .
    FILTER NOT EXISTS { ?ingredient rdfs:label ?anyName }
}
ORDER BY ?dishName
"""

HAS_UNKNOWN_INGREDIENT = PREFIXES + """
ASK {
    ?dish rdfs:label ?name ; :contains+ ?ingredient .
    FILTER NOT EXISTS { ?ingredient rdfs:label ?anyName }
}
"""

# What goes into the dish (its direct parts), and its price
DETAILS = PREFIXES + """
SELECT ?price ?part WHERE {
    ?dish rdfs:label ?name ; :price ?price ; :contains ?p .
    ?p rdfs:label ?part .
}
"""


def load_graph(menu_file=MENU_FILE):
    graph = Graph()
    for shared in sorted(client.SHARED_DIR.glob("*.ttl")):
        graph.parse(shared, format="turtle")     # public facts every client shares (allergens)
    graph.parse(menu_file, format="turtle")      # this client's own facts (its dishes)
    new_facts = graph.query(RULE).graph          # run the rule
    graph += new_facts                           # add what the rule found
    return graph


def files_signature(menu_file=MENU_FILE):
    """When each knowledge file last changed. If this changes, the graph is loaded again,
    so an update reaches every agent at once (slide 5: one source of truth)."""
    files = sorted(client.SHARED_DIR.glob("*.ttl")) + [Path(menu_file)]
    return tuple((f.name, f.stat().st_mtime_ns) for f in files if f.exists())


def allergens_of(graph, dish_name):
    rows = graph.query(ALLERGENS_OF, initBindings={"name": Literal(dish_name)})
    return sorted((str(row.allergen), str(row.source)) for row in rows)


def is_verified(graph, dish_name):
    return graph.query(IS_VERIFIED, initBindings={"name": Literal(dish_name)}).askAnswer


def all_dishes(graph):
    return [str(row.name) for row in graph.query(ALL_DISHES)]


def menu_with_prices(graph):
    return [(str(row.name), float(row.price), str(row.category)) for row in graph.query(ALL_DISHES)]


def dish_names(graph):
    """{"manakish": "manakish zaatar", "manakish zaatar": "manakish zaatar", ...}"""
    return {str(row.name): str(row.label) for row in graph.query(DISH_NAMES)}


def dishes_with(graph, allergen_name):
    return [dish for dish in all_dishes(graph) if check_dish(graph, dish, allergen_name) == "contains"]


def details(graph, dish_name):
    rows = list(graph.query(DETAILS, initBindings={"name": Literal(dish_name)}))
    if not rows:
        return None
    return {"price": float(rows[0].price), "made with": sorted(str(row.part) for row in rows)}


def has_unknown_ingredient(graph, dish_name):
    return graph.query(HAS_UNKNOWN_INGREDIENT, initBindings={"name": Literal(dish_name)}).askAnswer


def warnings(graph):
    """Problems in the knowledge itself, for staff to fix. An empty list means all is fine."""
    found = []
    for row in graph.query(LABEL_CONFLICTS):
        found.append(f"The menu labels the {row.dishName} as free of {row.allergenName}, "
                     f"but its recipe contains {row.allergenName}.")
    for row in graph.query(UNKNOWN_INGREDIENTS):
        name = str(row.ingredient).split("#")[-1]
        found.append(f"The {row.dishName} uses '{name}', an ingredient the knowledge base does not "
                     "know, so its allergens cannot be checked.")
    return found


# "Is the hummus sesame-free?"  ->  "contains", "free" or "unknown"
def check_dish(graph, dish_name, allergen_name):
    found = [allergen for allergen, _ in allergens_of(graph, dish_name)]
    if allergen_name in found:
        return "contains"
    if is_verified(graph, dish_name) and not has_unknown_ingredient(graph, dish_name):
        return "free"
    return "unknown"      # not verified, or an ingredient we don't know: never say "free"


# "I'm allergic to sesame, what can I eat?"
def what_can_i_eat(graph, allergen_name):
    safe, unsure = [], []
    for dish in all_dishes(graph):
        status = check_dish(graph, dish, allergen_name)
        if status == "free":
            safe.append(dish)
        elif status == "unknown":
            unsure.append(dish)
    return safe, unsure


# This part only runs when you start this file directly, to try it out.
if __name__ == "__main__":
    graph = load_graph()
    print(len(all_dishes(graph)), "dishes on the menu\n")
    for dish in ["manakish zaatar", "falafel", "mixed grill", "sayadieh"]:
        found = ", ".join(f"{a} (from {s})" for a, s in allergens_of(graph, dish))
        print(f"{dish}: {found}")
    print()
    safe, unsure = what_can_i_eat(graph, "sesame")
    print("Allergic to sesame?")
    print("  Safe to eat:  ", ", ".join(safe))
    print("  Can't confirm:", ", ".join(unsure))
    print()
    print("Details of the fattoush:", details(graph, "fattoush"))
    print()
    problems = warnings(graph)
    print(f"Knowledge warnings: {len(problems)}")
    for problem in problems:
        print("  -", problem)
