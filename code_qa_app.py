import html
import json
import os
import random
from collections import defaultdict
import streamlit as st

# --- PAGE CONFIG ---
st.set_page_config(
    page_title="Code QA Recall — Offline Study Studio",
    page_icon="💻",
    layout="wide",
    initial_sidebar_state="expanded",
)

DATA_FILE = "code_qna.json"

# --- CUSTOM CSS ---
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
        padding: 26px 30px;
        margin-top: 10px;
        margin-bottom: 18px;
        box-shadow: 0 6px 20px rgba(0, 0, 0, 0.25);
    }

    .badge-row {
        display: flex;
        flex-wrap: wrap;
        gap: 10px;
        margin-bottom: 16px;
        align-items: center;
    }

    .badge {
        padding: 5px 12px;
        border-radius: 20px;
        font-size: 0.84rem;
        font-weight: 600;
        letter-spacing: 0.3px;
    }

    .badge-stack {
        background-color: #243b53;
        color: #82cfff;
        border: 1px solid #334e68;
    }

    .badge-category {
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

    .badge-bookmark {
        background-color: #4a1d34;
        color: #ff8fab;
        border: 1px solid #802d56;
    }

    .question-text {
        font-size: 1.35rem;
        font-weight: 600;
        line-height: 1.6;
        color: #f8f9fa;
        margin-top: 6px;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# --- HELPERS FOR CODE_QNA.JSON ---
def detect_code_language(category: str, question: str) -> str:
    """Detect syntax highlighting language from Category / Question."""
    cat = category.lower()
    q = question.lower()
    if "python" in cat or "pytest" in q:
        return "python"
    if "typescript" in cat or "playwright ts" in q:
        return "typescript"
    if "javascript" in cat or "playwright js" in q:
        return "javascript"
    if "java" in cat or "selenium java" in q:
        return "java"
    return "java"


def extract_stack(category: str) -> str:
    """Extract top-level tech stack (e.g., 'Java - Basics' -> 'Java')."""
    return category.split("-")[0].strip() if "-" in category else category.strip()


# --- LOAD DATA ---
@st.cache_data
def load_all_qna(file_path: str):
    if not os.path.exists(file_path):
        return []
    with open(file_path, "r", encoding="utf-8") as f:
        raw_data = json.load(f)

    cleaned = []
    for idx, item in enumerate(raw_data):
        question = item.get("Questions", "").strip()
        answer = item.get("Answers", "").strip()
        category = item.get("Category", "General").strip()
        if question and answer:
            cleaned.append(
                {
                    "id": idx,
                    "question": question,
                    "answer": answer,
                    "category": category,
                    "stack": extract_stack(category),
                    "lang": detect_code_language(category, question),
                }
            )
    return cleaned


def get_active_qna(all_data, selected_stacks, selected_categories, search_query, bookmarked_only):
    filtered = all_data

    if selected_stacks:
        stacks_lower = {s.lower() for s in selected_stacks}
        filtered = [item for item in filtered if item["stack"].lower() in stacks_lower]

    if selected_categories:
        cats_lower = {c.lower() for c in selected_categories}
        filtered = [item for item in filtered if item["category"].lower() in cats_lower]

    if bookmarked_only:
        filtered = [item for item in filtered if item["id"] in st.session_state.bookmarked_ids]

    if search_query.strip():
        q_low = search_query.strip().lower()
        filtered = [
            item
            for item in filtered
            if q_low in item["question"].lower() or q_low in item["answer"].lower()
        ]

    return filtered


# --- SESSION STATE INITIALIZATION ---
def init_session_state():
    defaults = {
        "appear_counts": defaultdict(int),
        "seen_in_cycle": set(),
        "bookmarked_ids": set(),
        "cycle_count": 1,
        "topic_index": 0,
        "current_item": None,
        "current_is_repeat": False,
        "selected_stacks": [],
        "selected_categories": [],
        "search_query": "",
        "bookmarked_only": False,
        "repeat_ratio": 0.50,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


init_session_state()


# --- SHUFFLE & NEXT QUESTION LOGIC (ROUND-ROBIN ACROSS CATEGORIES) ---
def pick_next_question(all_data):
    qna_list = get_active_qna(
        all_data,
        st.session_state.selected_stacks,
        st.session_state.selected_categories,
        st.session_state.search_query,
        st.session_state.bookmarked_only,
    )
    if not qna_list:
        st.session_state.current_item = None
        return

    all_ids = {item["id"] for item in qna_list}
    active_seen = st.session_state.seen_in_cycle & all_ids

    # Start a new cycle once all questions in the active filter have been seen
    if len(active_seen) >= len(all_ids):
        st.session_state.cycle_count += 1
        st.session_state.seen_in_cycle -= all_ids
        active_seen = set()

    categories_order = list(dict.fromkeys(item["category"] for item in qna_list))
    unseen_by_cat = defaultdict(list)
    seen_by_cat = defaultdict(list)

    for item in qna_list:
        cat = item["category"]
        if item["id"] in active_seen:
            seen_by_cat[cat].append(item)
        else:
            unseen_by_cat[cat].append(item)

    num_cats = len(categories_order)
    current_id = st.session_state.current_item["id"] if st.session_state.current_item else None

    can_repeat = len(active_seen) >= 2
    want_repeat = can_repeat and (random.random() < st.session_state.repeat_ratio)

    chosen_item = None
    is_repeat = False

    # Round-robin across Categories so topics alternate cleanly
    for offset in range(num_cats):
        idx = (st.session_state.topic_index + offset) % num_cats
        candidate_cat = categories_order[idx]

        if want_repeat and seen_by_cat[candidate_cat]:
            candidates = [q for q in seen_by_cat[candidate_cat] if q["id"] != current_id]
            if not candidates:
                candidates = seen_by_cat[candidate_cat]
            st.session_state.topic_index = (idx + 1) % num_cats
            chosen_item = random.choice(candidates)
            is_repeat = True
            break

        if unseen_by_cat[candidate_cat]:
            st.session_state.topic_index = (idx + 1) % num_cats
            chosen_item = random.choice(unseen_by_cat[candidate_cat])
            st.session_state.seen_in_cycle.add(chosen_item["id"])
            is_repeat = False
            break

    if chosen_item is None:
        remaining_unseen = [q for q in qna_list if q["id"] not in active_seen]
        if remaining_unseen:
            chosen_item = random.choice(remaining_unseen)
            st.session_state.seen_in_cycle.add(chosen_item["id"])
            is_repeat = False
        else:
            chosen_item = random.choice(qna_list)
            is_repeat = True

    st.session_state.appear_counts[chosen_item["id"]] += 1
    st.session_state.current_item = chosen_item
    st.session_state.current_is_repeat = is_repeat


# ==============================================================================
# LOAD QUESTIONS FROM code_qna.json
# ==============================================================================
all_data = load_all_qna(DATA_FILE)

# ==============================================================================
# SIDEBAR: FILTERS & STUDY CONTROLS
# ==============================================================================
with st.sidebar:
    st.header("🎯 Study Filters")

    if all_data:
        all_stacks = list(dict.fromkeys(item["stack"] for item in all_data))
        chosen_stacks = st.multiselect(
            "Tech Stack",
            options=all_stacks,
            default=st.session_state.selected_stacks,
            placeholder="All Stacks (Java, Python, Playwright...)",
        )

        # Narrow available subcategories dynamically based on selected stacks
        available_cats = list(
            dict.fromkeys(
                item["category"]
                for item in all_data
                if not chosen_stacks or item["stack"] in chosen_stacks
            )
        )
        valid_default_cats = [c for c in st.session_state.selected_categories if c in available_cats]

        chosen_categories = st.multiselect(
            "Category",
            options=available_cats,
            default=valid_default_cats,
            placeholder="All Categories",
        )

        search_input = st.text_input(
            "🔍 Keyword Search",
            value=st.session_state.search_query,
            placeholder="e.g. HashMap, fixture, async, LRU...",
        )

        bookmark_filter = st.toggle(
            f"⭐ Bookmarked Only ({len(st.session_state.bookmarked_ids)})",
            value=st.session_state.bookmarked_only,
        )

        filters_changed = (
            chosen_stacks != st.session_state.selected_stacks
            or chosen_categories != st.session_state.selected_categories
            or search_input != st.session_state.search_query
            or bookmark_filter != st.session_state.bookmarked_only
        )

        if filters_changed:
            st.session_state.selected_stacks = chosen_stacks
            st.session_state.selected_categories = chosen_categories
            st.session_state.search_query = search_input
            st.session_state.bookmarked_only = bookmark_filter
            pick_next_question(all_data)
            st.rerun()

        col_b1, col_b2 = st.columns(2)
        if col_b1.button("🌟 Clear Filters", use_container_width=True):
            st.session_state.selected_stacks = []
            st.session_state.selected_categories = []
            st.session_state.search_query = ""
            st.session_state.bookmarked_only = False
            pick_next_question(all_data)
            st.rerun()

        if col_b2.button("🔄 Reset Stats", use_container_width=True):
            st.session_state.appear_counts = defaultdict(int)
            st.session_state.seen_in_cycle = set()
            st.session_state.cycle_count = 1
            st.session_state.topic_index = 0
            st.session_state.current_item = None
            pick_next_question(all_data)
            st.rerun()

    st.divider()
    st.header("⚖️ Recall Mix")
    repeat_pct = st.slider(
        "Repeat Questions % (vs New %)",
        min_value=0,
        max_value=100,
        value=int(st.session_state.repeat_ratio * 100),
        step=10,
    )
    st.session_state.repeat_ratio = repeat_pct / 100.0
    st.caption(f"Mix: **{100 - repeat_pct}% New** | **{repeat_pct}% Repeat**")


# ==============================================================================
# MAIN SCREEN
# ==============================================================================
st.title("💻 Code QA Recall — Offline Study Studio")

if not all_data:
    st.error(f"`{DATA_FILE}` was not found in the project folder. Place `{DATA_FILE}` alongside `app.py` and refresh.")
    st.stop()

active_list = get_active_qna(
    all_data,
    st.session_state.selected_stacks,
    st.session_state.selected_categories,
    st.session_state.search_query,
    st.session_state.bookmarked_only,
)

if not active_list:
    st.warning("No questions match your current filter/search criteria. Click **Clear Filters** in the sidebar.")
    st.stop()

if st.session_state.current_item is None or st.session_state.current_item["id"] not in {i["id"] for i in active_list}:
    pick_next_question(all_data)

active_ids = {item["id"] for item in active_list}
seen_count = len(st.session_state.seen_in_cycle & active_ids)
total_appearances = sum(st.session_state.appear_counts[i] for i in active_ids)

# --- TOP METRICS BAR ---
m1, m2, m3, m4 = st.columns(4)
m1.metric("Current Cycle", f"Cycle {st.session_state.cycle_count}")
m2.metric("Cycle Progress", f"{seen_count} / {len(active_list)} Qs")
m3.metric("Total Practiced", f"{total_appearances}")
m4.metric("Bookmarked", f"{len(st.session_state.bookmarked_ids)} Qs")

# --- QUESTION CARD ---
item = st.session_state.current_item

if item:
    q_id = item["id"]
    appear_count = st.session_state.appear_counts[q_id]
    repeat_times = max(0, appear_count - 1)
    is_bookmarked = q_id in st.session_state.bookmarked_ids

    status_badge = (
        '<span class="badge badge-repeat">🔁 Repeat Question</span>'
        if st.session_state.current_is_repeat
        else '<span class="badge badge-new">🆕 New Question</span>'
    )

    count_text = (
        "👁️ Appeared: 1 time (First time)"
        if appear_count == 1
        else f"👁️ Appeared: {appear_count} times (Repeated {repeat_times}x)"
    )

    bookmark_badge = '<span class="badge badge-bookmark">⭐ Bookmarked</span>' if is_bookmarked else ""
    safe_question = html.escape(item["question"])

    st.markdown(
        f'<div class="qna-card">'
        f'<div class="badge-row">'
        f'<span class="badge badge-stack">🧩 {html.escape(item["stack"])}</span>'
        f'<span class="badge badge-category">📂 {html.escape(item["category"])}</span>'
        f'{status_badge}'
        f'<span class="badge badge-count">{count_text}</span>'
        f'{bookmark_badge}'
        f'</div>'
        f'<div class="question-text">❓ {safe_question}</div>'
        f'</div>',
        unsafe_allow_html=True,
    )

    # --- ACTION BUTTONS ---
    btn_col1, btn_col2, _ = st.columns([1.2, 1.2, 2.6])
    with btn_col1:
        if st.button("⏭️ Next Question", type="primary", use_container_width=True):
            pick_next_question(all_data)
            st.rerun()

    with btn_col2:
        bm_label = "★ Remove Bookmark" if is_bookmarked else "☆ Bookmark Question"
        if st.button(bm_label, use_container_width=True):
            if is_bookmarked:
                st.session_state.bookmarked_ids.discard(q_id)
            else:
                st.session_state.bookmarked_ids.add(q_id)
            st.rerun()

    # --- SYNTAX-HIGHLIGHTED CODE ANSWER ---
    with st.expander(f"💡 Reveal Solution ({item['lang'].upper()})", expanded=False):
        st.code(item["answer"], language=item["lang"], line_numbers=True)