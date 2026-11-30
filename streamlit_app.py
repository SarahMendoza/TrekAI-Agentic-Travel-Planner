import json

import streamlit as st

from application.main import graph
from application.state import PlannerState


def new_trip_state() -> PlannerState:
    return {
        "messages": [],
        "user_preferences": {},
        "approvals": {},
        "user_feedback": "",
        "status": "collecting_preferences",
        "pending_research": [],
    }


def is_itinerary(content: str) -> bool:
    try:
        return "days" in json.loads(content)
    except (json.JSONDecodeError, TypeError):
        return False


st.set_page_config(page_title="TrekAI", page_icon="C:\\Users\\zions\\OneDrive\\Desktop\\TrekAI\\TrekAI-Agentic-Travel-Planner\\avatars\\assistant.png")
st.title("TrekAI")
st.image("C:\\Users\\zions\\OneDrive\\Desktop\\TrekAI\\TrekAI-Agentic-Travel-Planner\\avatars\\assistant.png", width=40)
st.caption("Plan a trip through conversation.")

if "planner_state" not in st.session_state:
    st.session_state.planner_state = new_trip_state()

if st.button("Start a new trip"):
    st.session_state.planner_state = new_trip_state()

state = st.session_state.planner_state
AVATARS = {"user": "C:\\Users\\zions\\OneDrive\\Desktop\\TrekAI\\TrekAI-Agentic-Travel-Planner\\avatars\\user.png", "assistant": "C:\\Users\\zions\\OneDrive\\Desktop\\TrekAI\\TrekAI-Agentic-Travel-Planner\\avatars\\assistant.png"}

# Display the conversation once.
for message in state.get("messages", []):
    if message["role"] not in {"user", "assistant"}:
        continue

    # Show only the latest itinerary, in the section below.
    if message["role"] == "assistant" and is_itinerary(message["content"]):
        continue

    with st.chat_message(message["role"], avatar=AVATARS.get(message["role"])):
        st.markdown(message["content"])

st.caption(f"Status: {state.get('status', 'unknown').replace('_', ' ')}")

if state.get("itinerary_markdown"):
    st.subheader("Your itinerary")
    st.markdown(state["itinerary_markdown"])
elif state.get("final_response"):
    st.subheader("Your itinerary")
    try:
        st.json(json.loads(state["final_response"]))
    except json.JSONDecodeError:
        st.write(state["final_response"])

# This is the only chat input and the only place the graph runs.
if prompt := st.chat_input("Where would you like to go?"):
    input_state: PlannerState = {
        **state,
        "messages": state.get("messages", [])
        + [{"role": "user", "content": prompt}],
    }

    with st.status("TrekAI is working...", expanded=True) as progress:
        try:
            result = None

            for event in graph.stream(
                input_state,
                stream_mode=["updates", "values"],
                version="v2",
            ):
                if event["type"] == "updates":
                    for node_name in event["data"]:
                        progress.write(f"Finished: {node_name}")
                elif event["type"] == "values":
                    result = event["data"]

            if result is None:
                raise RuntimeError("The graph returned no state.")

            st.session_state.planner_state = result
            progress.update(label="Done", state="complete")

        except Exception as exc:
            progress.update(label="Graph stopped with an error", state="error")
            st.exception(exc)
            st.stop()

    st.rerun()