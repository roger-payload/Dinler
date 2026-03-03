from flask import Flask, render_template, request, jsonify
import weekly_menu
import json
import os
import datetime

app = Flask(__name__)
app.secret_key = os.urandom(24)

STATE_FILE = "state.json"

# Default state structure
# Default state structure
DEFAULT_STATE = {
    "pantry_text": "",
    "pantry_values": [],
    "weekplan_text": "", # Legacy (kept for migration logic if needed, or fallback)
    "weekplan_structured": {}, # Key: DayName, Value: { "present": [], "note": "" }
    "current_menu": [],
    "shopping_list": [],
    "weekly_inspiration": None
}

APP_STATE = DEFAULT_STATE.copy()
FAMILY_CONFIG_FILE = "family_config.json"
FAMILY_MEMBERS = []

def load_family_config():
    global FAMILY_MEMBERS
    if os.path.exists(FAMILY_CONFIG_FILE):
        try:
            with open(FAMILY_CONFIG_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                FAMILY_MEMBERS = data.get("members", [])
        except Exception as e:
            print(f"Error loading family config: {e}")
    else:
        # Fallback default
        FAMILY_MEMBERS = ["Person 1", "Person 2"]

def save_state():
    try:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            json.dump(APP_STATE, f, ensure_ascii=False, indent=2)
    except Exception as e:
        print(f"Error saving state: {e}")

def load_from_disk():
    global APP_STATE
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                loaded = json.load(f)
                APP_STATE = DEFAULT_STATE.copy()
                APP_STATE.update(loaded)
        except Exception as e:
            print(f"Error loading state: {e}")

load_family_config()
load_from_disk()

@app.route("/")
def index():
    # Calculate today's name in Norwegian
    norwegian_days = ["Mandag", "Tirsdag", "Onsdag", "Torsdag", "Fredag", "Lørdag", "Søndag"]
    today_name = norwegian_days[datetime.datetime.now().weekday()]

    # If pantry text is empty, we consider it empty
    pantry_empty = not APP_STATE["pantry_text"] or len(APP_STATE["pantry_text"].strip()) == 0
    
    # Enrich menu items with weekplan data for display (icons etc)
    # This avoids doing logic in Jinja
    display_menu = []
    
    # Helper to clean day name matching (some mismatch potential with casing)
    def get_wp_for_day(day_name):
        # normalize
        d_norm = day_name.strip().capitalize()
        return APP_STATE.get("weekplan_structured", {}).get(d_norm, {"present": [], "note": ""})

    for item in APP_STATE["current_menu"]:
        wp_data = get_wp_for_day(item["day"])
        item_copy = item.copy()
        item_copy["who_present"] = wp_data.get("present", [])
        item_copy["day_note"] = wp_data.get("note", "")
        display_menu.append(item_copy)
        
    # If no menu yet, we pass empty
    if not display_menu and APP_STATE["current_menu"]:
        display_menu = APP_STATE["current_menu"] # fallback

    return render_template(
        "index.html", 
        menu=display_menu, 
        weekplan=APP_STATE["weekplan_text"], 
        shopping_list=APP_STATE["shopping_list"],
        pantry_empty=pantry_empty,
        today=today_name,
        weekly_inspiration=APP_STATE.get("weekly_inspiration"),
        family_members=FAMILY_MEMBERS # Pass to template maybe?
    )

@app.route("/apply_inspiration", methods=["POST"])
def apply_inspiration():
    insp = APP_STATE.get("weekly_inspiration")
    if not insp:
        return jsonify({"error": "No inspiration found"}), 400
    
    day_index = insp.get("day_index")
    meal_data = insp.get("meal")
    
    if day_index is None or not meal_data:
        return jsonify({"error": "Invalid inspiration data"}), 400
        
    if "current_menu" not in APP_STATE or day_index < 0 or day_index >= len(APP_STATE["current_menu"]):
        return jsonify({"error": "Day index out of range"}), 400
        
    # Update menu
    current_day_obj = APP_STATE["current_menu"][day_index]
    current_day_obj["meal"] = meal_data.get("name")
    current_day_obj["ingredients"] = ", ".join(meal_data.get("ingredients", []))
    current_day_obj["reasoning"] = "Valgt fra ukens inspirasjon! 💡"
    current_day_obj["pantry_used"] = [] 
    
    save_state()
    return jsonify({"status": "ok"})

@app.route("/get_data", methods=["GET"])
def get_data():
    """Returns raw text data for Settings modal."""
    # Reload config in case it changed
    load_family_config()
    return jsonify({
        "pantry_text": APP_STATE["pantry_text"],
        "weekplan_text": APP_STATE["weekplan_text"],
        "weekplan_structured": APP_STATE.get("weekplan_structured", {}),
        "family_members": FAMILY_MEMBERS
    })

@app.route("/update_data", methods=["POST"])
def update_data():
    """Updates pantry and weekplan data from local input."""
    data = request.json
    APP_STATE["pantry_text"] = data.get("pantry_text", "")
    
    # Store the structured plan
    APP_STATE["weekplan_structured"] = data.get("weekplan_structured", {})
    
    # Construct legacy weekplan_text for LLM compatibility (temporary or permanent adapter)
    # Format: "Mandag: Person 1, Person 2. Note: ..."
    lines = []
    # Hardcoded sort order for days
    sorter = ["Mandag", "Tirsdag", "Onsdag", "Torsdag", "Fredag", "Lørdag", "Søndag"]
    
    wp_struct = APP_STATE["weekplan_structured"]
    
    for day in sorter:
        if day in wp_struct:
            d_data = wp_struct[day]
            present = d_data.get("present", [])
            note = d_data.get("note", "")
            
            line = f"{day}: "
            if present:
                line += ", ".join(present) + " hjemme."
            else:
                line += "Ingen hjemme?"
            
            if note:
                line += f" Notat: {note}"
            lines.append(line)
            
    APP_STATE["weekplan_text"] = "\n".join(lines)
    
    # We update pantry_values list just in case (split by comma)
    APP_STATE["pantry_values"] = [x.strip() for x in APP_STATE["pantry_text"].split("\n") if x.strip()]
    
    save_state()
    return jsonify({"status": "ok"})

@app.route("/generate_menu", methods=["POST"])
def generate_menu():
    """Generates a completely new menu based on current state."""
    try:
        generate_new_menu_logic()
        return jsonify({"status": "ok"})
    except Exception as e:
        print(f"Error generating menu: {e}")
        return jsonify({"status": "error", "message": str(e)}), 500

@app.route("/remix", methods=["POST"])
def remix():
    data = request.json
    day_to_remix = data.get("day")
    
    if not day_to_remix:
        return jsonify({"error": "Missing day"}), 400

    meals = weekly_menu.load_meals()
    new_meal_data = weekly_menu.remix_meal(
        APP_STATE["pantry_text"],
        meals,
        APP_STATE["weekplan_text"],
        APP_STATE["current_menu"],
        day_to_remix
    )

    if new_meal_data:
        # Update menu
        for i, item in enumerate(APP_STATE["current_menu"]):
            if item["day"] == day_to_remix:
                APP_STATE["current_menu"][i] = new_meal_data
                break
        
        # Handle shopping list additions
        additions = new_meal_data.get("shopping_list_additions", [])
        for item in additions:
            APP_STATE["shopping_list"].append({"item": item, "checked": False})
        
        save_state()
        return jsonify(new_meal_data)
    else:
        return jsonify({"error": "Failed to remix"}), 500

@app.route("/toggle_shop_item", methods=["POST"])
def toggle_shop_item():
    data = request.json
    index = data.get("index")
    if index is not None and 0 <= index < len(APP_STATE["shopping_list"]):
        APP_STATE["shopping_list"][index]["checked"] = not APP_STATE["shopping_list"][index]["checked"]
        save_state()
        return jsonify({"status": "ok", "checked": APP_STATE["shopping_list"][index]["checked"]})
    return jsonify({"error": "Invalid index"}), 400

@app.route("/clear_pantry", methods=["POST"])
def clear_pantry():
    """Performs housekeeping: Clears local pantry text."""
    # We no longer strictly need backup_pantry to Google Sheets if user moved away from it.
    # But sticking to the request "No Sheets", we just clear local state.
    
    APP_STATE["pantry_text"] = ""
    APP_STATE["pantry_values"] = []
    
    save_state()
    return jsonify({"status": "completed"})

@app.route("/get_meals", methods=["GET"])
def get_meals():
    try:
        meals = weekly_menu.load_meals()
        return jsonify(meals)
    except Exception as e:
        return jsonify({"error": str(e)}), 500

@app.route("/save_meals", methods=["POST"])
def save_meals():
    try:
        meals_data = request.json
        # Convert dictionary back to json file
        # The structure of meals.json is { "category": [ {meal1}, {meal2} ... ], ... }
        # The frontend will send exactly this structure.
        
        with open("meals.json", "w", encoding="utf-8") as f:
            json.dump(meals_data, f, ensure_ascii=False, indent=2)
            
        return jsonify({"status": "ok"})
    except Exception as e:
        print(f"Error saving meals: {e}")
        return jsonify({"error": str(e)}), 500

def generate_new_menu_logic():
    meals = weekly_menu.load_meals()
    result = weekly_menu.ask_assistant(
        APP_STATE["pantry_text"], 
        meals, 
        APP_STATE["weekplan_text"]
    )
    APP_STATE["current_menu"] = result.get("menu", [])
    raw_list = result.get("shopping_list", [])
    APP_STATE["shopping_list"] = [{"item": s, "checked": False} for s in raw_list]
    APP_STATE["weekly_inspiration"] = result.get("weekly_inspiration")
    save_state()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
