# The orchestrator: decides who handles each message, and remembers ongoing tasks.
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
NEW_TOPIC = 0.80   # to interrupt an ongoing task, the router must be at least this sure


class Orchestrator:
    def __init__(self):
        self.router = Router()
        self.agents = {"menu": MenuAgent(), "info": InfoAgent(), "booking": BookingAgent()}

    def handle(self, message, state):
        decision = self.router.decide(message)
        trace = {"router": decision}            # everything that happened, for the inside view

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

        # 2. Otherwise, the router decides
        if decision["action"] == "dont_know":
            trace.update(handled_by="orchestrator", reason="router found no match")
            return DONT_KNOW, trace

        if decision["action"] == "ask":
            trace.update(handled_by="orchestrator", reason="router not sure: asked a question")
            question = (f"Just to be sure: is your question about {LABELS[decision['intent']]}, "
                        f"or about {LABELS[decision['second']]}?")
            return question, trace

        agent = self.agents.get(decision["intent"])
        if agent is None:
            trace.update(handled_by="orchestrator", reason="agent not built yet")
            return f"(The {decision['intent']} agent is not built yet.)", trace

        result = agent.handle(message, state)
        trace.update(handled_by=decision["intent"], reason="router", agent=result)
        if result["status"] != "ok":
            return DONT_KNOW, trace
        return result["answer"], trace