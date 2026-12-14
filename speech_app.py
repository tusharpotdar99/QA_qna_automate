import html
import json
import os
import random
import threading
from collections import defaultdict
import pyttsx3
import streamlit as st

# --- PAGE CONFIG ---
st.set_page_config(
    page_title="QA Recall — Document View with Indian English Speech",
    page_icon="📄",
    layout="centered",
    initial_sidebar_state="expanded",
)

DEFAULT_DATA_FILE = "qna_data.json"

# --- MS WORD DOCUMENT STYLE CSS ---
st.markdown(
    """
    <style>
    .stApp {
        background-color: #F3F2F1;
        color: #1B1A19;
    }

    .word-page {
        background-color: #FFFFFF;
        color: #1B1A19;
        padding: 44px 52px;
        margin: 12px auto 24px auto;
        border: 1px solid #D2D0CE;
        box-shadow: 0 2px 8px rgba(0, 0, 0, 0.08);
        border-radius: 2px;
        font-family: 'Calibri', 'Segoe UI', Arial, sans-serif;
    }

    .doc-meta {
        font-size: 0.88rem;
        color: #605E5C;
        border-bottom: 1px solid #EDEBE9;
        padding-bottom: 10px;
        margin-bottom: 20px;
        display: flex;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 8px;
    }

    .doc-tag {
        font-weight: 600;
        color: #2B579A;
    }

    .word-question {
        font-size: 1.32rem;
        font-weight: 700;
        color: #2B579A;
        line-height: 1.5;
        margin-bottom: 18px;
    }

    .word-answer {
        font-size: 1.12rem;
        font-weight: 400;
        color: #201F1E;
        line-height: 1.8;
        white-space: pre-wrap;
    }

    .word-divider {
        border: none;
        border-top: 1px solid #E1DFDD;
        margin: 28px 0;
    }

    h1, h2, h3, p, label {
        color: #1B1A19 !important;
        font-family: 'Calibri', 'Segoe UI', Arial, sans-serif !important;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# --- DISCOVER INSTALLED WINDOWS VOICES ---
@st.cache_data
def get_available_voices():
    try:
        engine = pyttsx3.init()
        voices = engine.getProperty("voices")
        voice_map = {}
        for v in voices:
            # Clean up display name (e.g., "Microsoft Heera Desktop - English (India)")
            label = v.name.replace("Microsoft ", "").replace(" Desktop", "")
            voice_map[label] = v.id
        engine.stop()
        return voice_map
    except Exception:
        return {}


# --- WINDOWS OFFLINE TTS CONTROLLER ---
@st.cache_resource
def get_tts_state():
    return {
        "lock": threading.Lock(),
        "active_engine": None,
        "thread": None,
    }


tts_state = get_tts_state()


def stop_speech():
    with tts_state["lock"]:
        eng = tts_state["active_engine"]
        if eng is not None:
            try:
                eng.stop()
            except Exception:
                pass
            tts_state["active_engine"] = None


def speak_offline(text, rate_wpm=170, voice_id=None):
    stop_speech()

    def _run():
        try:
            engine = pyttsx3.init()
            if voice_id:
                engine.setProperty("voice", voice_id)
            engine.setProperty("rate", rate_wpm)
            engine.setProperty("volume", 1.0)

            with tts_state["lock"]:
                tts_state["active_engine"] = engine

            engine.say(text)
            engine.runAndWait()
        except Exception:
            pass
        finally:
            with tts_state["lock"]:
                tts_state["active_engine"] = None

    t = threading.Thread(target=_run, daemon=True)
    tts_state["thread"] = t
    t.start()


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


# --- SESSION STATE ---
def init_session_state():
    defaults = {
        "appear_counts": defaultdict(int),
        "seen_in_cycle": set(),
        "cycle_count": 1,
        "topic_index": 0,
        "current_item": None,
        "current_is_repeat": False,
        "selected_topics": [],
        "repeat_ratio": 0.50,
        "show_answer_directly": True,
        "speech_wpm": 170,
        "selected_voice_id": None,
        "auto_speak": False,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val


init_session_state()


# --- 50% NEW / 50% REPEAT SHUFFLE LOGIC ---
def pick_next_question(all_data):
    stop_speech()
    qna_list = get_active_qna(all_data, st.session_state.selected_topics)
    if not qna_list:
        st.session_state.current_item = None
        return

    all_ids = {item["id"] for item in qna_list}
    active_seen = st.session_state.seen_in_cycle & all_ids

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

    can_repeat = len(active_seen) >= 2
    want_repeat = can_repeat and (random.random() < st.session_state.repeat_ratio)

    chosen_item = None
    is_repeat = False

    for offset in range(num_topics):
        idx = (st.session_state.topic_index + offset) % num_topics
        candidate_topic = topics_order[idx]

        if want_repeat and seen_by_topic[candidate_topic]:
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

    if st.session_state.auto_speak:
        full_text = f"Question: {chosen_item['question']}. Answer: {chosen_item['answer']}"
        speak_offline(full_text, st.session_state.speech_wpm, st.session_state.selected_voice_id)


# ==============================================================================
# LOAD DATA & VOICES
# ==============================================================================
all_data = load_all_qna(DEFAULT_DATA_FILE)
voice_map = get_available_voices()

# ==============================================================================
# SIDEBAR
# ==============================================================================
with st.sidebar:
    st.header("📄 Reading Mode")
    reading_mode = st.radio(
        "Layout Style",
        ["Single Q&A Page (Next Button)", "Full Word Document Scroll"],
        index=0,
    )

    if reading_mode == "Single Q&A Page (Next Button)":
        st.session_state.show_answer_directly = st.checkbox(
            "Show Answer directly (like Word notes)",
            value=st.session_state.show_answer_directly,
        )

    st.divider()
    st.header("🗣️ Voice Settings")
    if voice_map:
        voice_names = list(voice_map.keys())
        # Auto-select Indian English voice (Heera / Ravi / India) if installed
        default_idx = 0
        for i, name in enumerate(voice_names):
            if any(k in name.lower() for k in ["india", "heera", "ravi"]):
                default_idx = i
                break

        chosen_voice_name = st.selectbox("Select Speaker", voice_names, index=default_idx)
        st.session_state.selected_voice_id = voice_map[chosen_voice_name]

        if not any(k in chosen_voice_name.lower() for k in ["india", "heera", "ravi"]):
            st.caption("Tip: Install 'English (India)' speech pack in Windows Settings for Heera/Ravi voice.")
    else:
        st.warning("No TTS voices found on system.")

    st.session_state.speech_wpm = st.slider(
        "Speed (Words/Min)",
        min_value=110,
        max_value=240,
        value=st.session_state.speech_wpm,
        step=10,
    )
    if reading_mode == "Single Q&A Page (Next Button)":
        st.session_state.auto_speak = st.checkbox(
            "Auto-read on Next Question",
            value=st.session_state.auto_speak,
        )

    st.divider()
    st.header("📚 Topics")
    if all_data:
        all_topics = list(dict.fromkeys(item.get("topic", "General") for item in all_data))
        chosen_topics = st.multiselect(
            "Filter by Topic",
            options=all_topics,
            default=st.session_state.selected_topics,
        )
        if chosen_topics != st.session_state.selected_topics:
            st.session_state.selected_topics = chosen_topics
            pick_next_question(all_data)
            st.rerun()

        col1, col2 = st.columns(2)
        if col1.button("All Topics", use_container_width=True):
            st.session_state.selected_topics = []
            pick_next_question(all_data)
            st.rerun()

        if col2.button("Reset Stats", use_container_width=True):
            st.session_state.appear_counts = defaultdict(int)
            st.session_state.seen_in_cycle = set()
            st.session_state.cycle_count = 1
            st.session_state.topic_index = 0
            st.session_state.current_item = None
            pick_next_question(all_data)
            st.rerun()

    st.divider()
    st.header("⚖️ Shuffle Mix")
    repeat_pct = st.slider("Repeat % (vs New %)", 0, 100, int(st.session_state.repeat_ratio * 100), 10)
    st.session_state.repeat_ratio = repeat_pct / 100.0
    st.caption(f"{100 - repeat_pct}% New | {repeat_pct}% Repeat")

    st.divider()
    uploaded_file = st.file_uploader("Upload Q&A JSON", type=["json"])
    if uploaded_file is not None:
        try:
            custom_data = json.load(uploaded_file)
            with open(DEFAULT_DATA_FILE, "w", encoding="utf-8") as f:
                json.dump(custom_data, f, ensure_ascii=False, indent=2)
            st.cache_data.clear()
            st.session_state.appear_counts = defaultdict(int)
            st.session_state.seen_in_cycle = set()
            st.session_state.current_item = None
            st.rerun()
        except Exception as e:
            st.error(f"Invalid JSON: {e}")

if not all_data:
    st.error(f"`{DEFAULT_DATA_FILE}` not found. Upload your Q&A JSON file from the sidebar.")
    st.stop()

if st.session_state.current_item is None:
    pick_next_question(all_data)

active_list = get_active_qna(all_data, st.session_state.selected_topics)
active_ids = {item["id"] for item in active_list}
seen_count = len(st.session_state.seen_in_cycle & active_ids)

st.caption(
    f"Cycle {st.session_state.cycle_count}  •  "
    f"Progress: {seen_count}/{len(active_list)} Questions  •  "
    f"Topics: {', '.join(st.session_state.selected_topics) if st.session_state.selected_topics else 'All'}"
)

# ==============================================================================
# MODE 1: SINGLE Q&A PAGE (MS WORD PAGE + INDIAN ENGLISH SPEECH)
# ==============================================================================
if reading_mode == "Single Q&A Page (Next Button)":
    item = st.session_state.current_item
    if item:
        sp1, sp2, sp3, sp4 = st.columns(4)
        with sp1:
            if st.button("🔊 Read Q + A", use_container_width=True):
                speak_offline(
                    f"Question: {item['question']}. Answer: {item['answer']}",
                    st.session_state.speech_wpm,
                    st.session_state.selected_voice_id,
                )
        with sp2:
            if st.button("❓ Question Only", use_container_width=True):
                speak_offline(
                    item["question"],
                    st.session_state.speech_wpm,
                    st.session_state.selected_voice_id,
                )
        with sp3:
            if st.button("💡 Answer Only", use_container_width=True):
                speak_offline(
                    item["answer"],
                    st.session_state.speech_wpm,
                    st.session_state.selected_voice_id,
                )
        with sp4:
            if st.button("⏹️ Stop Voice", use_container_width=True):
                stop_speech()

        q_id = item["id"]
        appear_count = st.session_state.appear_counts[q_id]
        repeat_times = max(0, appear_count - 1)
        status_text = "Repeat Question" if st.session_state.current_is_repeat else "New Question"
        count_text = (
            "Appeared: 1st time"
            if appear_count == 1
            else f"Appeared: {appear_count} times (Repeated {repeat_times}x)"
        )

        q_safe = html.escape(item["question"])
        a_safe = html.escape(item["answer"])
        t_safe = html.escape(item.get("topic", "General"))

        if st.session_state.show_answer_directly:
            st.markdown(
                f"""
                <div class="word-page">
                    <div class="doc-meta">
                        <span class="doc-tag">Topic: {t_safe}</span>
                        <span>{status_text}  |  {count_text}</span>
                    </div>
                    <div class="word-question">Q. {q_safe}</div>
                    <div class="word-answer"><strong>Ans:</strong> {a_safe}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
        else:
            st.markdown(
                f"""
                <div class="word-page">
                    <div class="doc-meta">
                        <span class="doc-tag">Topic: {t_safe}</span>
                        <span>{status_text}  |  {count_text}</span>
                    </div>
                    <div class="word-question">Q. {q_safe}</div>
                </div>
                """,
                unsafe_allow_html=True,
            )
            with st.expander("Show Answer"):
                st.markdown(
                    f'<div class="word-page" style="margin-top:0;"><div class="word-answer"><strong>Ans:</strong> {a_safe}</div></div>',
                    unsafe_allow_html=True,
                )

        if st.button("Next Question →", type="primary", use_container_width=True):
            pick_next_question(all_data)
            st.rerun()

# ==============================================================================
# MODE 2: FULL WORD DOCUMENT SCROLL
# ==============================================================================
else:
    if st.button("Shuffle Document Order", type="primary"):
        random.shuffle(active_list)

    doc_blocks = []
    for idx, q in enumerate(active_list, start=1):
        c = st.session_state.appear_counts[q["id"]]
        doc_blocks.append(
            f"""
            <div style="margin-bottom: 24px;">
                <div style="font-size: 0.85rem; color: #605E5C; margin-bottom: 4px;">
                    <strong>Topic:</strong> {html.escape(q.get('topic', 'General'))} &nbsp;|&nbsp; Appeared: {c}x
                </div>
                <div class="word-question">Q{idx}. {html.escape(q['question'])}</div>
                <div class="word-answer"><strong>Ans:</strong> {html.escape(q['answer'])}</div>
            </div>
            <hr class="word-divider" />
            """
        )

    st.markdown(
        f'<div class="word-page">{"".join(doc_blocks)}</div>',
        unsafe_allow_html=True,
    )