from flask import Flask, render_template, request, jsonify
import weekly_menu
import json
import os
import datetime

app = Flask(__name__)
app.secret_key = os.urandom(24)

STATE_FILE = "state.json"

# Default state structure
DEFAULT_STATE = {
    "pantry_text": "",
    "pantry_values": [], # Legacy mainly, but we can treat it as a list if we parse it. For now, text is primary.
    "weekplan_text": "",
    "current_menu": [],
    "shopping_list": [] 
}

APP_STATE = DEFAULT_STATE.copy()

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

load_from_disk()

@app.route("/")
def index():
    # Calculate today's name in Norwegian
    norwegian_days = ["Mandag", "Tirsdag", "Onsdag", "Torsdag", "Fredag", "Lørdag", "Søndag"]
    today_name = norwegian_days[datetime.datetime.now().weekday()]

    # If pantry text is empty, we consider it empty
    pantry_empty = not APP_STATE["pantry_text"] or len(APP_STATE["pantry_text"].strip()) == 0
    
    return render_template(
        "index.html", 
        menu=APP_STATE["current_menu"], 
        weekplan=APP_STATE["weekplan_text"], 
        shopping_list=APP_STATE["shopping_list"],
        pantry_empty=pantry_empty,
        today=today_name
    )

@app.route("/get_data", methods=["GET"])
def get_data():
    """Returns raw text data for Settings modal."""
    return jsonify({
        "pantry_text": APP_STATE["pantry_text"],
        "weekplan_text": APP_STATE["weekplan_text"]
    })

@app.route("/update_data", methods=["POST"])
def update_data():
    """Updates pantry and weekplan text from local input."""
    data = request.json
    APP_STATE["pantry_text"] = data.get("pantry_text", "")
    APP_STATE["weekplan_text"] = data.get("weekplan_text", "")
    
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
    save_state()

if __name__ == "__main__":
    app.run(debug=True, port=5000)
