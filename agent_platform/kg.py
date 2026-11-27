# The knowledge graph: loads the menu facts and applies the allergen rule.
from pathlib import Path
from rdflib import Graph, Literal

MENU_FILE = Path(__file__).parent.parent / "clients" / "olive_thyme" / "menu.ttl"

# The rule: IF a dish contains an ingredient AND that ingredient has an allergen,
#           THEN the dish has that allergen.
RULE = """
PREFIX : <http://olivethyme.example/menu#>
CONSTRUCT { ?dish :dishHasAllergen ?allergen }
WHERE {
    ?dish       :contains    ?ingredient .
    ?ingredient :hasAllergen ?allergen .
}
"""

# A question: which allergens does this dish have, and from which ingredient?
ALLERGENS_OF = """
PREFIX : <http://olivethyme.example/menu#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?allergen ?ingredient WHERE {
    ?dish rdfs:label ?name ;
          :dishHasAllergen ?a ;
          :contains ?i .
    ?i :hasAllergen ?a ;
       rdfs:label ?ingredient .
    ?a rdfs:label ?allergen .
}
"""

# NEW: a yes/no question: has the chef verified this dish's ingredient list?
IS_VERIFIED = """
PREFIX : <http://olivethyme.example/menu#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
ASK { ?dish rdfs:label ?name ; :ingredientsVerified true . }
"""

# NEW: the names of all dishes on the menu
ALL_DISHES = """
PREFIX : <http://olivethyme.example/menu#>
PREFIX rdfs: <http://www.w3.org/2000/01/rdf-schema#>
SELECT ?name WHERE { ?dish a :Dish ; rdfs:label ?name . }
ORDER BY ?name
"""


def load_graph(menu_file=MENU_FILE):
    graph = Graph()
    graph.parse(menu_file, format="turtle")      # read the facts we wrote
    new_facts = graph.query(RULE).graph          # run the rule
    graph += new_facts                           # add what the rule found
    return graph


def allergens_of(graph, dish_name):
    rows = graph.query(ALLERGENS_OF, initBindings={"name": Literal(dish_name)})
    return [(str(row.allergen), str(row.ingredient)) for row in rows]


# NEW
def is_verified(graph, dish_name):
    return graph.query(IS_VERIFIED, initBindings={"name": Literal(dish_name)}).askAnswer


# NEW
def all_dishes(graph):
    return [str(row.name) for row in graph.query(ALL_DISHES)]


# NEW: "Is the hummus sesame-free?"  ->  "contains", "free" or "unknown"
def check_dish(graph, dish_name, allergen_name):
    found = [allergen for allergen, _ in allergens_of(graph, dish_name)]
    if allergen_name in found:
        return "contains"
    if is_verified(graph, dish_name):
        return "free"
    return "unknown"      # nothing recorded, but the list is not verified: never say "free"


# NEW: "I'm allergic to sesame, what can I eat?"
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

    print("Is it sesame-free?")
    for dish in all_dishes(graph):
        print(f"  {dish}: {check_dish(graph, dish, 'sesame')}")

    safe, unsure = what_can_i_eat(graph, "sesame")
    print()
    print("Allergic to sesame?")
    print("  Safe to eat:    ", ", ".join(safe) or "nothing")
    print("  Can't confirm:  ", ", ".join(unsure) or "nothing")