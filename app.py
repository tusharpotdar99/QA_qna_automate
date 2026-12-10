import json
import os
import random
import threading
import time
from collections import defaultdict
from datetime import datetime

import requests
import streamlit as st

# --- PAGE CONFIG ---
st.set_page_config(page_title="QA Recall Telegram Bot", page_icon="🧠", layout="wide")

# --- DEFAULT CONFIGURATION ---
DEFAULT_BOT_TOKEN = os.getenv("BOT_TOKEN", "9105379145:AAFZRB6zE6W-yipAcYNdImrvdHJAvxZSKe4")
DEFAULT_CHAT_ID = os.getenv("CHAT_ID", "6424888235")
DEFAULT_DATA_FILE = "qna_data.json"

MAX_TELEGRAM_LEN = 3500


# --- SHARED SINGLETON ENGINE (Survives Streamlit Reruns) ---
@st.cache_resource
def get_bot_engine():
    return {
        "lock": threading.Lock(),
        "wake_event": threading.Event(),
        "stop_event": threading.Event(),
        "running": False,
        "listener_started": False,
        "selected_topics": [],  # Empty [] = All Topics active
        "seen_ids": set(),
        "topic_index": 0,
        "cycle_count": 1,
        "logs": [],
        "last_sent": None,
        "next_send_timestamp": None,
        "config": {
            "bot_token": DEFAULT_BOT_TOKEN,
            "chat_id": DEFAULT_CHAT_ID,
            "repeat_prob": 0.4,
            "short_max": 400,
            "medium_max": 1200,
            "delay_short": 2,
            "delay_medium": 7,
            "delay_long": 15,
        },
    }


engine = get_bot_engine()


def add_log(message):
    timestamp = datetime.now().strftime("%H:%M:%S")
    with engine["lock"]:
        engine["logs"].insert(0, f"[{timestamp}] {message}")
        engine["logs"] = engine["logs"][:50]  # Keep last 50 logs


def escape_markdown_v2(text):
    special_chars = r"_*[]()~`>#+-=|{}.!"
    for char in special_chars:
        text = text.replace(char, f"\\{char}")
    return text


@st.cache_data
def load_all_qna(file_path):
    if not os.path.exists(file_path):
        return []
    with open(file_path, "r", encoding="utf-8") as f:
        data = json.load(f)
    for idx, item in enumerate(data):
        item["id"] = idx
    return data


def get_active_qna(all_data, selected_topics):
    if not selected_topics:
        return all_data
    selected_lower = {t.strip().lower() for t in selected_topics}
    filtered = [
        item for item in all_data
        if item.get("topic", "").strip().lower() in selected_lower
    ]
    return filtered if filtered else all_data


def get_dynamic_delay_minutes(answer_text):
    cfg = engine["config"]
    length = len(answer_text.strip())
    if length <= cfg["short_max"]:
        return cfg["delay_short"], "Short"
    elif length <= cfg["medium_max"]:
        return cfg["delay_medium"], "Medium"
    else:
        return cfg["delay_long"], "Long"


def get_next_question(all_data):
    with engine["lock"]:
        qna_list = get_active_qna(all_data, engine["selected_topics"])
        if not qna_list:
            return None, False, 0, 0, 1

        all_ids = {item["id"] for item in qna_list}
        active_seen = engine["seen_ids"] & all_ids

        if len(active_seen) >= len(all_ids):
            engine["cycle_count"] += 1
            engine["seen_ids"] -= all_ids
            active_seen = set()
            add_log(f"🎉 Cycle {engine['cycle_count']} started!")

        topics_order = list(dict.fromkeys(item.get("topic", "General") for item in qna_list))
        unseen_by_topic = defaultdict(list)
        seen_by_topic = defaultdict(list)

        for item in qna_list:
            t = item.get("topic", "General")
            if item["id"] in active_seen:
                seen_by_topic[t].append(item)
            else:
                unseen_by_topic[t].append(item)

        num_topics = len(topics_order)
        want_repeat = (len(active_seen) >= 5) and (random.random() < engine["config"]["repeat_prob"])

        chosen_item = None
        is_repeat = False

        for offset in range(num_topics):
            idx = (engine["topic_index"] + offset) % num_topics
            candidate_topic = topics_order[idx]

            if want_repeat and seen_by_topic[candidate_topic]:
                engine["topic_index"] = (idx + 1) % num_topics
                chosen_item = random.choice(seen_by_topic[candidate_topic])
                is_repeat = True
                break

            if unseen_by_topic[candidate_topic]:
                engine["topic_index"] = (idx + 1) % num_topics
                chosen_item = random.choice(unseen_by_topic[candidate_topic])
                engine["seen_ids"].add(chosen_item["id"])
                is_repeat = False
                break

        if chosen_item is None:
            remaining_unseen = [item for item in qna_list if item["id"] not in active_seen]
            chosen_item = random.choice(remaining_unseen)
            engine["seen_ids"].add(chosen_item["id"])
            is_repeat = False

        seen_count = len(engine["seen_ids"] & all_ids)
        total_count = len(all_ids)
        cycle_num = engine["cycle_count"]

    return chosen_item, is_repeat, seen_count, total_count, cycle_num


def split_text_chunks(text, max_len):
    if len(text) <= max_len:
        return [text]
    chunks = []
    remaining = text
    while len(remaining) > max_len:
        split_idx = remaining.rfind("\n", 0, max_len)
        if split_idx == -1:
            split_idx = remaining.rfind(" ", 0, max_len)
        if split_idx == -1:
            split_idx = max_len
        chunks.append(remaining[:split_idx].strip())
        remaining = remaining[split_idx:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


def api_post(method, payload, retries=3, delay=3):
    token = engine["config"]["bot_token"]
    base_url = f"https://api.telegram.org/bot{token}"
    for attempt in range(1, retries + 1):
        try:
            return requests.post(f"{base_url}/{method}", json=payload, timeout=15)
        except Exception as e:
            add_log(f"[NETWORK ERROR - Attempt {attempt}/{retries}] {e}")
            if attempt < retries:
                time.sleep(delay)
    return None


def send_telegram_reminder(item, is_repeat, seen_count, total_count, cycle_num, next_delay_mins, length_label):
    chat_id = engine["config"]["chat_id"]
    topic_esc = escape_markdown_v2(item.get("topic", "General"))
    q_esc = escape_markdown_v2(item["question"])
    raw_answer = item["answer"]

    badge = "🔁 *Quick Recall Repeat*" if is_repeat else f"🆕 *Cycle {cycle_num} \\({seen_count}/{total_count}\\)*"

    header = (
        f"🧠 *QA Recall* \\| {badge}\n"
        f"📂 *Topic:* {topic_esc}\n\n"
        f"❓ *Question:*\n{q_esc}\n\n"
    )
    footer = f"\n\n⏳ _Answer: {length_label} \\| Next in {next_delay_mins}m \\| /topics \\| /next_"

    qna_reply_markup = {
        "inline_keyboard": [
            [
                {"text": "▶️ Next Q&A", "callback_data": "send_next"},
                {"text": "📚 Topics", "callback_data": "open_topics"},
            ]
        ]
    }

    available_len = MAX_TELEGRAM_LEN - len(header) - len(footer) - 60
    safe_raw_chunk_size = max(500, int(available_len * 0.82))
    raw_chunks = split_text_chunks(raw_answer, safe_raw_chunk_size)
    total_parts = len(raw_chunks)

    for idx, chunk in enumerate(raw_chunks, start=1):
        a_esc = escape_markdown_v2(chunk)
        is_last_part = (idx == total_parts)
        part_footer = footer if is_last_part else ""

        if total_parts == 1:
            part_label = "💡 *Answer \\(Tap to reveal\\):*\n"
            msg = f"{header}{part_label}||{a_esc}||{part_footer}"
        elif idx == 1:
            part_label = f"💡 *Answer \\(Part 1/{total_parts} \\- Tap to reveal\\):*\n"
            msg = f"{header}{part_label}||{a_esc}||{part_footer}"
        else:
            part_label = f"💡 *Answer \\(Part {idx}/{total_parts} \\- Tap to reveal\\):*\n"
            msg = f"{part_label}||{a_esc}||{part_footer}"

        if len(msg) > 4090:
            overflow = len(msg) - 4085
            a_esc = a_esc[:-overflow].rstrip("\\")
            msg = (
                f"{header}{part_label}||{a_esc}||{part_footer}"
                if idx == 1
                else f"{part_label}||{a_esc}||{part_footer}"
            )

        payload = {
            "chat_id": chat_id,
            "text": msg,
            "parse_mode": "MarkdownV2",
        }
        if is_last_part:
            payload["reply_markup"] = qna_reply_markup

        res = api_post("sendMessage", payload)
        if res and res.status_code == 200:
            add_log(f"[SENT] [{item['topic']}] {item['question'][:50]}...")
            engine["last_sent"] = item
        elif res:
            add_log(f"[ERROR] {res.text}")

        if total_parts > 1 and idx < total_parts:
            time.sleep(1)


def build_topics_keyboard(all_topics):
    with engine["lock"]:
        selected = set(engine["selected_topics"])

    rows = []
    for idx, topic in enumerate(all_topics):
        is_on = (not selected) or (topic in selected)
        icon = "✅" if is_on else "⬜"
        rows.append([{"text": f"{icon} {topic}", "callback_data": f"toggle:{idx}"}])

    rows.append([
        {"text": "🌟 Select All", "callback_data": "select_all"},
        {"text": "🧹 Clear All", "callback_data": "clear_all"},
    ])
    rows.append([{"text": "▶️ Send Next Q&A Now", "callback_data": "send_next"}])
    return {"inline_keyboard": rows}


def send_topics_menu(all_topics, total_q_count):
    chat_id = engine["config"]["chat_id"]
    with engine["lock"]:
        count_txt = (
            f"All Topics ({total_q_count} Qs)"
            if not engine["selected_topics"]
            else f"{len(engine['selected_topics'])} Topic(s) selected"
        )

    api_post("sendMessage", {
        "chat_id": chat_id,
        "text": f"📚 *Select Topics for Q&A Reminders*\nCurrent: _{escape_markdown_v2(count_txt)}_\n\nTap any topic below to toggle ON/OFF:",
        "parse_mode": "MarkdownV2",
        "reply_markup": build_topics_keyboard(all_topics)
    })


def send_status(all_data, all_topics):
    chat_id = engine["config"]["chat_id"]
    with engine["lock"]:
        active_list = get_active_qna(all_data, engine["selected_topics"])
        active_ids = {i["id"] for i in active_list}
        seen_in_active = len(engine["seen_ids"] & active_ids)
        sel = list(engine["selected_topics"])
        cyc = engine["cycle_count"]

    topics_str = ", ".join(sel) if sel else f"All ({len(all_topics)} topics)"
    text = (
        f"📊 *Current Bot Status*\n"
        f"• *Active Topics:* {escape_markdown_v2(topics_str)}\n"
        f"• *Questions Pool:* {len(active_list)}\n"
        f"• *Cycle {cyc} Progress:* {seen_in_active}/{len(active_list)}"
    )
    api_post("sendMessage", {"chat_id": chat_id, "text": text, "parse_mode": "MarkdownV2"})


def telegram_listener(all_data, all_topics):
    offset = None
    total_q_count = len(all_data)

    while not engine["stop_event"].is_set():
        try:
            token = engine["config"]["bot_token"]
            chat_id = str(engine["config"]["chat_id"])
            base_url = f"https://api.telegram.org/bot{token}"

            params = {"timeout": 15}
            if offset is not None:
                params["offset"] = offset

            res = requests.get(f"{base_url}/getUpdates", params=params, timeout=20)
            if res.status_code != 200:
                time.sleep(2)
                continue

            updates = res.json().get("result", [])
            for upd in updates:
                offset = upd["update_id"] + 1

                if "message" in upd:
                    msg = upd["message"]
                    if str(msg.get("chat", {}).get("id")) != chat_id:
                        continue
                    cmd = msg.get("text", "").strip().lower()

                    if cmd in ("/topics", "/start"):
                        send_topics_menu(all_topics, total_q_count)
                    elif cmd == "/all":
                        with engine["lock"]:
                            engine["selected_topics"] = []
                        api_post("sendMessage", {"chat_id": chat_id, "text": "🌟 All topics enabled!"})
                    elif cmd == "/next":
                        add_log("📩 /next command received from Telegram")
                        engine["wake_event"].set()
                    elif cmd == "/status":
                        send_status(all_data, all_topics)

                elif "callback_query" in upd:
                    cb = upd["callback_query"]
                    if str(cb.get("message", {}).get("chat", {}).get("id")) != chat_id:
                        continue

                    data = cb.get("data", "")
                    msg_id = cb["message"]["message_id"]

                    if data.startswith("toggle:"):
                        t_idx = int(data.split(":")[1])
                        target_topic = all_topics[t_idx]
                        with engine["lock"]:
                            if not engine["selected_topics"]:
                                engine["selected_topics"] = [t for t in all_topics if t != target_topic]
                            elif target_topic in engine["selected_topics"]:
                                engine["selected_topics"].remove(target_topic)
                            else:
                                engine["selected_topics"].append(target_topic)

                        api_post("editMessageReplyMarkup", {
                            "chat_id": chat_id,
                            "message_id": msg_id,
                            "reply_markup": build_topics_keyboard(all_topics)
                        })
                        api_post("answerCallbackQuery", {"callback_query_id": cb["id"], "text": f"Updated: {target_topic}"})

                    elif data == "select_all":
                        with engine["lock"]:
                            engine["selected_topics"] = []
                        api_post("editMessageReplyMarkup", {
                            "chat_id": chat_id,
                            "message_id": msg_id,
                            "reply_markup": build_topics_keyboard(all_topics)
                        })
                        api_post("answerCallbackQuery", {"callback_query_id": cb["id"], "text": "All topics selected!"})

                    elif data == "clear_all":
                        with engine["lock"]:
                            engine["selected_topics"] = [all_topics[0]]
                        api_post("editMessageReplyMarkup", {
                            "chat_id": chat_id,
                            "message_id": msg_id,
                            "reply_markup": build_topics_keyboard(all_topics)
                        })
                        api_post("answerCallbackQuery", {"callback_query_id": cb["id"], "text": f"Reset to: {all_topics[0]}"})

                    elif data == "send_next":
                        api_post("answerCallbackQuery", {"callback_query_id": cb["id"], "text": "Sending next Q&A..."})
                        add_log("▶️ 'Next Q&A' button clicked on Telegram")
                        engine["wake_event"].set()

                    elif data == "open_topics":
                        api_post("answerCallbackQuery", {"callback_query_id": cb["id"]})
                        send_topics_menu(all_topics, total_q_count)

        except Exception as e:
            add_log(f"[LISTENER ERROR] {e}")
            time.sleep(3)

    engine["listener_started"] = False


def reminder_scheduler_loop(all_data):
    add_log("🚀 QA Reminder Scheduler started!")
    while not engine["stop_event"].is_set():
        item, is_repeat, seen_count, total_count, cycle_num = get_next_question(all_data)
        if not item:
            time.sleep(5)
            continue

        next_delay_mins, length_label = get_dynamic_delay_minutes(item["answer"])
        send_telegram_reminder(
            item=item,
            is_repeat=is_repeat,
            seen_count=seen_count,
            total_count=total_count,
            cycle_num=cycle_num,
            next_delay_mins=next_delay_mins,
            length_label=length_label,
        )

        engine["next_send_timestamp"] = time.time() + (next_delay_mins * 60)
        engine["wake_event"].clear()
        engine["wake_event"].wait(timeout=next_delay_mins * 60)

    engine["running"] = False
    engine["next_send_timestamp"] = None
    add_log("⏹️ QA Reminder Scheduler stopped.")


def start_bot_threads(all_data, all_topics):
    if engine["running"]:
        return

    engine["stop_event"].clear()
    engine["wake_event"].clear()
    engine["running"] = True

    api_post("setMyCommands", {
        "commands": [
            {"command": "topics", "description": "Select/Toggle Q&A Topics"},
            {"command": "next", "description": "Send next Q&A immediately"},
            {"command": "all", "description": "Enable all topics"},
            {"command": "status", "description": "Check current cycle & active topics"},
        ]
    })

    if not engine["listener_started"]:
        engine["listener_started"] = True
        threading.Thread(
            target=telegram_listener, args=(all_data, all_topics), daemon=True
        ).start()

    threading.Thread(
        target=reminder_scheduler_loop, args=(all_data,), daemon=True
    ).start()


def stop_bot_threads():
    engine["stop_event"].set()
    engine["wake_event"].set()
    engine["running"] = False


# ==============================================================================
# STREAMLIT UI
# ==============================================================================
st.title("🧠 QA Recall — Telegram Bot Dashboard")

all_data = load_all_qna(DEFAULT_DATA_FILE)
all_topics = list(dict.fromkeys(item.get("topic", "General") for item in all_data))

# --- SIDEBAR: SETTINGS & UPLOAD ---
with st.sidebar:
    st.header("⚙️ Bot Configuration")
    bot_token_input = st.text_input("Telegram Bot Token", value=engine["config"]["bot_token"], type="password")
    chat_id_input = st.text_input("Telegram Chat ID", value=engine["config"]["chat_id"])

    st.subheader("⏱️ Dynamic Delay (Minutes)")
    col_d1, col_d2, col_d3 = st.columns(3)
    delay_short = col_d1.number_input("Short", min_value=1, value=engine["config"]["delay_short"])
    delay_medium = col_d2.number_input("Med", min_value=1, value=engine["config"]["delay_medium"])
    delay_long = col_d3.number_input("Long", min_value=1, value=engine["config"]["delay_long"])

    repeat_prob = st.slider("Recall Repeat Probability", 0.0, 1.0, engine["config"]["repeat_prob"], 0.05)

    if st.button("💾 Save Settings", use_container_width=True):
        engine["config"].update({
            "bot_token": bot_token_input.strip(),
            "chat_id": chat_id_input.strip(),
            "delay_short": delay_short,
            "delay_medium": delay_medium,
            "delay_long": delay_long,
            "repeat_prob": repeat_prob,
        })
        st.success("Settings updated!")

    st.divider()
    uploaded_file = st.file_uploader("Upload Custom Q&A JSON", type=["json"])
    if uploaded_file is not None:
        try:
            custom_data = json.load(uploaded_file)
            with open(DEFAULT_DATA_FILE, "w", encoding="utf-8") as f:
                json.dump(custom_data, f, ensure_ascii=False, indent=2)
            st.cache_data.clear()
            st.success(f"Loaded {len(custom_data)} questions! Reloading...")
            st.rerun()
        except Exception as e:
            st.error(f"Invalid JSON: {e}")

if not all_data:
    st.error(f"`{DEFAULT_DATA_FILE}` not found or empty. Upload a JSON file in the sidebar to begin.")
    st.stop()

# --- TOP CONTROL BAR ---
ctrl1, ctrl2, ctrl3, ctrl4 = st.columns(4)

with ctrl1:
    if not engine["running"]:
        if st.button("▶️ Start Bot", type="primary", use_container_width=True):
            start_bot_threads(all_data, all_topics)
            st.rerun()
    else:
        if st.button("⏹️ Stop Bot", type="secondary", use_container_width=True):
            stop_bot_threads()
            st.rerun()

with ctrl2:
    if st.button("⏭️ Send Next Q&A Now", use_container_width=True, disabled=not engine["running"]):
        engine["wake_event"].set()
        st.toast("Triggering next Q&A!")

with ctrl3:
    if st.button("📚 Send Topic Menu to Telegram", use_container_width=True):
        send_topics_menu(all_topics, len(all_data))
        st.toast("Sent Topic Menu to Telegram!")

with ctrl4:
    if st.button("🔄 Reset Cycle Progress", use_container_width=True):
        with engine["lock"]:
            engine["seen_ids"] = set()
            engine["cycle_count"] = 1
            engine["topic_index"] = 0
        add_log("🔄 Cycle progress reset to 0.")
        st.rerun()

# --- METRICS ---
with engine["lock"]:
    active_list = get_active_qna(all_data, engine["selected_topics"])
    active_ids = {i["id"] for i in active_list}
    seen_count = len(engine["seen_ids"] & active_ids)
    cycle_num = engine["cycle_count"]
    current_selected = list(engine["selected_topics"])

m1, m2, m3, m4 = st.columns(4)
m1.metric("Bot Status", "🟢 Running" if engine["running"] else "🔴 Stopped")
m2.metric("Current Cycle", f"Cycle {cycle_num}")
m3.metric("Progress", f"{seen_count} / {len(active_list)} Qs")
if engine["running"] and engine["next_send_timestamp"]:
    mins_left = max(0, round((engine["next_send_timestamp"] - time.time()) / 60, 1))
    m4.metric("Next Auto-Send", f"~{mins_left} min")
else:
    m4.metric("Next Auto-Send", "Paused")

st.divider()

# --- MAIN TWO-COLUMN LAYOUT ---
left_col, right_col = st.columns([1, 1.3])

with left_col:
    st.subheader("📂 Active Topics Filter")
    st.caption("Leave empty to include all topics, or pick specific topics (syncs with Telegram `/topics`).")
    chosen_topics = st.multiselect(
        "Select Topics",
        options=all_topics,
        default=current_selected,
        label_visibility="collapsed",
    )
    if chosen_topics != current_selected:
        with engine["lock"]:
            engine["selected_topics"] = chosen_topics
        add_log(f"📂 Topics updated: {chosen_topics if chosen_topics else 'All Topics'}")
        st.rerun()

    st.subheader("📜 Live Activity Logs")
    if st.button("Refresh Logs", key="refresh_logs"):
        st.rerun()
    log_box = "\n".join(engine["logs"]) if engine["logs"] else "No activity yet. Click 'Start Bot'."
    st.text_area("Logs", value=log_box, height=260, disabled=True, label_visibility="collapsed")

with right_col:
    st.subheader("💡 Last Sent Q&A Preview")
    last_item = engine["last_sent"]
    if last_item:
        st.info(f"**Topic:** {last_item.get('topic', 'General')}")
        st.markdown(f"**❓ Question:**\n\n{last_item['question']}")
        with st.expander("Reveal Answer", expanded=True):
            st.write(last_item["answer"])
    else:
        st.write("No question sent in this session yet.")

    st.subheader("🔍 Browse All Questions")
    search_q = st.text_input("Search question or keyword")
    filtered_preview = [
        q for q in active_list
        if not search_q or search_q.lower() in q["question"].lower() or search_q.lower() in q["answer"].lower()
    ]
    st.caption(f"Showing {len(filtered_preview)} matching questions")
    for q in filtered_preview[:15]:
        with st.expander(f"[{q.get('topic', 'General')}] {q['question']}"):
            st.write(q["answer"])