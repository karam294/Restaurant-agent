# The orchestrator: decides who handles each message, remembers ongoing tasks,
# hands the customer over to staff, reuses answers staff chose to remember,
# and runs the safety checks and the log around every message.
import time

from agent_platform import client, control, handoff, learning, logger, safety
from agent_platform.agents.booking import BookingAgent
from agent_platform.agents.info import InfoAgent
from agent_platform.agents.menu import MenuAgent
from agent_platform.router import Router

# How each intent is named when we ask the customer a short question
LABELS = {
    "menu": "the menu",
    "booking": "a table booking",
    "info": "opening hours, delivery or payment",
    "staff": "talking to our staff",
}

DONT_KNOW = "Sorry, I don't know how to help with that. Would you like to talk to our staff?"
HANDED_OVER = ("I've passed your question to our staff, with a short summary so you don't "
               "have to repeat yourself. Their answer will appear here.")
STOPPED = "Our assistant is switched off right now, so a member of our staff will answer you. "
NEW_TOPIC = 0.80   # to interrupt an ongoing task, the router must be at least this sure
YES_WORDS = {"yes", "yeah", "yep", "ok", "okay", "sure", "please"}
# Words that point to one of the options when we asked "is it about A or B?"
OPTION_WORDS = {
    "menu": {"menu", "food", "dish", "dishes"},
    "booking": {"booking", "book", "table", "reservation"},
    "info": {"hours", "delivery", "payment", "open", "info"},
    "staff": {"staff", "person", "manager", "human"},
}
ORDER_WORDS = {"first": 0, "1": 0, "former": 0, "second": 1, "2": 1, "latter": 1}
KNOWLEDGE = {"menu": "menu", "info": "policies"}   # agents whose files can change while the app runs
# Greetings, thanks and goodbyes: a friendly reply instead of "I don't know"
GREETING_WORDS = {"hi", "hello", "hey", "hiya", "marhaba", "salam", "morning", "afternoon", "evening"}
THANKS_WORDS = {"thanks", "thank", "thx", "merci", "shukran"}
BYE_WORDS = {"bye", "goodbye", "ciao"}
FILLER_WORDS = {"good", "you", "so", "very", "much", "a", "lot", "there", "again", "no", "all",
                "for", "the", "your", "help", "and", "great", "have", "nice", "day", "night"}


def small_talk(message, name):
    """A friendly reply if the message is ONLY a greeting, thanks or goodbye, else None.
    "Hello, is the falafel sesame-free?" is a real question, so it gets None."""
    for sign in "?!.,'":
        message = message.replace(sign, " ")
    words = set(message.lower().split())
    if not words or not words <= GREETING_WORDS | THANKS_WORDS | BYE_WORDS | FILLER_WORDS:
        return None
    if words & BYE_WORDS:
        return f"Goodbye, and thank you for choosing {name}!"
    if words & THANKS_WORDS:
        return "You're welcome! Is there anything else I can help you with?"
    if words & GREETING_WORDS:
        return (f"Hello! Welcome to {name}. I can help with our menu and allergens, table bookings, "
                "and opening hours, delivery or payment. What would you like to know?")
    return None


def says_yes(message):
    words = message.lower().replace("!", " ").replace(".", " ").replace(",", " ").split()
    return bool(YES_WORDS & set(words))


class Orchestrator:
    def __init__(self):
        self.router = Router()
        available = {"menu": MenuAgent, "info": InfoAgent, "booking": BookingAgent}
        self.agents = {name: available[name]() for name in client.config()["agents"]}   # chosen per client
        self.memory = learning.Memory()
        self.max_transfers = self.router.thresholds["max_transfers"]   # 3, from config.yaml
        self.name = client.config()["name"].strip()
        handoff.init()

    def to_staff(self, question, state, trace, reason):
        router = trace["router"]
        clear = router["action"] == "route" and (router["intent"] in self.agents or router["intent"] == "staff")
        topic = router["intent"] if clear else "general"      # lets staff sort the queue by topic
        number, summary = handoff.create(state.get("session_id", "terminal"), question,
                                         state.get("history", []), topic)
        trace.update(handled_by="staff", reason=reason,
                     agent={"data": {"handoff number": number, "summary for staff": summary}})
        return HANDED_OVER, trace

    def handle(self, message, state):
        """Guard on the way in, route, final check on the way out, then log."""
        start = time.perf_counter()
        # An edited menu or policy file reaches every agent at once, without a restart (slide 5)
        reloaded = [KNOWLEDGE[name] for name in KNOWLEDGE if name in self.agents and self.agents[name].refresh()]
        blocked = safety.input_guard(message)
        if blocked:
            answer = safety.GUARD_REPLY
            trace = {"router": safety.NO_ROUTER, "handled_by": "input guard", "reason": blocked}
            checks = [f"input guard: BLOCKED ({blocked})"]
        elif control.is_stopped():                      # staff switched the agent off
            answer, trace = self.while_stopped(message, state)
            checks = ["input guard: passed", "agent stopped: chat goes to staff"]
        else:
            state.pop("stopped_case", None)             # running again: a next stop opens a new case
            answer, trace = self.route(message, state)
            data = trace.get("agent", {}).get("data", {})
            answer, checks = safety.final_check(self.agents["menu"].graph, trace["handled_by"],
                                                answer, data)
            checks.insert(0, "input guard: passed")
        if reloaded:
            checks.append(f"knowledge reloaded: {' and '.join(reloaded)} changed")
        trace["checks"] = checks
        latency_ms = round((time.perf_counter() - start) * 1000)
        logger.log(state.get("session_id", "terminal"), message, answer, trace, latency_ms)
        return answer, trace

    def while_stopped(self, message, state):
        """Agent switched off: open ONE staff case per conversation, then just reassure."""
        trace = {"router": safety.NO_ROUTER}
        if "stopped_case" not in state:
            answer, trace = self.to_staff(message, state, trace, "agent stopped by staff")
            state["stopped_case"] = trace["agent"]["data"]["handoff number"]
            return STOPPED + answer, trace
        trace.update(handled_by="staff", reason="agent stopped by staff (case already open)")
        return "Our staff already have your conversation and will answer you here shortly.", trace

    def route(self, message, state):
        decision = self.router.decide(message)
        # The router is unsure, but the message names a dish or an allergen: it's about the menu
        menu = self.agents["menu"]
        if decision["action"] != "route" and (menu.find_dish(message) or menu.find_allergen(message)):
            decision = dict(decision, action="route", intent="menu", overruled="dish or allergen named")
        # "How much is it?" right after a dish: the menu agent answers about that dish,
        # unless the router is very sure the customer changed the subject (like for a booking)
        sure_elsewhere = (decision["action"] == "route" and decision["intent"] != "menu"
                          and decision["score"] >= NEW_TOPIC)
        about_last_dish = (state.get("last_dish") and menu.refers_back(message)
                           and not sure_elsewhere)
        if about_last_dish:
            decision = dict(decision, action="route", intent="menu", overruled="question about the last dish")
        trace = {"router": decision}            # everything that happened, for the inside view

        # 0. We offered staff in our last answer, and the customer says yes
        open_question = state.pop("open_question", None)
        if open_question and says_yes(message):
            return self.to_staff(open_question, state, trace, "customer accepted our offer")

        # 1. We asked "is it about A or B?" and this message is the answer.
        #    We then handle the ORIGINAL question, so the customer doesn't have to repeat it.
        #    A long message that names neither option is a new question instead.
        clarify = state.pop("clarify", None)
        clear_new_question = decision["action"] == "route" and decision["score"] >= NEW_TOPIC
        if clarify and self.answers_clarify(message, clarify["options"]) and not clear_new_question:
            chosen = self.pick_option(message, clarify["options"])
            if chosen == "staff":
                return self.to_staff(clarify["message"], state, trace, "customer chose staff")
            others = [i for i in self.ranked(decision) if i != chosen]
            return self.try_agents(clarify["message"], state, trace, [chosen] + others,
                                   f"customer chose {chosen}", use_memory=True)

        # 2. An agent in the middle of a task (like a booking) gets the message first,
        #    unless the router is very sure the customer changed the subject.
        active = state.get("active_agent")
        if active:
            new_topic = clear_new_question and decision["intent"] != active
            if not new_topic:
                result = self.agents[active].handle(message, state)
                trace.update(handled_by=active, reason="ongoing task", agent=result)
                if result["status"] == "ok":
                    return result["answer"], trace
                state.pop("active_agent", None)   # the agent says it's not for it: use the router

        # Greetings and thanks get a friendly reply (the monitoring panel showed they got "I don't know")
        reply = small_talk(message, self.name)
        if reply:
            trace.update(handled_by="small talk", reason="greeting, thanks or goodbye")
            return reply, trace

        # 3. Staff memory is only used when the agents have no answer (the router is unsure, or
        #    every agent was tried), so a saved staff answer never replaces the menu or policies.
        #    Never for allergen questions or questions about the last dish (the graph answers),
        #    and never when the router is sure the customer wants a person.
        wants_person = decision["action"] == "route" and decision["intent"] == "staff"
        memory_ok = not (menu.find_allergen(message) or about_last_dish or wants_person)

        # 4. Otherwise, the router decides
        if decision["action"] in ("dont_know", "ask") and memory_ok:
            reply = self.remembered(message, trace)
            if reply:
                return reply, trace

        if decision["action"] == "dont_know":
            trace.update(handled_by="orchestrator", reason="router found no match")
            state["open_question"] = message
            return DONT_KNOW, trace

        if decision["action"] == "ask":
            trace.update(handled_by="orchestrator", reason="router not sure: asked a question")
            state["clarify"] = {"message": message, "options": [decision["intent"], decision["second"]]}
            question = (f"Just to be sure: is your question about {LABELS[decision['intent']]}, "
                        f"or about {LABELS[decision['second']]}?")
            return question, trace

        if decision["intent"] == "staff":
            return self.to_staff(message, state, trace, "customer asked for a person")

        order = [decision["intent"]] + [i for i in self.ranked(decision) if i != decision["intent"]]
        return self.try_agents(message, state, trace, order, decision.get("overruled", "router"), memory_ok)

    def remembered(self, message, trace):
        """A staff answer to a similar question, if there is one (the learning loop)."""
        learned = self.memory.lookup(message)
        if not learned:
            return None
        trace.update(handled_by="staff memory", reason="staff answered this before", agent={"data": learned})
        return f"{learned['answer']} (Answer from our staff, {learned.get('date', 'earlier')})"

    def ranked(self, decision):
        """All intents, best router score first."""
        return sorted(decision["all"], key=decision["all"].get, reverse=True)

    def answers_clarify(self, message, options):
        """Is this message a reply to "A or B?" (short, or naming an option), or a new question?"""
        words = set(message.lower().replace(",", " ").replace(".", " ").split())
        if len(words) <= 3 or words & set(ORDER_WORDS):
            return True
        return any(words & OPTION_WORDS[option] for option in options)

    def pick_option(self, reply, options):
        """Which of the two options did the customer mean?"""
        words = set(reply.lower().replace(",", " ").replace(".", " ").split())
        for word in words & set(ORDER_WORDS):           # "the first one"
            return options[ORDER_WORDS[word]]
        for option in options:                          # "the menu", "a table"
            if words & OPTION_WORDS[option]:
                return option
        scores = self.router.scores(reply)              # otherwise: closest examples
        return max(options, key=lambda intent: scores[intent])

    def try_agents(self, message, state, trace, ranked, first_reason, use_memory=False):
        """Ask the best agent first. If it can't answer, pass the message to the next one.
        If none can, a saved staff answer may help; after MAX_TRANSFERS passes, staff take over."""
        tried = []
        for intent in ranked:
            if intent == "staff" or intent not in self.agents:
                continue
            result = self.agents[intent].handle(message, state)
            tried.append(f"{intent}: {result['status']}")
            trace["tried"] = tried
            if result["status"] == "ok":
                reason = first_reason if len(tried) == 1 else f"transferred {len(tried) - 1} time(s)"
                trace.update(handled_by=intent, reason=reason, agent=result)
                return result["answer"], trace
            if len(tried) >= self.max_transfers:
                break
        if use_memory:
            reply = self.remembered(message, trace)
            if reply:
                return reply, trace
        if len(tried) >= self.max_transfers:
            return self.to_staff(message, state, trace, f"{len(tried)} transfers without an answer")
        trace.update(handled_by="orchestrator", reason="no agent could answer")
        state["open_question"] = message
        return DONT_KNOW, trace
