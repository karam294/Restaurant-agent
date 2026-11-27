# The orchestrator: router first, then the right agent.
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


class Orchestrator:
    def __init__(self):
        self.router = Router()
        self.agents = {"menu": MenuAgent(), "info": InfoAgent()}   # booking agent comes later

    def handle(self, message):
        decision = self.router.decide(message)
        trace = {"router": decision}            # everything that happened, for the inside view

        if decision["action"] == "dont_know":
            return DONT_KNOW, trace

        if decision["action"] == "ask":
            question = (f"Just to be sure: is your question about {LABELS[decision['intent']]}, "
                        f"or about {LABELS[decision['second']]}?")
            return question, trace

        agent = self.agents.get(decision["intent"])
        if agent is None:
            return f"(The {decision['intent']} agent is not built yet.)", trace

        result = agent.handle(message)
        trace["agent"] = result
        if result["status"] == "no_answer":
            return DONT_KNOW, trace
        return result["answer"], trace