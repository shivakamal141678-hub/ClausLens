import os
from google import genai
from PIL import Image

api_key = os.getenv("GEMINI_API_KEY")
if not api_key:
    raise RuntimeError("GEMINI_API_KEY is not configured.")
client = genai.Client(api_key=api_key)
img = Image.open("form.jpg")

prompt = """Look at this form. List every blank the person must fill in.
Return JSON only: a list of objects with
"field_en" (English name), "field_te" (Telugu name), "type" (text, number, date, or signature)."""

resp = client.models.generate_content(
    model="gemini-2.5-flash",
    contents=[img, prompt],
    config={"response_mime_type": "application/json"},
)
print(resp.text)