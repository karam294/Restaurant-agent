# Menu agent (no AI needed): finds the dish and the allergen in the message by
# matching names from the knowledge graph, then asks the graph.
from rapidfuzz import fuzz, process

from agent_platform import client, kg
from agent_platform.agents.info import read_sections

# Words customers use  ->  allergen name in the graph
ALLERGEN_WORDS = {
    "sesame": "sesame", "tahini": "sesame",
    "gluten": "gluten", "wheat": "gluten",
    "milk": "milk", "dairy": "milk", "lactose": "milk",
    "nut": "tree nuts", "nuts": "tree nuts", "pistachio": "tree nuts", "walnuts": "tree nuts",
    "fish": "fish", "seafood": "fish",
    "egg": "eggs", "eggs": "eggs", "peanut": "peanuts", "peanuts": "peanuts",
    "soy": "soy", "soya": "soy", "celery": "celery", "mustard": "mustard",
    "sulphite": "sulphites", "sulphites": "sulphites", "sulfite": "sulphites", "sulfites": "sulphites",
    "lupin": "lupin", "crustacean": "crustaceans", "crustaceans": "crustaceans",
    "shrimp": "crustaceans", "prawns": "crustaceans", "crab": "crustaceans", "lobster": "crustaceans",
    "mollusc": "molluscs", "molluscs": "molluscs", "mollusk": "molluscs", "mollusks": "molluscs",
    "squid": "molluscs", "mussels": "molluscs", "oysters": "molluscs", "clams": "molluscs",
}                                                # all 14 allergens restaurants must declare in the EU
# Words that show the customer must AVOID the allergen (not looking for it)
AVOID_WORDS = {"allergic", "allergy", "allergies", "without", "free", "intolerant", "avoid"}
# Words that mean "show me the menu", and the menu categories
MENU_WORDS = {"menu", "dishes"}
CATEGORY_WORDS = {"mezze": "mezze", "starter": "mezze", "starters": "mezze", "appetizers": "mezze",
                  "main": "main", "mains": "main", "dessert": "dessert", "desserts": "dessert",
                  "sweets": "dessert", "bakery": "bakery"}
# Follow-up questions about the dish we just talked about ("How much is it?")
REFER_WORDS = {"it", "its"}                      # also: a message ending in "that" or "this one"
DETAIL_WORDS = {"much", "price", "cost", "costs", "in", "made", "ingredients", "contain", "contains"}
NOT_ONE_DISH = {"anything", "something", "everything", "dishes", "menu",      # the whole menu,
                "delivery", "deliver", "table", "booking", "reservation", "parking"}   # or another topic
WHICH_DISH = "Which dish do you mean? Tell me its name and I'll check."


def words_of(message):
    for sign in "?!.,-'":
        message = message.replace(sign, " ")
    return message.lower().split()


def money(price):
    return f"${price:.2f}"


def allergy_note():
    """The restaurant's own warning about traces, taken from its Allergies policy (one source of
    truth). Read each time, so an edited policy is used at once. None if there is no such policy."""
    for section in read_sections(client.CLIENT_DIR / "policies"):
        if "allerg" in section["title"].lower():
            sentences = [x.strip() for x in section["text"].replace("\n", " ").split(". ") if x.strip()]
            traces = [x for x in sentences if "trace" in x.lower()] or sentences
            return " ".join(x if x.endswith(".") else x + "." for x in traces)
    return None


def with_note(answer):
    note = allergy_note()
    return f"{answer} {note}" if note else answer


def allergen_text(found):
    """[("tree nuts", "pistachio"), ("tree nuts", "walnuts")] -> "tree nuts (from pistachio, walnuts)" """
    sources = {}
    for allergen, source in found:
        sources.setdefault(allergen, []).append(source)
    return ", ".join(f"{a} (from {', '.join(s)})" for a, s in sources.items()) or "none recorded"


class MenuAgent:
    def __init__(self):
        self.signature = kg.files_signature()        # when the menu files last changed
        self.graph = kg.load_graph()
        self.names = kg.dish_names(self.graph)       # every name or alias -> the dish
        self.categories = {cat for _, _, cat in kg.menu_with_prices(self.graph)}   # this menu's own

    def find_category(self, words):
        """A menu category named in the message: one of this menu's own categories ("drinks",
        "drink"), or a common other word for one ("starters" -> mezze)."""
        for word in words:
            for name in (word, word + "s", word.removesuffix("s")):
                if name in self.categories:
                    return name
            if CATEGORY_WORDS.get(word) in self.categories:
                return CATEGORY_WORDS[word]
        return None

    def refresh(self):
        """Load the graph again if a menu file changed since we loaded it. Returns True if it did.
        A file saved with a mistake (or empty) keeps the last good menu, and is tried again next message."""
        signature = kg.files_signature()
        if signature == self.signature:
            return False
        try:
            graph = kg.load_graph()
        except Exception:
            return False
        if not kg.all_dishes(graph):                 # an empty, half-saved file: keep the last good menu
            return False
        self.graph, self.names, self.signature = graph, kg.dish_names(graph), signature
        self.categories = {cat for _, _, cat in kg.menu_with_prices(graph)}
        return True

    def find_dish(self, message):
        text = " ".join(words_of(message))
        names = list(self.names)
        # 1. Whole names, also with two words ("mixed grill", "baba ghanoush")
        match = process.extractOne(text, names, scorer=fuzz.partial_ratio, score_cutoff=90)
        if match and len(text.replace(" ", "")) >= 4:   # "no" is not "baba ghanoush"
            return self.names[match[0]]
        # 2. One word with a small typo ("humus" still finds "hummus")
        for word in text.split():
            match = process.extractOne(word, names, scorer=fuzz.ratio, score_cutoff=80)
            if match:
                return self.names[match[0]]
        return None

    def find_allergen(self, message):
        for word in words_of(message):
            if word in ALLERGEN_WORDS:
                return ALLERGEN_WORDS[word]
        return None

    def refers_back(self, message):
        """Does the message ask about a dish without naming it, like "How much is it?"?"""
        words = words_of(message)
        if not words or self.find_dish(message) or set(words) & NOT_ONE_DISH:
            return False
        points_back = (set(words) & REFER_WORDS or words[-1] in {"that", "this"}
                       or " ".join(words[-2:]) in {"that one", "this one"})
        asks_detail = set(words) & DETAIL_WORDS or self.find_allergen(message)
        return bool(points_back and asks_detail)

    def handle(self, message, state=None):
        state = {} if state is None else state
        words = set(words_of(message))
        dish = self.find_dish(message)
        allergen = self.find_allergen(message)
        data = {"dish found": dish, "allergen found": allergen}

        if not dish and self.refers_back(message):  # "How much is it?" right after a dish
            dish = state.get("last_dish")
            if not dish:                            # we don't know which dish: ask, never guess
                return {"status": "ok", "answer": WHICH_DISH, "data": data}
            data.update({"dish found": dish, "dish from": "earlier in this conversation"})
        if dish:
            state["last_dish"] = dish               # remembered for the next question

        if dish and allergen:                       # "Is the hummus sesame-free?"
            status = kg.check_dish(self.graph, dish, allergen)
            data["graph says"] = status
            if status == "contains":
                sources = [s for a, s in kg.allergens_of(self.graph, dish) if a == allergen]
                answer = f"The {dish} contains {allergen} (from {', '.join(sources)})."
            elif status == "free":
                answer = with_note(f"The {dish} has no {allergen} in its verified ingredient list.")
            else:
                answer = (f"I can't confirm that the {dish} is free of {allergen}. "
                          "Please check with our staff before ordering.")
            return {"status": "ok", "answer": answer, "data": data}

        if allergen and words & AVOID_WORDS:        # "I'm allergic to sesame, what can I eat?"
            safe, unsure = kg.what_can_i_eat(self.graph, allergen)
            data["safe"], data["can't confirm"] = safe, unsure
            answer = f"Without {allergen}: {', '.join(safe) or 'nothing I can confirm'}."
            if unsure:
                answer += f" Please ask our staff about: {', '.join(unsure)}."
            answer = with_note(answer)
            return {"status": "ok", "answer": answer, "data": data}

        if allergen:                                # "Do you have fish dishes?"
            found = kg.dishes_with(self.graph, allergen)
            data["dishes with it"] = found
            answer = (f"Dishes with {allergen}: {', '.join(found)}." if found
                      else f"None of our dishes lists {allergen}.")
            return {"status": "ok", "answer": answer, "data": data}

        if dish:                                    # "What's in the fattoush?", "How much is the kibbeh?"
            info = kg.details(self.graph, dish)
            found = kg.allergens_of(self.graph, dish)
            data.update(info)
            allergens = allergen_text(found)
            answer = (f"The {dish} costs {money(info['price'])} and is made with "
                      f"{', '.join(info['made with'])}. Allergens: {allergens}.")
            if not kg.is_verified(self.graph, dish):
                answer += " Its ingredient list is not verified yet, so please check with our staff."
            return {"status": "ok", "answer": answer, "data": data}

        category = self.find_category(words)
        if category or words & MENU_WORDS:          # "What's on the menu?", "Do you have desserts?"
            menu = kg.menu_with_prices(self.graph)
            items = [f"{name} ({money(price)})" for name, price, cat in menu if category in (None, cat)]
            title = (f"Our {category}" if category.endswith("s") else f"Our {category} dishes") if category else "Our menu"
            data["category"] = category
            return {"status": "ok", "answer": f"{title}: " + ", ".join(items) + ".", "data": data}

        return {"status": "no_answer", "answer": "", "data": data}