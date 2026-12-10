# 🧠 QA Recall — Interactive Telegram Bot & Streamlit Dashboard

An automated, spaced-repetition Q&A reminder bot built with **Python**, **Streamlit**, and the **Telegram Bot API**. Designed for QA & Software Testing interview preparation, it delivers topic-filtered questions with spoiler-hidden answers, adaptive reading delays, inline navigation buttons, and a live web dashboard.

---

## ✨ Key Features

* **Interactive Telegram Controls:**
  * Every question includes inline **`▶️ Next Q&A`** and **`📚 Topics`** buttons so you can advance immediately without waiting for the timer.
  * Spoiler-formatted answers (`||answer||`) let you test your recall before tapping to reveal.
  * Slash commands (`/topics`, `/next`, `/all`, `/status`) synced directly with the web dashboard.
* **Smart Spaced-Repetition Engine:**
  * **Topic-wise Round-Robin:** Cycles evenly across all active topics.
  * **Dynamic Reading Delays:** Automatically adjusts the wait time before the next question based on answer length (`Short`, `Medium`, or `Long`).
  * **Quick Recall Repeat:** Periodically re-quizzes previously seen questions (`40%` default probability) to reinforce retention.
* **Automatic Message Chunking:** Safely escapes `MarkdownV2` characters and splits long answers exceeding Telegram's 4,096-character limit without breaking formatting.
* **Streamlit Control Dashboard:**
  * Start/Stop the background bot threads safely using `@st.cache_resource`.
  * Adjust delay timers, repeat probability, and active topics in real time.
  * Upload new Q&A `.json` datasets directly from the browser.
  * Search and preview the full question bank with live activity logs.

---

## 🛠️ Tech Stack & Dependencies

* **Python:** `3.9+` (Tested up to Python `3.14`)
* **External Libraries (`requirements.txt`):**
  * `streamlit` — Interactive web dashboard and singleton thread state management (`@st.cache_resource`).
  * `requests` — Synchronous HTTP client for Telegram Bot API (`sendMessage`, `getUpdates`, `answerCallbackQuery`, `editMessageReplyMarkup`).
* **Standard Python Libraries Used:**
  * `json` — Parsing and storing structured Q&A datasets.
  * `threading` — Running the Telegram long-polling listener and auto-timer scheduler concurrently alongside Streamlit.
  * `collections.defaultdict` — Grouping unseen and seen questions by topic.
  * `random`, `time`, `os`, `datetime` — Repetition probability, timers, environment variables, and logging timestamps.

---

## 📁 Project Structure

```text
qa-recall-bot/
├── app.py                # Main Streamlit dashboard + Telegram bot engine
├── qna_data.json         # Primary Q&A dataset (Topic, Question, Answer)
├── requirements.txt      # Python package dependencies
└── README.md             # Project documentation
```

### Expected JSON Schema (`qna_data.json`)
Your dataset must be a JSON array of objects containing `topic`, `question`, and `answer` keys:

```json
[
  {
    "topic": "Selenium - Theoretical Fundamentals",
    "question": "What is Selenium WebDriver?",
    "answer": "Selenium WebDriver is an open-source framework for automating web browsers..."
  },
  {
    "topic": "Behavioral Questions (Experienced)",
    "question": "What are your strengths?",
    "answer": "My strengths are that I am an honest, responsible, disciplined person..."
  }
]
```

---

## 🚀 Step-by-Step Setup Guide

### Step 1: Create a Telegram Bot & Get Your Chat ID
1. Open Telegram and search for **`@BotFather`**.
2. Send `/newbot`, choose a name and username, and copy the **HTTP API Token** (`BOT_TOKEN`).
   * *Security Tip:* If your token is ever exposed publicly, message `@BotFather` and run `/revoke` immediately.
3. Search for **`@userinfobot`** (or `@RawDataBot`) on Telegram and click **Start** to get your numeric **`CHAT_ID`**.
4. Open your newly created bot in Telegram and send `/start` so it has permission to message you.

---

### Step 2: Local Installation & Setup
1. **Clone or download the project folder:**
   ```bash
   git clone https://github.com/your-username/qa-recall-bot.git
   cd qa-recall-bot
   ```

2. **Create and activate a virtual environment:**
   * **Windows (PowerShell):**
     ```powershell
     python -m venv .venv
     .venv\Scripts\Activate.ps1
     ```
   * **macOS / Linux:**
     ```bash
     python3 -m venv .venv
     source .venv/bin/activate
     ```

3. **Install required libraries:**
   Create `requirements.txt` with:
   ```text
   streamlit
   requests
   ```
   Then run:
   ```bash
   pip install -r requirements.txt
   ```

4. **Configure credentials:**
   Set environment variables or enter them directly in the Streamlit sidebar:
   * **Windows (PowerShell):**
     ```powershell
     $env:BOT_TOKEN="YOUR_TELEGRAM_BOT_TOKEN"
     $env:CHAT_ID="YOUR_TELEGRAM_CHAT_ID"
     ```
   * **macOS / Linux:**
     ```bash
     export BOT_TOKEN="YOUR_TELEGRAM_BOT_TOKEN"
     export CHAT_ID="YOUR_TELEGRAM_CHAT_ID"
     ```

---

### Step 3: Run the Application Locally
Start the Streamlit web server:
```bash
streamlit run app.py
```
1. Open the local URL shown in your terminal (usually `http://localhost:8501`).
2. Verify your **Bot Token** and **Chat ID** in the left sidebar and click **💾 Save Settings**.
3. Click **▶️ Start Bot** at the top of the dashboard.
4. Check your Telegram app—your first Q&A reminder will arrive immediately!

---

## ☁️ 24/7 Cloud Deployment (No Laptop Required)

To keep the bot running 24/7 without leaving your computer turned on:

### Option A: Streamlit Community Cloud + UptimeRobot (100% Free)
1. **Push to GitHub:** Upload `app.py`, `qna_data.json`, and `requirements.txt` to a GitHub repository. *(Ensure no hardcoded tokens are committed).*
2. **Deploy on Streamlit Cloud:**
   * Go to [share.streamlit.io](https://share.streamlit.io) and sign in with GitHub.
   * Click **New app**, select your repository, and set the main file path to `app.py`.
   * Open **Advanced settings → Secrets** and add:
     ```toml
     BOT_TOKEN = "YOUR_TELEGRAM_BOT_TOKEN"
     CHAT_ID = "YOUR_TELEGRAM_CHAT_ID"
     ```
   * Click **Deploy**, open your live app URL, and click **▶️ Start Bot**.
3. **Prevent Sleep Mode:**
   * Create a free monitor at [uptimerobot.com](https://uptimerobot.com) (`HTTP(s)` monitor) pointing to your `.streamlit.app` URL with a **5-minute** ping interval.

### Option B: Render Web Service (Headless / Always-On)
If you prefer running the pure Python worker without the Streamlit UI:
1. Create a **Web Service** on [render.com](https://render.com) connected to your GitHub repo.
2. Set **Build Command** to `pip install -r requirements.txt` and **Start Command** to `python reminder_bot.py`.
3. Add `BOT_TOKEN` and `CHAT_ID` under **Environment Variables**.
4. Point UptimeRobot to your Render service URL every 5 minutes to prevent free-tier spin-down.

---

## 🤖 Telegram Bot Commands Reference

| Command / Button | Action |
| :--- | :--- |
| `/start` or `/topics` | Opens an interactive checklist to toggle specific topics ON/OFF |
| `/next` | Interrupts the current timer and sends the next Q&A immediately |
| `/all` | Enables all topics in the dataset |
| `/status` | Displays active topics, total pool size, and current cycle progress |
| **`▶️ Next Q&A`** (Inline Button) | Attached to every question; fetches the next Q&A on tap |
| **`📚 Topics`** (Inline Button) | Attached to every question; opens the topic filter menu on tap |

---

## 🔧 Troubleshooting

* **`getaddrinfo failed` / `NameResolutionError`:** Indicates a temporary DNS or Wi-Fi drop on your machine, or ISP-level DNS blocking of `api.telegram.org`. Switch your DNS to `8.8.8.8` (Google) or `1.1.1.1` (Cloudflare). The built-in `api_post` retry loop handles brief network drops automatically.
* **`Bad Request: message is too long`:** Telegram enforces a 4,096-character limit per message. The `split_text_chunks` helper automatically splits long answers into numbered parts (`Part 1/2`, `Part 2/2`).
* **Duplicate messages after clicking Start:** Ensure `@st.cache_resource` is intact on `get_bot_engine()` so Streamlit shares a single thread lock across browser refreshes.