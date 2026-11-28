# The orchestrator: decides who handles each message, remembers ongoing tasks,
# hands the customer over to staff, reuses answers staff chose to remember,
# and runs the safety checks and the log around every message.
import time

from agent_platform import handoff, learning, logger, safety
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
NEW_TOPIC = 0.80   # to interrupt an ongoing task, the router must be at least this sure
YES_WORDS = {"yes", "yeah", "yep", "ok", "okay", "sure", "please"}


def says_yes(message):
    words = message.lower().replace("!", " ").replace(".", " ").replace(",", " ").split()
    return bool(YES_WORDS & set(words))


class Orchestrator:
    def __init__(self):
        self.router = Router()
        self.agents = {"menu": MenuAgent(), "info": InfoAgent(), "booking": BookingAgent()}
        self.memory = learning.Memory()
        handoff.init()

    def to_staff(self, question, state, trace, reason):
        number, summary = handoff.create(state.get("session_id", "terminal"), question,
                                         state.get("history", []))
        trace.update(handled_by="staff", reason=reason,
                     agent={"data": {"handoff number": number, "summary for staff": summary}})
        return HANDED_OVER, trace

    def handle(self, message, state):
        """Guard on the way in, route, final check on the way out, then log."""
        start = time.perf_counter()
        blocked = safety.input_guard(message)
        if blocked:
            answer = safety.GUARD_REPLY
            trace = {"router": safety.NO_ROUTER, "handled_by": "input guard", "reason": blocked}
            checks = [f"input guard: BLOCKED ({blocked})"]
        else:
            answer, trace = self.route(message, state)
            data = trace.get("agent", {}).get("data", {})
            answer, checks = safety.final_check(self.agents["menu"].graph, trace["handled_by"],
                                                answer, data)
            checks.insert(0, "input guard: passed")
        trace["checks"] = checks
        latency_ms = round((time.perf_counter() - start) * 1000)
        logger.log(state.get("session_id", "terminal"), message, answer, trace, latency_ms)
        return answer, trace

    def route(self, message, state):
        decision = self.router.decide(message)
        trace = {"router": decision}            # everything that happened, for the inside view

        # 0. We offered staff in our last answer, and the customer says yes
        open_question = state.pop("open_question", None)
        if open_question and says_yes(message):
            return self.to_staff(open_question, state, trace, "customer accepted our offer")

        # 1. An agent in the middle of a task (like a booking) gets the message first,
        #    unless the router is very sure the customer changed the subject.
        active = state.get("active_agent")
        if active:
            new_topic = (decision["action"] == "route" and decision["intent"] != active
                         and decision["score"] >= NEW_TOPIC)
            if not new_topic:
                result = self.agents[active].handle(message, state)
                trace.update(handled_by=active, reason="ongoing task", agent=result)
                if result["status"] == "ok":
                    return result["answer"], trace
                state.pop("active_agent", None)   # the agent says it's not for it: use the router

        # 2. Staff memory: has staff already answered a question like this?
        #    Never for allergen questions: those always come from the knowledge graph.
        if not self.agents["menu"].find_allergen(message):
            learned = self.memory.lookup(message)
            if learned:
                trace.update(handled_by="staff memory", reason="staff answered this before",
                             agent={"data": learned})
                return f"{learned['answer']} (Answer from our staff, {learned['date']})", trace

        # 3. Otherwise, the router decides
        if decision["action"] == "dont_know":
            trace.update(handled_by="orchestrator", reason="router found no match")
            state["open_question"] = message
            return DONT_KNOW, trace

        if decision["action"] == "ask":
            trace.update(handled_by="orchestrator", reason="router not sure: asked a question")
            question = (f"Just to be sure: is your question about {LABELS[decision['intent']]}, "
                        f"or about {LABELS[decision['second']]}?")
            return question, trace

        if decision["intent"] == "staff":
            return self.to_staff(message, state, trace, "customer asked for a person")

        result = self.agents[decision["intent"]].handle(message, state)
        trace.update(handled_by=decision["intent"], reason="router", agent=result)
        if result["status"] != "ok":
            state["open_question"] = message
            return DONT_KNOW, trace
        return result["answer"], trace  