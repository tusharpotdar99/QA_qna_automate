import json
import random
import threading
import time
from collections import defaultdict

import requests

# --- CONFIGURATION ---
BOT_TOKEN = "9105379145:AAFZRB6zE6W-yipAcYNdImrvdHJAvxZSKe4"
CHAT_ID = "6424888235"

DATA_FILE = "qna_data.json"

# Repetition & Dynamic Delay Settings
REPEAT_PROBABILITY = 0.5
SHORT_ANSWER_MAX_CHARS = 400
MEDIUM_ANSWER_MAX_CHARS = 1200

DELAY_SHORT_MINS = 1
DELAY_MEDIUM_MINS = 2
DELAY_LONG_MINS = 5

MAX_TELEGRAM_LEN = 3500
BASE_URL = f"https://api.telegram.org/bot{BOT_TOKEN}"

# --- SHARED IN-MEMORY STATE (No disk files) ---
state_lock = threading.Lock()
wake_event = threading.Event()  # /next command sathi timer interrupt karnyasathi

state = {
    "selected_topics": [],  # Empty [] = All Topics active
    "seen_ids": set(),
    "topic_index": 0,
    "cycle_count": 1,
}


def escape_markdown_v2(text):
    special_chars = r"_*[]()~`>#+-=|{}.!"
    for char in special_chars:
        text = text.replace(char, f"\\{char}")
    return text


def load_all_qna(file_path):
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
    length = len(answer_text.strip())
    if length <= SHORT_ANSWER_MAX_CHARS:
        return DELAY_SHORT_MINS, "Short"
    elif length <= MEDIUM_ANSWER_MAX_CHARS:
        return DELAY_MEDIUM_MINS, "Medium"
    else:
        return DELAY_LONG_MINS, "Long"


def get_next_question(all_data):
    """Thread-safe Topic-wise Round-Robin + Full Coverage + Recall Repetition."""
    with state_lock:
        qna_list = get_active_qna(all_data, state["selected_topics"])
        all_ids = {item["id"] for item in qna_list}
        active_seen = state["seen_ids"] & all_ids

        if len(active_seen) >= len(all_ids):
            state["cycle_count"] += 1
            state["seen_ids"] -= all_ids
            active_seen = set()
            print(f"🎉 Cycle {state['cycle_count']} suru zali!")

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
        want_repeat = (len(active_seen) >= 5) and (random.random() < REPEAT_PROBABILITY)

        chosen_item = None
        is_repeat = False

        for offset in range(num_topics):
            idx = (state["topic_index"] + offset) % num_topics
            candidate_topic = topics_order[idx]

            if want_repeat and seen_by_topic[candidate_topic]:
                state["topic_index"] = (idx + 1) % num_topics
                chosen_item = random.choice(seen_by_topic[candidate_topic])
                is_repeat = True
                break

            if unseen_by_topic[candidate_topic]:
                state["topic_index"] = (idx + 1) % num_topics
                chosen_item = random.choice(unseen_by_topic[candidate_topic])
                state["seen_ids"].add(chosen_item["id"])
                is_repeat = False
                break

        if chosen_item is None:
            remaining_unseen = [item for item in qna_list if item["id"] not in active_seen]
            chosen_item = random.choice(remaining_unseen)
            state["seen_ids"].add(chosen_item["id"])
            is_repeat = False

        seen_count = len(state["seen_ids"] & all_ids)
        total_count = len(all_ids)
        cycle_num = state["cycle_count"]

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


def api_post(method, payload):
    try:
        return requests.post(f"{BASE_URL}/{method}", json=payload, timeout=15)
    except Exception as e:
        print(f"[NETWORK ERROR] {e}")
        return None


def send_telegram_reminder(item, is_repeat, seen_count, total_count, cycle_num, next_delay_mins, length_label):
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

    available_len = MAX_TELEGRAM_LEN - len(header) - len(footer) - 60
    safe_raw_chunk_size = max(500, int(available_len * 0.82))
    raw_chunks = split_text_chunks(raw_answer, safe_raw_chunk_size)
    total_parts = len(raw_chunks)

    # send_telegram_reminder
    # madhe | | spoiler for blur answer
    for idx, chunk in enumerate(raw_chunks, start=1):
        a_esc = escape_markdown_v2(chunk)
        part_footer = footer if idx == total_parts else ""

        if total_parts == 1:
            part_label = "💡 *Answer \\(Tap to reveal\\):*\n"
            msg = f"{header}{part_label}{a_esc}{part_footer}"
        elif idx == 1:
            part_label = f"💡 *Answer \\(Part 1/{total_parts} \\- Tap to reveal\\):*\n"
            msg = f"{header}{part_label}{a_esc}{part_footer}"
        else:
            part_label = f"💡 *Answer \\(Part {idx}/{total_parts} \\- Tap to reveal\\):*\n"
            msg = f"{part_label}{a_esc}{part_footer}"

        if len(msg) > 4090:
            overflow = len(msg) - 4085
            a_esc = a_esc[:-overflow].rstrip("\\")
            msg = (
                f"{header}{part_label}{a_esc}{part_footer}"
                if idx == 1
                else f"{part_label}{a_esc}{part_footer}"
            )

        res = api_post("sendMessage", {
            "chat_id": CHAT_ID,
            "text": msg,
            "parse_mode": "MarkdownV2"
        })
        if res and res.status_code == 200:
            print(f"[SENT] [{item['topic']}] {item['question'][:45]}...")
        elif res:
            print(f"[ERROR] {res.text}")

        if total_parts > 1 and idx < total_parts:
            time.sleep(1)


# --- TELEGRAM INTERACTIVE TOPIC MENU & COMMANDS ---
def build_topics_keyboard(all_topics):
    with state_lock:
        selected = set(state["selected_topics"])

    rows = []
    for idx, topic in enumerate(all_topics):
        # Empty selected = All active
        is_on = (not selected) or (topic in selected)
        icon = "✅" if is_on else "⬜"
        rows.append([{"text": f"{icon} {topic}", "callback_data": f"toggle:{idx}"}])

    rows.append([
        {"text": "🌟 Select All", "callback_data": "select_all"},
        {"text": "🧹 Clear All", "callback_data": "clear_all"},
    ])
    rows.append([{"text": "▶️ Send Next Q&A Now", "callback_data": "send_next"}])
    return {"inline_keyboard": rows}


def send_topics_menu(all_topics):
    with state_lock:
        count_txt = "All Topics (242 Qs)" if not state["selected_topics"] else f"{len(state['selected_topics'])} Topic(s) selected"

    api_post("sendMessage", {
        "chat_id": CHAT_ID,
        "text": f"📚 *Select Topics for Q&A Reminders*\nCurrent: _{escape_markdown_v2(count_txt)}_\n\nTap any topic below to toggle ON/OFF:",
        "parse_mode": "MarkdownV2",
        "reply_markup": build_topics_keyboard(all_topics)
    })


def send_status(all_data, all_topics):
    with state_lock:
        active_list = get_active_qna(all_data, state["selected_topics"])
        active_ids = {i["id"] for i in active_list}
        seen_in_active = len(state["seen_ids"] & active_ids)
        sel = list(state["selected_topics"])
        cyc = state["cycle_count"]

    topics_str = ", ".join(sel) if sel else f"All ({len(all_topics)} topics)"
    text = (
        f"📊 *Current Bot Status*\n"
        f"• *Active Topics:* {escape_markdown_v2(topics_str)}\n"
        f"• *Questions Pool:* {len(active_list)}\n"
        f"• *Cycle {cyc} Progress:* {seen_in_active}/{len(active_list)}"
    )
    api_post("sendMessage", {"chat_id": CHAT_ID, "text": text, "parse_mode": "MarkdownV2"})


def telegram_listener(all_data, all_topics):
    """Background thread: Telegram commands (/topics, /all, /next, /status) ani button clicks aikto."""
    offset = None
    while True:
        try:
            params = {"timeout": 20}
            if offset is not None:
                params["offset"] = offset
            res = requests.get(f"{BASE_URL}/getUpdates", params=params, timeout=25)
            if res.status_code != 200:
                time.sleep(2)
                continue

            updates = res.json().get("result", [])
            for upd in updates:
                offset = upd["update_id"] + 1

                # 1. Handle Slash Commands
                if "message" in upd:
                    msg = upd["message"]
                    if str(msg.get("chat", {}).get("id")) != str(CHAT_ID):
                        continue
                    cmd = msg.get("text", "").strip().lower()

                    if cmd in ("/topics", "/start"):
                        send_topics_menu(all_topics)
                    elif cmd == "/all":
                        with state_lock:
                            state["selected_topics"] = []
                        api_post("sendMessage", {"chat_id": CHAT_ID, "text": "🌟 All topics enabled!"})
                    elif cmd == "/next":
                        wake_event.set()
                    elif cmd == "/status":
                        send_status(all_data, all_topics)

                # 2. Handle Inline Button Clicks
                elif "callback_query" in upd:
                    cb = upd["callback_query"]
                    if str(cb.get("message", {}).get("chat", {}).get("id")) != str(CHAT_ID):
                        continue

                    data = cb.get("data", "")
                    msg_id = cb["message"]["message_id"]

                    if data.startswith("toggle:"):
                        t_idx = int(data.split(":")[1])
                        target_topic = all_topics[t_idx]
                        with state_lock:
                            # Jar sadhya 'All' (empty list) asel, tar sagale topics list madhe gheun target kadh
                            if not state["selected_topics"]:
                                state["selected_topics"] = [t for t in all_topics if t != target_topic]
                            elif target_topic in state["selected_topics"]:
                                state["selected_topics"].remove(target_topic)
                            else:
                                state["selected_topics"].append(target_topic)

                        api_post("editMessageReplyMarkup", {
                            "chat_id": CHAT_ID,
                            "message_id": msg_id,
                            "reply_markup": build_topics_keyboard(all_topics)
                        })
                        api_post("answerCallbackQuery", {"callback_query_id": cb["id"], "text": f"Updated: {target_topic}"})

                    elif data == "select_all":
                        with state_lock:
                            state["selected_topics"] = []
                        api_post("editMessageReplyMarkup", {
                            "chat_id": CHAT_ID,
                            "message_id": msg_id,
                            "reply_markup": build_topics_keyboard(all_topics)
                        })
                        api_post("answerCallbackQuery", {"callback_query_id": cb["id"], "text": "All topics selected!"})

                    elif data == "clear_all":
                        with state_lock:
                            # Ek topic fallback thevto mhanje empty crash nahi honar
                            state["selected_topics"] = [all_topics[0]]
                        api_post("editMessageReplyMarkup", {
                            "chat_id": CHAT_ID,
                            "message_id": msg_id,
                            "reply_markup": build_topics_keyboard(all_topics)
                        })
                        api_post("answerCallbackQuery", {"callback_query_id": cb["id"], "text": f"Reset to: {all_topics[0]}"})

                    elif data == "send_next":
                        api_post("answerCallbackQuery", {"callback_query_id": cb["id"], "text": "Sending next Q&A..."})
                        wake_event.set()

        except Exception as e:
            print(f"[LISTENER ERROR] {e}")
            time.sleep(3)


def main():
    all_data = load_all_qna(DATA_FILE)
    all_topics = list(dict.fromkeys(item.get("topic", "General") for item in all_data))

    # Bot command menu Telegram madhe register kar
    api_post("setMyCommands", {
        "commands": [
            {"command": "topics", "description": "Select/Toggle Q&A Topics"},
            {"command": "next", "description": "Send next Q&A immediately"},
            {"command": "all", "description": "Enable all topics"},
            {"command": "status", "description": "Check current cycle & active topics"},
        ]
    })

    # Background listener thread chalu kar
    listener_thread = threading.Thread(target=telegram_listener, args=(all_data, all_topics), daemon=True)
    listener_thread.start()

    print(f"Bot chalu zala! Ekun {len(all_data)} questions | Telegram var /topics pathavun filter set kar.")

    while True:
        item, is_repeat, seen_count, total_count, cycle_num = get_next_question(all_data)
        next_delay_mins, length_label = get_dynamic_delay_minutes(item["answer"])

        send_telegram_reminder(
            item=item,
            is_repeat=is_repeat,
            seen_count=seen_count,
            total_count=total_count,
            cycle_num=cycle_num,
            next_delay_mins=next_delay_mins,
            length_label=length_label
        )

        # Sleep pan /next click kelyavar lagech wake up hoil
        wake_event.clear()
        wake_event.wait(timeout=next_delay_mins * 60)


if __name__ == "__main__":
    main()