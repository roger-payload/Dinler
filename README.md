# Dinler 🍽️
**An AI-Powered Weekly Meal Planner**

Dinler is a smart, interactive web application designed to simplify your weekly meal planning. It uses OpenAI's GPT models to generate personalized weekly menus based on your pantry contents, calendar restrictions, and a personal cookbook database.

## 🚀 Features

*   **🤖 AI Menu Generation**: Creates a complete 7-day dinner plan using your existing ingredients to minimize food waste.
*   **🛒 Recursive Shopping List**: Automatically generates a shopping list based on the menu. Adding custom items is supported.
*   **📦 Pantry Management**: Keep track of what you have home. The AI prioritizes using these items.
*   **📅 Calendar Integration**: Specify who is home or busy on specific days (e.g., "Dad traveling Tuesday"), and the AI adapts the meal complexity accordingly.
*   **🔄 Remix Meals**: Not feeling a specific suggestion? Click the remix button to get a new proposal for that day, instantly adjusting the shopping list.
*   **📖 Interactive Cookbook**: built-in Recipe Manager to add, edit, and organize your favorite meals. Supports niche categories (e.g., "Christmas", "Summer").
*   **💾 Local Persistence**: All data is stored locally. No external databases required (removed Google Sheets dependency).

## 🛠️ Setup & Installation

### Prerequisites
*   Python 3.8+
*   An OpenAI API Key (with Assistant API access)

### Installation
1.  **Clone the repository**:
    ```bash
    git clone https://github.com/roger-payload/Dinler.git
    cd Dinler
    ```

2.  **Install dependencies**:
    ```bash
    pip install flask openai python-decouple
    ```

3.  **Configure Environment**:
    Create a `.env` file in the root directory:
    ```env
    OPENAI_API_KEY=your_sk_key_here
    OPENAI_ASSISTANT_ID=your_assistant_id
    ```

4.  **Data Files**:
    Ensure `meals.json` exists (a starter file is included). `state.json` will be created automatically.

## 🏃‍♂️ Usage

1.  **Start the Server**:
    ```bash
    python app.py
    ```
2.  **Open in Browser**:
    Navigate to `http://127.0.0.1:5000`

3.  **Workflow**:
    *   Click **⚙️ Settings** to update your Pantry list and Week Plan (who is home/busy).
    *   Click **Generer Ukesmeny** to let the AI build your plan.
    *   Use **📖 Cookbook** to manage your recipes.
    *   Check off items in the **Shopping List** as you buy them.

## 📝 License
Personal project by Roger Bløtekjær.
