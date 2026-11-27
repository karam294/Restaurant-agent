# The only file that talks to the AI model. Every other file calls these two
# functions, so switching AI service later means changing only this file.
import json
import os

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()                                   # reads the .env file in the project folder
api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    raise SystemExit("No GEMINI_API_KEY found. Create the .env file in the project folder (step 3).")
client = genai.Client(api_key=api_key)

MODEL = "gemini-3.5-flash-lite"   # fast model; if Google retires it, change only this line


def ask(prompt, system="You are a helpful assistant for a Lebanese restaurant."):
    """Send a question, get text back."""
    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(system_instruction=system),
    )
    return response.text


def ask_json(prompt, schema, system="Extract the requested information. Answer only with JSON."):
    """Send a question, get back a Python dictionary that follows the given shape (schema)."""
    response = client.models.generate_content(
        model=MODEL,
        contents=prompt,
        config=types.GenerateContentConfig(
            system_instruction=system,
            response_mime_type="application/json",   # the answer must be JSON...
            response_json_schema=schema,             # ...in exactly this shape
        ),
    )
    return json.loads(response.text)


# This part only runs when you start this file directly, to try it out.
if __name__ == "__main__":
    print(ask("Greet a customer in one short sentence."))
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