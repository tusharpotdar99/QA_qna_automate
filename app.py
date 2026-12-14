import json
import os
import random
from collections import defaultdict
import streamlit as st

# --- PAGE CONFIG ---
st.set_page_config(
    page_title="QA Recall — Offline Study App",
    page_icon="🧠",
    layout="wide",
    initial_sidebar_state="expanded",
)

DEFAULT_DATA_FILE = "qna_data.json"

# --- CUSTOM CSS FOR CLEAN FONTS & CARD UI ---
st.markdown(
    """
    <style>
    @import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap');

    html, body, [class*="css"] {
        font-family: 'Inter', -apple-system, BlinkMacSystemFont, sans-serif;
    }

    .qna-card {
        background-color: #1e212b;
        border: 1px solid #313647;
        border-radius: 14px;
        padding: 28px 32px;
        margin-top: 12px;
        margin-bottom: 20px;
        box-shadow: 0 6px 20px rgba(0, 0, 0, 0.25);
    }

    .badge-row {
        display: flex;
        flex-wrap: wrap;
        gap: 10px;
        margin-bottom: 18px;
        align-items: center;
    }

    .badge {
        padding: 5px 12px;
        border-radius: 20px;
        font-size: 0.85rem;
        font-weight: 600;
        letter-spacing: 0.3px;
    }

    .badge-topic {
        background-color: #2b3a55;
        color: #7cc4fa;
        border: 1px solid #3d5a80;
    }

    .badge-new {
        background-color: #1b4332;
        color: #74c69d;
        border: 1px solid #2d6a4f;
    }

    .badge-repeat {
        background-color: #4a2c11;
        color: #f4a261;
        border: 1px solid #8a5022;
    }

    .badge-count {
        background-color: #2d2a3e;
        color: #c8b6ff;
        border: 1px solid #4a4466;
    }

    .question-text {
        font-size: 1.42rem;
        font-weight: 600;
        line-height: 1.6;
        color: #f8f9fa;
        margin-top: 8px;
    }

    .answer-box {
        background-color: #161922;
        border-left: 4px solid #4cc9f0;
        border-radius: 8px;
        padding: 20px 24px;
        font-size: 1.12rem;
        line-height: 1.75;
        color: #e2e8f0;
        white-space: pre-wrap;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# --- LOAD DATA ---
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
        if item.get("topic", "General").strip().lower() in selected_lower
    ]
    return filtered if filtered else all_data


# --- SESSION STATE INITIALIZATION ---
def init_session_state():
    defaults = {
        "appear_counts": defaultdict(int),  # Tracks how many times each question ID appeared
        "seen_in_cycle": set(),             # Tracks IDs seen in the current cycle
        "cycle_count": 1,
        "topic_index": 0,
        "current_item": None,
        "current_is_repeat": False,
        "selected_topics": [],
        "repeat_ratio": 0.50,               # Default 50% New / 50% Repeat
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


init_session_state()


# --- SHUFFLE & NEXT QUESTION LOGIC (50% NEW / 50% REPEAT) ---
def pick_next_question(all_data):
    qna_list = get_active_qna(all_data, st.session_state.selected_topics)
    if not qna_list:
        st.session_state.current_item = None
        return

    all_ids = {item["id"] for item in qna_list}
    active_seen = st.session_state.seen_in_cycle & all_ids

    # Start a new cycle once all questions in selected topics have been seen
    if len(active_seen) >= len(all_ids):
        st.session_state.cycle_count += 1
        st.session_state.seen_in_cycle -= all_ids
        active_seen = set()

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
    current_id = st.session_state.current_item["id"] if st.session_state.current_item else None

    # Allow 50% repeat probability once at least 2 questions have been seen
    can_repeat = len(active_seen) >= 2
    want_repeat = can_repeat and (random.random() < st.session_state.repeat_ratio)

    chosen_item = None
    is_repeat = False

    # Round-robin across topics so topics alternate cleanly
    for offset in range(num_topics):
        idx = (st.session_state.topic_index + offset) % num_topics
        candidate_topic = topics_order[idx]

        if want_repeat and seen_by_topic[candidate_topic]:
            # Avoid picking the exact same question twice in a row if other seen options exist
            candidates = [q for q in seen_by_topic[candidate_topic] if q["id"] != current_id]
            if not candidates:
                candidates = seen_by_topic[candidate_topic]
            st.session_state.topic_index = (idx + 1) % num_topics
            chosen_item = random.choice(candidates)
            is_repeat = True
            break

        if unseen_by_topic[candidate_topic]:
            st.session_state.topic_index = (idx + 1) % num_topics
            chosen_item = random.choice(unseen_by_topic[candidate_topic])
            st.session_state.seen_in_cycle.add(chosen_item["id"])
            is_repeat = False
            break

    # Fallback if chosen_item is still None
    if chosen_item is None:
        remaining_unseen = [q for q in qna_list if q["id"] not in active_seen]
        if remaining_unseen:
            chosen_item = random.choice(remaining_unseen)
            st.session_state.seen_in_cycle.add(chosen_item["id"])
            is_repeat = False
        else:
            chosen_item = random.choice(qna_list)
            is_repeat = True

    # Increment total appearance count for this question
    st.session_state.appear_counts[chosen_item["id"]] += 1
    st.session_state.current_item = chosen_item
    st.session_state.current_is_repeat = is_repeat


# ==============================================================================
# LOAD QUESTIONS
# ==============================================================================
all_data = load_all_qna(DEFAULT_DATA_FILE)

# ==============================================================================
# SIDEBAR: TOPICS & CONTROLS
# ==============================================================================
with st.sidebar:
    st.header("📚 Topics Filter")
    if all_data:
        all_topics = list(dict.fromkeys(item.get("topic", "General") for item in all_data))

        st.caption("Select topics to study (leave empty for All Topics):")
        chosen_topics = st.multiselect(
            "Choose Topics",
            options=all_topics,
            default=st.session_state.selected_topics,
            label_visibility="collapsed",
        )

        if chosen_topics != st.session_state.selected_topics:
            st.session_state.selected_topics = chosen_topics
            pick_next_question(all_data)
            st.rerun()

        col_t1, col_t2 = st.columns(2)
        if col_t1.button("🌟 All Topics", use_container_width=True):
            st.session_state.selected_topics = []
            pick_next_question(all_data)
            st.rerun()

        if col_t2.button("🔄 Reset Stats", use_container_width=True):
            st.session_state.appear_counts = defaultdict(int)
            st.session_state.seen_in_cycle = set()
            st.session_state.cycle_count = 1
            st.session_state.topic_index = 0
            st.session_state.current_item = None
            pick_next_question(all_data)
            st.rerun()

    st.divider()
    st.header("⚖️ Shuffle Mix")
    repeat_pct = st.slider(
        "Repeat Questions % (vs New %)",
        min_value=0,
        max_value=100,
        value=int(st.session_state.repeat_ratio * 100),
        step=10,
    )
    st.session_state.repeat_ratio = repeat_pct / 100.0
    st.caption(f"Current Mix: **{100 - repeat_pct}% New** | **{repeat_pct}% Repeat**")

    st.divider()
    st.header("📂 Upload Q&A File")
    uploaded_file = st.file_uploader("Upload Custom JSON", type=["json"])
    if uploaded_file is not None:
        try:
            custom_data = json.load(uploaded_file)
            with open(DEFAULT_DATA_FILE, "w", encoding="utf-8") as f:
                json.dump(custom_data, f, ensure_ascii=False, indent=2)
            st.cache_data.clear()
            st.session_state.appear_counts = defaultdict(int)
            st.session_state.seen_in_cycle = set()
            st.session_state.current_item = None
            st.success(f"Loaded {len(custom_data)} questions!")
            st.rerun()
        except Exception as e:
            st.error(f"Invalid JSON: {e}")


# ==============================================================================
# MAIN SCREEN
# ==============================================================================
st.title("🧠 QA Recall — Offline Study Studio")

if not all_data:
    st.error(f"`{DEFAULT_DATA_FILE}` not found. Please upload your Q&A JSON file from the sidebar.")
    st.stop()

# Automatically load the first question on startup
if st.session_state.current_item is None:
    pick_next_question(all_data)

active_list = get_active_qna(all_data, st.session_state.selected_topics)
active_ids = {item["id"] for item in active_list}
seen_count = len(st.session_state.seen_in_cycle & active_ids)
total_appearances = sum(st.session_state.appear_counts[i] for i in active_ids)

# --- TOP METRICS BAR ---
m1, m2, m3, m4 = st.columns(4)
m1.metric("Current Cycle", f"Cycle {st.session_state.cycle_count}")
m2.metric("Cycle Progress", f"{seen_count} / {len(active_list)} Qs")
m3.metric("Total Qs Practiced", f"{total_appearances}")
m4.metric("Active Topics", f"{len(st.session_state.selected_topics) if st.session_state.selected_topics else 'All'}")

# --- SINGLE QUESTION CARD DISPLAY ---
item = st.session_state.current_item

if item:
    q_id = item["id"]
    appear_count = st.session_state.appear_counts[q_id]
    repeat_times = max(0, appear_count - 1)
    topic_name = item.get("topic", "General")

    status_badge = (
        '<span class="badge badge-repeat">🔁 Repeat Question</span>'
        if st.session_state.current_is_repeat
        else '<span class="badge badge-new">🆕 New Question</span>'
    )

    count_text = (
        f"👁️ Appeared: {appear_count} time (First time)"
        if appear_count == 1
        else f"👁️ Appeared: {appear_count} times (Repeated {repeat_times}x)"
    )

    st.markdown(
        f"""
        <div class="qna-card">
            <div class="badge-row">
                <span class="badge badge-topic">📂 {topic_name}</span>
                {status_badge}
                <span class="badge badge-count">{count_text}</span>
            </div>
            <div class="question-text">❓ {item['question']}</div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    # --- ACTION BUTTONS: REVEAL ANSWER & NEXT QUESTION ---
    btn_col1, btn_col2 = st.columns([1, 2])
    with btn_col1:
        if st.button("⏭️ Next Question", type="primary", use_container_width=True):
            pick_next_question(all_data)
            st.rerun()

    # Answer Expander (resets automatically to collapsed when question changes)
    with st.expander("💡 Reveal Answer", expanded=False):
        st.markdown(f'<div class="answer-box">{item["answer"]}</div>', unsafe_allow_html=True)