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
    "pistachio": "tree nuts", "walnuts": "tree nuts",
    "fish": "fish", "seafood": "fish",
    "egg": "eggs", "eggs": "eggs", "peanut": "peanuts", "peanuts": "peanuts",
    "soy": "soy", "soya": "soy", "celery": "celery", "mustard": "mustard",
    "sulphite": "sulphites", "sulphites": "sulphites", "sulfite": "sulphites", "sulfites": "sulphites",
    "lupin": "lupin", "crustacean": "crustaceans", "crustaceans": "crustaceans",
    "shrimp": "crustaceans", "prawns": "crustaceans", "crab": "crustaceans", "lobster": "crustaceans",
    "mollusc": "molluscs", "molluscs": "molluscs", "mollusk": "molluscs", "mollusks": "molluscs",
    "squid": "molluscs", "mussels": "molluscs", "oysters": "molluscs", "clams": "molluscs",
}                                                # all 14 allergens restaurants must declare in the EU
NUT_WORDS = {"nut", "nuts"}                      # "nut-free" means tree nuts AND peanuts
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

    def find_dishes(self, message):
        """Every dish named in the message, in order. A name must match whole words, with a small
        typo allowed ("humus" finds the hummus), so "grilled chicken" is not the "mixed grill"."""
        words = words_of(message)
        found = []
        for start in range(len(words)):
            best = None
            for name, dish in self.names.items():
                size = len(name.split())
                window = " ".join(words[start:start + size])
                needed = 85 if len(name) <= 6 else 80          # short names must be nearly exact
                if len(window.split()) == size and fuzz.ratio(window, name) >= needed:
                    if best is None or size > best[0]:
                        best = (size, dish)
            if best and best[1] not in found:
                found.append(best[1])
        return found

    def find_dish(self, message):
        dishes = self.find_dishes(message)
        return dishes[0] if dishes else None

    def find_allergens(self, message):
        """Every allergen named in the message, in order ("milk and sesame" -> both)."""
        found = []
        for word in words_of(message):
            for allergen in (["tree nuts", "peanuts"] if word in NUT_WORDS else [ALLERGEN_WORDS.get(word)]):
                if allergen and allergen not in found:
                    found.append(allergen)
        return found

    def find_allergen(self, message):
        allergens = self.find_allergens(message)
        return allergens[0] if allergens else None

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
        dishes = self.find_dishes(message)
        allergens = self.find_allergens(message)
        data = {"dishes found": dishes, "allergens found": allergens}

        if not dishes and self.refers_back(message):  # "How much is it?" right after a dish
            dish = state.get("last_dish")
            if not dish:                              # we don't know which dish: ask, never guess
                return {"status": "ok", "answer": WHICH_DISH, "data": data}
            dishes = [dish]
            data.update({"dishes found": dishes, "dish from": "earlier in this conversation"})
        if dishes:
            state["last_dish"] = dishes[-1]           # remembered for the next question

        if dishes and allergens:                      # every dish x every allergen named
            sentences, results = [], {}
            for dish in dishes:
                for allergen in allergens:
                    status = kg.check_dish(self.graph, dish, allergen)
                    results[f"{dish} / {allergen}"] = status
                    if status == "contains":
                        sources = [s for a, s in kg.allergens_of(self.graph, dish) if a == allergen]
                        sentences.append(f"The {dish} contains {allergen} (from {', '.join(sources)}).")
                    elif status == "free":
                        sentences.append(f"The {dish} has no {allergen} in its verified ingredient list.")
                    else:
                        sentences.append(f"I can't confirm that the {dish} is free of {allergen}.")
            if "unknown" in results.values():
                sentences.append("Please check with our staff before ordering.")
            data["graph says"] = results
            answer = " ".join(sentences)
            return {"status": "ok", "answer": with_note(answer) if "free" in results.values() else answer,
                    "data": data}

        named = " and ".join([", ".join(allergens[:-1]), allergens[-1]] if len(allergens) > 1 else allergens)
        if allergens and words & AVOID_WORDS:          # "I'm allergic to milk and sesame, what can I eat?"
            safe, unsure = [], []
            for dish in sorted(kg.all_dishes(self.graph)):
                statuses = [kg.check_dish(self.graph, dish, allergen) for allergen in allergens]
                if all(status == "free" for status in statuses):
                    safe.append(dish)                  # free of EVERY allergen named
                elif "contains" not in statuses:
                    unsure.append(dish)
            data["safe"], data["can't confirm"] = safe, unsure
            answer = f"Without {named}: {', '.join(safe) or 'nothing I can confirm'}."
            if unsure:
                answer += f" Please ask our staff about: {', '.join(unsure)}."
            return {"status": "ok", "answer": with_note(answer), "data": data}

        if allergens:                                 # "Do you have fish dishes?"
            parts = []
            for allergen in allergens:
                found = kg.dishes_with(self.graph, allergen)
                data[f"dishes with {allergen}"] = found
                parts.append(f"Dishes with {allergen}: {', '.join(found)}." if found
                             else f"None of our dishes lists {allergen}.")
            return {"status": "ok", "answer": " ".join(parts), "data": data}

        if dishes:                                    # "What's in the fattoush?", "How much is the kibbeh?"
            parts = []
            for dish in dishes:
                info = kg.details(self.graph, dish)
                data[dish] = info
                part = (f"The {dish} costs {money(info['price'])} and is made with "
                        f"{', '.join(info['made with'])}. Allergens: {allergen_text(kg.allergens_of(self.graph, dish))}.")
                if not kg.is_verified(self.graph, dish):
                    part += " Its ingredient list is not verified yet, so please check with our staff."
                parts.append(part)
            return {"status": "ok", "answer": " ".join(parts), "data": data}

        category = self.find_category(words)
        if category or words & MENU_WORDS:          # "What's on the menu?", "Do you have desserts?"
            menu = kg.menu_with_prices(self.graph)
            items = [f"{name} ({money(price)})" for name, price, cat in menu if category in (None, cat)]
            title = (f"Our {category}" if category.endswith("s") else f"Our {category} dishes") if category else "Our menu"
            data["category"] = category
            return {"status": "ok", "answer": f"{title}: " + ", ".join(items) + ".", "data": data}

        return {"status": "no_answer", "answer": "", "data": data}