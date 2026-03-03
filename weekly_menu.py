#!/usr/bin/env python3
import json
import time
import datetime
from pathlib import Path

from decouple import config
from google.oauth2 import service_account
from googleapiclient.discovery import build
from openai import OpenAI


BASE_DIR = Path(__file__).resolve().parent

OPENAI_API_KEY = config("OPENAI_API_KEY")
OPENAI_ASSISTANT_ID = config("OPENAI_ASSISTANT_ID")

SHEET_ID = config("GOOGLE_SHEET_ID")
PANTRY_RANGE = config("GOOGLE_SHEET_RANGE")  # f.eks. "Pantry!A:E"
WEEKPLAN_RANGE = config("GOOGLE_WEEKPLAN_RANGE", default="Ukeplan!A:C")

SERVICE_ACCOUNT_FILE = BASE_DIR / "service_account.json"
MEALS_FILE = BASE_DIR / "meals.json"
BACKUP_DIR = BASE_DIR / "backups"

BACKUP_DIR.mkdir(exist_ok=True)

SCOPES = ["https://www.googleapis.com/auth/spreadsheets"]


def get_sheets_service():
	creds = service_account.Credentials.from_service_account_file(
		str(SERVICE_ACCOUNT_FILE),
		scopes=SCOPES,
	)
	return build("sheets", "v4", credentials=creds)


def load_meals():
	with open(MEALS_FILE, "r", encoding="utf-8") as f:
		return json.load(f)


def read_pantry():
	service = get_sheets_service()
	result = service.spreadsheets().values().get(
		spreadsheetId=SHEET_ID,
		range=PANTRY_RANGE,
	).execute()

	values = result.get("values", [])
	if not values:
		return [], "Ingen varer registrert i pantry."

	# Første rad antas å være header
	header, *rows = values
	pantry_values = rows

	if not pantry_values:
		return [], "Ingen varer registrert i pantry."

	lines = []
	for row in pantry_values:
		item = row[0] if len(row) > 0 else ""
		amount = row[1] if len(row) > 1 else ""
		location = row[2] if len(row) > 2 else ""
		# row[3] = category (hopper over i teksten)
		notes = row[4] if len(row) > 4 else ""

		if not item:
			continue

		desc = item
		if amount:
			desc += f", {amount}"
		if location:
			desc += f" ({location})"
		if notes:
			desc += f" – {notes}"

		lines.append(f"• {desc}")

	pantry_text = "\n".join(lines) if lines else "Ingen varer registrert i pantry."
	return pantry_values, pantry_text


def backup_pantry(pantry_values):
	timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
	backup_file = BACKUP_DIR / f"pantry_backup_{timestamp}.json"
	with open(backup_file, "w", encoding="utf-8") as f:
		json.dump(pantry_values, f, ensure_ascii=False, indent=2)
	print(f"[INFO] Pantry backup: {backup_file}")


def clear_pantry_contents():
	"""
	Tømmer INNHOLDET i pantry (fra rad 2 og ned), men lar header-raden stå.
	Antar at kolonnene er A:E.
	"""
	service = get_sheets_service()
	sheet_name = PANTRY_RANGE.split("!")[0]
	clear_range = f"{sheet_name}!A2:E"

	service.spreadsheets().values().clear(
		spreadsheetId=SHEET_ID,
		range=clear_range,
	).execute()

	print("[INFO] Pantry contents cleared (headers kept).")


def read_weekplan():
	"""
	Leser ukeplan fra f.eks. 'Ukeplan!A:C'
	Forventer header: Dag | Hvem er hjemme | Notater
	"""
	service = get_sheets_service()
	result = service.spreadsheets().values().get(
		spreadsheetId=SHEET_ID,
		range=WEEKPLAN_RANGE,
	).execute()

	values = result.get("values", [])
	if not values:
		return [], "Ingen ukeplan spesifisert."

	header, *rows = values
	week_rows = []
	lines = []

	for row in rows:
		day = row[0] if len(row) > 0 else ""
		who = row[1] if len(row) > 1 else ""
		notes = row[2] if len(row) > 2 else ""

		if not day:
			continue

		week_rows.append(
			{
				"day": day,
				"who": who,
				"notes": notes,
			}
		)

		desc = f"{day}: {who or 'ukjent hvem som er hjemme'}"
		if notes:
			desc += f". Notater: {notes}"
		lines.append(f"- {desc}")

	weekplan_text = "\n".join(lines) if lines else "Ingen ukeplan spesifisert."
	return week_rows, weekplan_text


def ask_assistant(pantry_text, meals, weekplan_text):
    client = OpenAI(api_key=OPENAI_API_KEY)

    meals_json = json.dumps(meals, ensure_ascii=False, indent=2)

    user_prompt = f"""Lag en ukesmeny for familien vår.

Data du har tilgjengelig:

1) Faste middager (JSON):
{meals_json}

2) Pantry:
{pantry_text}

3) Ukeplan:
{weekplan_text}

VIKTIG: Svar KUN med gyldig JSON. Ingen markdown.
Format:
{{
  "menu": [
    {{
      "day": "Mandag",
      "meal": "Navn på rett",
      "ingredients": "Kort liste",
      "reasoning": "...",
      "pantry_used": ["vare1"]
    }},
    ...
  ],
  "shopping_list": [
    "Vare 1",
    "Vare 2"
  ],
  "weekly_inspiration": {{
    "text": "Visste du at det er den internasjonale pannekakedagen på torsdag?",
    "meal": {{ "name": "Pannekaker", "ingredients": ["Mel", "Melk", "Egg"], "instructions_short": "..." }},
    "day": "Torsdag",
    "day_index": 3
  }}
}}
Den ukentlige inspirasjonen skal bør være relatert til en faktisk sesong, merkedag eller bare et godt tips for uken.
"""

    try:
        thread = client.beta.threads.create()
        client.beta.threads.messages.create(
            thread_id=thread.id,
            role="user",
            content=user_prompt,
        )

        run = client.beta.threads.runs.create(
            thread_id=thread.id,
            assistant_id=OPENAI_ASSISTANT_ID,
            additional_instructions="You must output ONLY valid JSON. The JSON must be an object with keys 'menu', 'shopping_list', and 'weekly_inspiration'."
        )

        while run.status in ("queued", "in_progress", "cancelling"):
            time.sleep(1)
            run = client.beta.threads.runs.retrieve(
                thread_id=thread.id,
                run_id=run.id,
            )

        if run.status != "completed":
            raise RuntimeError(f"Assistant run failed with status {run.status}")

        messages = client.beta.threads.messages.list(thread_id=thread.id)

        for msg in messages.data:
            if msg.role == "assistant":
                for part in msg.content:
                    if part.type == "text":
                        response_text = part.text.value
                        cleaned_text = response_text.replace("```json", "").replace("```", "").strip()
                        try:
                            data = json.loads(cleaned_text)
                            # Validate basic structure
                            if "menu" not in data or "shopping_list" not in data:
                                # Fallback if AI returns just list or wrong format
                                if isinstance(data, list):
                                    return {"menu": data, "shopping_list": []}
                                print("DEBUG: Missing keys in response")
                            
                            # Ensure weekly_inspiration key exists even if empty
                            if "weekly_inspiration" not in data:
                                data["weekly_inspiration"] = None
                            
                            return data
                        except json.JSONDecodeError:
                            print(f"DEBUG: Failed to parse JSON. Raw response:\n{response_text}")
                            raise
    except Exception as e:
        print(f"Error parsing assistant response: {e}")
        return {"menu": [], "shopping_list": []}

    return {"menu": [], "shopping_list": []}


def remix_meal(pantry_text, meals, weekplan_text, current_menu, day_to_remix):
	client = OpenAI(api_key=OPENAI_API_KEY)
	meals_json = json.dumps(meals, ensure_ascii=False, indent=2)
	current_menu_json = json.dumps(current_menu, ensure_ascii=False, indent=2)

	user_prompt = f"""Vi har en ukesmeny, men ønsker å bytte ut middagen for én spesifikk dag.

Data:
1) Gjeldende ukesmeny (JSON):
{current_menu_json}

2) Faste middager (JSON):
{meals_json}

3) Pantry:
{pantry_text}

4) Ukeplan:
{weekplan_text}

OPPGAVE: Foreslå en NY middag for dag: "{day_to_remix}".
Den nye middagen må passe inn med resten av uka (variasjon, utnyttelse av råvarer).
Behold de andre dagene nøyaktig som de er.

VIKTIG: Svar KUN med gyldig JSON for den ENE dagen som er endret.
Format:
{{
	"day": "{day_to_remix}",
	"meal": "Nytt rettnavn",
	"ingredients": "Ingredienser...",
	"reasoning": "Hvorfor denne passer bedre/godt",
	"pantry_used": ["Vare fra pantry 1"],
	"shopping_list_additions": ["Ny ting 1", "Ny ting 2"]
}}
"""

	try:
		thread = client.beta.threads.create()
		client.beta.threads.messages.create(
			thread_id=thread.id,
			role="user",
			content=user_prompt,
		)

		run = client.beta.threads.runs.create(
			thread_id=thread.id,
			assistant_id=OPENAI_ASSISTANT_ID,
			additional_instructions="You must output ONLY valid JSON. A single object with keys day, meal, ingredients, reasoning, pantry_used, shopping_list_additions."
		)

		while run.status in ("queued", "in_progress", "cancelling"):
			time.sleep(1)
			run = client.beta.threads.runs.retrieve(
				thread_id=thread.id,
				run_id=run.id,
			)

		if run.status != "completed":
			raise RuntimeError(f"Assistant run failed with status {run.status}")

		messages = client.beta.threads.messages.list(thread_id=thread.id)

		for msg in messages.data:
			if msg.role == "assistant":
				for part in msg.content:
					if part.type == "text":
						response_text = part.text.value
						cleaned_text = response_text.replace("```json", "").replace("```", "").strip()
						try:
							return json.loads(cleaned_text)
						except json.JSONDecodeError:
							print(f"DEBUG: Failed to parse Remix JSON. Raw response:\n{response_text}")
							return None
	except Exception as e:
		print(f"Error remixing meal: {e}")
		return None

	return None


def main():
	meals = load_meals()
	pantry_values, pantry_text = read_pantry()
	week_rows, weekplan_text = read_weekplan()

	backup_pantry(pantry_values)
	clear_pantry_contents()

	menu_text = ask_assistant(pantry_text, meals, weekplan_text)

	# Cron / mail / whatnot kan bruke stdout videre
	print(menu_text)


if __name__ == "__main__":
	main()
