import json
from datetime import datetime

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


def money(value: float) -> str:
    return f"\\${value:,.2f}"  # Escaped so Streamlit doesn't render $...$ as LaTeX.


def when(timestamp: str, fmt: str = "%I:%M %p") -> str:
    return datetime.fromisoformat(timestamp).strftime(fmt)


def render_itinerary(itinerary: dict) -> None:
    days, hotel, budget = itinerary["days"], itinerary.get("hotel"), itinerary["budget"]
    events = {e["event"]: e for day in days for e in day["flights"]}
    outbound, inbound = itinerary["flight"]["outbound"], itinerary["flight"]["return_flight"]
    depart, arrive, back = (events["outbound_departure"], events["destination_arrival"],
                            events["return_departure"])

    st.markdown("#### Flights")
    st.markdown(
        f"**Departure:** {outbound['airline']} · {depart['airport']} → {arrive['airport']} · "
        f"{when(depart['time'], '%b %d, %I:%M %p')} → {when(arrive['time'], '%b %d, %I:%M %p')} · "
        f"{outbound['stops']} stop(s)  \n"
        f"**Return:** {inbound['airline']} · {back['airport']} → {back['home_airport']} · "
        f"{when(back['time'], '%b %d, %I:%M %p')} → {when(back['home_arrival'], '%b %d, %I:%M %p')} · "
        f"{inbound['stops']} stop(s)  \n"
        f"Round trip total: {money(budget['flights'])}"
    )

    if hotel:
        st.markdown("#### Hotel")
        details = " · ".join(str(x) for x in (hotel.get("hotel_class"),
                                              hotel.get("overall_rating") and f"{hotel['overall_rating']} rating") if x)
        name = f"[{hotel['name']}]({hotel['link']})" if hotel.get("link") else hotel["name"]
        st.markdown(
            f"**{name}**{' · ' + details if details else ''}  \n"
            f"{money(hotel['price_nightly'])}/night × {itinerary['hotel_nights']} nights = "
            f"{money(budget['hotel'])}"
        )
        if hotel.get("description"):
            with st.expander("Hotel description", expanded=True):
                st.markdown(hotel["description"].replace("$", "\\$"))

    st.markdown("#### Budget")
    cols = st.columns(4)
    for col, (label, key) in zip(cols, [("Flights", "flights"), ("Hotel", "hotel"),
                                        ("Activities", "activities"),
                                        ("Remaining", "remaining_for_incidentals")]):
        col.metric(label, f"${budget[key]:,.0f}")
    st.caption(f"Total budget: {money(budget['total'])} · all costs are for the whole group")

    st.markdown("#### Day by day")
    checked_in = False
    for number, day in enumerate(days, start=1):
        items = []
        if day["hotel_checkout"] and hotel:
            items.append(f"Check out of {hotel['name']}")
        for e in day["flights"]:
            if e["event"] == "outbound_departure":
                items.append(f"Depart {e['airport']} at {when(e['time'])}")
            elif e["event"] == "destination_arrival":
                items.append(f"Arrive {e['airport']} at {when(e['time'])}")
            elif e["event"] == "return_departure":
                items.append(f"Depart {e['airport']} at {when(e['time'])} "
                             f"(lands {e['home_airport']} {when(e['home_arrival'], '%b %d, %I:%M %p')})")
        if day["hotel"] and not checked_in:
            checked_in = True
            items.append(f"Check in to {day['hotel']['name']}")
        for a in day["activities"]:
            option = a["option"]
            items.append(f"**{option['name']}** · {money(a['group_cost']) if a['group_cost'] else 'Free'}"
                         + (f"  \n   {option['summary']}" if option.get("summary") else ""))

        with st.container(border=True):
            st.markdown(f"**Day {number} · {when(day['date'], '%a, %b %d')}**")
            st.markdown("\n".join(f"- {item}" for item in items) or "_Free day_")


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
        itinerary = json.loads(state["final_response"])
    except json.JSONDecodeError:
        st.write(state["final_response"])
    else:
        try:
            render_itinerary(itinerary)
        except (KeyError, TypeError, ValueError) as exc:
            st.warning(f"Couldn't format the itinerary ({exc!r}); showing raw JSON.")
        with st.expander("View raw JSON", expanded=False):
            st.json(itinerary)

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