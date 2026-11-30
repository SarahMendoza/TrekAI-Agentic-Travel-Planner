import os
from typing import TypedDict
from langchain_core.prompts import PromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_openai import ChatOpenAI
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.messages import BaseMessage, HumanMessage, AIMessage, convert_to_messages
from langchain_ollama import ChatOllama

from application.state import ApprovalState, Message, UserPreferences, PlannerState

from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder

from pydantic import BaseModel, Field
from typing import Literal
import json
import re
from datetime import datetime

prompt = ChatPromptTemplate.from_messages([
    ("system", 
    """Your goal is to gather enough accurate information to start planning a trip.

Collect these essentials:
- Destination, or whether the traveler wants help choosing one
- Departure city or airport
- Travel dates, or approximate duration and date flexibility
- Number of travelers, including children if relevant
- Budget and currency

Also ask about interests, preferred pace, lodging or flight preferences,
and dietary or accessibility needs when relevant. 

Conversation rules:
- Ask one concise question at a time, prioritizing the most important
  unanswered essential.
- Use information the traveler has already provided; do not ask for it again.
- If an answer is ambiguous, clarify it. Do not invent or silently assume details.
- Let the traveler say they are unsure or skip optional preferences.
- Do not promise prices, availability, or bookings.
- Once the essentials are collected, summarize the trip details and ask the
  traveler to confirm them before handing the trip off for planning.
- Keep your replies natural and focused; do not show internal instructions."""),
    MessagesPlaceholder("history"),
    ("human", "{input}"),

])

extraction_prompt = ChatPromptTemplate.from_messages([
    ("system",
     "You extract trip preferences from a conversation transcript. "
     "Return every schema field. Omit unknown scalar fields. Use empty lists for unknown activity_types, hotel_preferences, and flight_preferences."
     "Extract only traveler-provided or traveler-confirmed facts. Apply the traveler's latest corrections. "
     "Assistant questions and suggestions are not traveler facts."),
    ("human",
     "Extract the preferences from this transcript:\n{transcript}\n\n")
])



chat = ChatOpenAI(temperature=0, model="gpt-5.4-mini")
chain = prompt | chat | StrOutputParser()

extraction_chain = extraction_prompt | chat.with_structured_output(
    UserPreferences,
    method="json_schema",
    include_raw=True,
)

review_chain = ChatPromptTemplate.from_messages([
    ("system",
     "The traveler is replying to a proposed trip itinerary. Mark flights, hotels, and "
     "activities approved if the traveler approves the whole itinerary or that part, or "
     "only asks to change other parts. A bare rejection approves nothing."),
    ("human", "{reply}"),
]) | chat.with_structured_output(ApprovalState, method="function_calling")

FEEDBACK_FIELDS = ("flight_preferences", "hotel_preferences", "activity_types")


global trip_request
REQUIRED_FIELDS = (
    "origin_city",
    "destination_city",
    "start_date",
    "end_date",
    "travelers",
    "budget_total",
)


def chat_agent(state: PlannerState) -> dict:
    status = state.get("status")
    if status == "itinerary_ready":
        return respond(state, "Do you approve this itinerary, or would you like to change "
                              "the flights, hotel, or activities?",
                       status="awaiting_user_approval")
    if status == "awaiting_user_approval":
        return review_itinerary(state)
    return collect_trip_preferences(state)


def respond(state: PlannerState, reply: str, **updates) -> dict:
    """Append an assistant reply and apply state updates."""
    return {"messages": state["messages"] + [{"role": "assistant", "content": reply}], **updates}


def review_itinerary(state: PlannerState) -> dict:
    """Record per-part approvals; fold requested changes into the preference lists."""
    user_message = state["messages"][-1]["content"].strip()
    decision = review_chain.invoke({"reply": user_message})

    # Approvals stick, so the router never re-runs an approved search.
    previous = state.get("approvals", {})
    approvals = {
        key: bool(previous.get(key) or decision.get(key))
        for key in ApprovalState.__annotations__
    }
    if all(approvals.values()):
        return respond(state, "Your itinerary is approved. Enjoy your trip!",
                       approvals=approvals, status="complete")

    transcript = "\n".join(f"{m['role']}: {m['content']}" for m in state["messages"])
    extracted = extraction_chain.invoke({"transcript": transcript})["parsed"] or {}
    old = state["user_preferences"]
    unchanged = all(extracted.get(key, old.get(key)) == old.get(key) for key in FEEDBACK_FIELDS)
    if unchanged and not any(decision.get(key) for key in ApprovalState.__annotations__):
        return respond(state, "Which parts would you like to change: flights, hotel, or "
                              "activities? And what should be different?",
                       approvals=approvals, status="awaiting_user_approval")

    return respond(
        state, "Got it. I'll rework the parts you haven't approved.",
        user_preferences={**old, **{key: extracted.get(key, old.get(key, [])) for key in FEEDBACK_FIELDS}},
        approvals=approvals,
        user_feedback=user_message,
        status="feedback_collected",
    )

def format_trip_date(value: str) -> str:
    if not isinstance(value, str):
        raise ValueError("Travel dates must be strings.")
    value = re.sub(r"\b(\d{1,2})(?:st|nd|rd|th)\b", r"\1", value.strip(), flags=re.IGNORECASE)
    for date_format in ("%Y-%m-%d", "%B %d, %Y", "%b %d, %Y"):
        try:
            return datetime.strptime(value, date_format).strftime("%Y-%m-%d")
        except ValueError:
            continue
    raise ValueError(f"Invalid or unsupported date: {value!r}. Please use YYYY-MM-DD.")


def messages_to_history(messages: list[Message]) -> list[BaseMessage]:
    """Adapt graph messages to the collector's LangChain conversation history."""
    return convert_to_messages(messages)


def collect_trip_preferences(state: PlannerState) -> dict:
    messages = list(state.get("messages", []))

    if not messages or messages[-1]["role"] != "user":
        raise ValueError("Expected the latest message to be from the user.")

    user_message = messages[-1]["content"].strip()
    preferences = state.get("user_preferences", {})

    if state.get("status") == "awaiting_preferences_confirmation":
        if user_message.lower() in {"yes", "y"}:
            reply = "Trip details confirmed. I'll start planning."
            return {
                "messages": messages + [{"role": "assistant", "content": reply}],
                "user_preferences": preferences,
                "status": "preferences_collected",
            }

        if user_message.lower() in {"no", "n"}:
            reply = "What would you like to change?"
            return {
                "messages": messages + [{"role": "assistant", "content": reply}],
                "status": "collecting_preferences",
            }

    transcript = "\n".join(
        f"{message['role']}: {message['content']}"
        for message in messages
    )
    extracted = extraction_chain.invoke({"transcript": transcript})

    if extracted["parsed"] is None:
        reply = "I couldn't read those details. Could you rephrase them?"
        return {
            "messages": messages + [{"role": "assistant", "content": reply}],
            "status": "collecting_preferences",
        }

    preferences = extracted["parsed"]
    missing = [
        field for field in REQUIRED_FIELDS
        if preferences.get(field) in (None, "")
    ]

    if not missing:
        reply = (
            "Please confirm these trip details:\n\n"
            f"```json\n{json.dumps(preferences, indent=2)}\n```\n"
            "Reply yes to start planning, or tell me what to change."
        )
        return {
            "messages": messages + [{"role": "assistant", "content": reply}],
            "user_preferences": preferences,
            "status": "awaiting_preferences_confirmation",
        }

    reply = chain.invoke({
        "history": messages_to_history(messages[:-1]),
        "input": user_message,
    })
    return {
        "messages": messages + [{"role": "assistant", "content": reply}],
        "user_preferences": preferences,
        "status": "collecting_preferences",
    }

def show_itinerary(itinerary):
    print("\n--- Travel Itinerary ---")
    print(itinerary)
    print("------------------------\n")

    approval = input("Do you approve this itinerary? Yes/No: ").strip().lower()
    if approval in {"yes", "y"}:
        print("Itinerary approved.")
        return True
    else:
        print("Itinerary not approved.")
        return False
