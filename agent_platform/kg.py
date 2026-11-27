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


def load_graph(menu_file=MENU_FILE):
    graph = Graph()
    graph.parse(menu_file, format="turtle")      # read the facts we wrote
    new_facts = graph.query(RULE).graph          # run the rule
    graph += new_facts                           # add what the rule found
    return graph


def allergens_of(graph, dish_name):
    rows = graph.query(ALLERGENS_OF, initBindings={"name": Literal(dish_name)})
    return [(str(row.allergen), str(row.ingredient)) for row in rows]


# This part only runs when you start this file directly, to try it out.
if __name__ == "__main__":
    written = Graph().parse(MENU_FILE, format="turtle")
    print("Facts we wrote:      ", len(written))
    graph = load_graph()
    print("Facts after the rule:", len(graph))
    print()
    for dish in ["hummus", "tabbouleh", "knafeh"]:
        found = allergens_of(graph, dish)
        text = ", ".join(f"{a} (from {i})" for a, i in found) or "none recorded"
        print(f"{dish}: {text}")