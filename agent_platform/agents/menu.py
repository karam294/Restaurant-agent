# Menu agent, first version (no AI yet): finds the dish and the allergen in the
# message by matching names from the knowledge graph, then asks the graph.
from rapidfuzz import fuzz, process

from agent_platform import kg

# Words customers use  ->  allergen name in the graph
ALLERGEN_WORDS = {
    "sesame": "sesame", "tahini": "sesame",
    "gluten": "gluten", "wheat": "gluten",
    "milk": "milk", "dairy": "milk", "lactose": "milk",
    "nut": "tree nuts", "nuts": "tree nuts", "pistachio": "tree nuts",
}


def words_of(message):
    for sign in "?!.,-":
        message = message.replace(sign, " ")
    return message.lower().split()


class MenuAgent:
    def __init__(self):
        self.graph = kg.load_graph()
        self.dishes = kg.all_dishes(self.graph)

    def find_dish(self, message):
        for word in words_of(message):
            # fuzzy match, so "humus" still finds "hummus"
            match = process.extractOne(word, self.dishes, scorer=fuzz.ratio, score_cutoff=80)
            if match:
                return match[0]
        return None

    def find_allergen(self, message):
        for word in words_of(message):
            if word in ALLERGEN_WORDS:
                return ALLERGEN_WORDS[word]
        return None

    def handle(self, message,state=None):
        dish = self.find_dish(message)
        allergen = self.find_allergen(message)
        data = {"dish found": dish, "allergen found": allergen}

        if dish and allergen:                       # "Is the hummus sesame-free?"
            status = kg.check_dish(self.graph, dish, allergen)
            data["graph says"] = status
            if status == "contains":
                sources = [i for a, i in kg.allergens_of(self.graph, dish) if a == allergen]
                answer = f"Yes, the {dish} contains {allergen} (from {', '.join(sources)})."
            elif status == "free":
                answer = f"The {dish} has no {allergen} in its verified ingredient list."
            else:
                answer = (f"I can't confirm that the {dish} is free of {allergen}. "
                          "Please check with our staff before ordering.")
            return {"status": "ok", "answer": answer, "data": data}

        if allergen:                                # "I'm allergic to sesame, what can I eat?"
            safe, unsure = kg.what_can_i_eat(self.graph, allergen)
            data["safe"], data["can't confirm"] = safe, unsure
            answer = f"Without {allergen}: {', '.join(safe) or 'nothing I can confirm'}."
            if unsure:
                answer += f" Please ask our staff about: {', '.join(unsure)}."
            return {"status": "ok", "answer": answer, "data": data}

        if dish:                                    # "Tell me about the knafeh"
            found = kg.allergens_of(self.graph, dish)
            listed = ", ".join(f"{a} (from {i})" for a, i in found) or "no recorded allergens"
            return {"status": "ok", "answer": f"The {dish} contains: {listed}.", "data": data}

        return {"status": "no_answer", "answer": "", "data": data}