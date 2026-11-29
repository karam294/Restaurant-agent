# The only file that talks to the AI model. Every other file calls these two
# functions, so switching AI service later means changing only this file.
# If the main model fails, it tries once more, then switches to a backup model
# (slide 6: "AI provider down", slide 9: "retry once, then a backup").
import json
import os
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()                                   # reads the .env file in the project folder
_client = None                                  # created at the first AI call, not at start


def get_client():
    """The app starts without a key: menu, allergens, policies and the staff page need no AI.
    Only bookings and staff summaries do; without a key they pass the message to staff."""
    global _client
    if _client is None:
        api_key = os.getenv("GEMINI_API_KEY")
        if not api_key or api_key == "your-key-here":     # the placeholder from .env.example
            raise RuntimeError("No GEMINI_API_KEY found. Create the .env file in the project folder.")
        _client = genai.Client(api_key=api_key)
    return _client

MAIN_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")   # fast model; change here if Google retires it
BACKUP_MODEL = "gemini-3.6-flash"                                  # used only when the main model fails
TRIES_PER_MODEL = 2                                                 # the first try, plus one retry
last_model = None                                                   # which model gave the last answer


def generate(prompt, config):
    """Main model (with one retry), then the backup model (with one retry).
    If everything fails, the last error is raised, and the agents show a polite message."""
    global last_model
    error = None
    ai = get_client()                           # no key: fail at once, no retries
    for model in (MAIN_MODEL, BACKUP_MODEL):
        for _ in range(TRIES_PER_MODEL):
            try:
                response = ai.models.generate_content(model=model, contents=prompt, config=config)
                last_model = model if model == MAIN_MODEL else f"{model} (backup)"
                return response.text
            except Exception as problem:    # no internet, model retired, free limit reached...
                error = problem
                time.sleep(1)               # a short pause before trying again
    raise error


def ask(prompt, system="You are a helpful assistant for a Lebanese restaurant."):
    """Send a question, get text back."""
    return generate(prompt, types.GenerateContentConfig(system_instruction=system))


def ask_json(prompt, schema, system="Extract the requested information. Answer only with JSON."):
    """Send a question, get back a Python dictionary that follows the given shape (schema)."""
    text = generate(prompt, types.GenerateContentConfig(
        system_instruction=system,
        response_mime_type="application/json",   # the answer must be JSON...
        response_json_schema=schema,             # ...in exactly this shape
    ))
    return json.loads(text)


# This part only runs when you start this file directly, to try it out.
if __name__ == "__main__":
    print(ask("Greet a customer in one short sentence."))
    print("Answered by:", last_model)
    print()
    booking_shape = {
        "type": "object",
        "properties": {
            "date": {"type": "string"},
            "time": {"type": "string"},
            "people": {"type": "integer"},
        },
        "required": ["date", "time", "people"],
    }
    print(ask_json("Table for 4 tomorrow at 8pm please", booking_shape))
    print("Answered by:", last_model)
