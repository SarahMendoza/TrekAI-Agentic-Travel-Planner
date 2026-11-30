import math
import re
from typing import NotRequired

from langchain.tools import tool
from langchain_ollama import ChatOllama
from application.state import FlightOption, PlannerState, ReturnFlightOption, RoundTripFlightOption
from langchain_core.prompts import ChatPromptTemplate
import os
from dotenv import load_dotenv
import serpapi


import json
import os
from urllib.parse import urlencode, urlsplit, urlunsplit
from urllib.request import Request, urlopen

from langchain.agents import AgentState, create_agent
from langchain.tools import ToolRuntime, tool
from langchain_core.messages import HumanMessage, ToolMessage
from langchain_openai import ChatOpenAI
from langgraph.types import Command
from pydantic import BaseModel, Field

from application.state import UserPreferences, PlannerState
load_dotenv()  

flight_api_key = os.getenv("SERPAPI_API_KEY")

class FlightState(AgentState):
    user_preferences: UserPreferences
    round_trip_flights: list[RoundTripFlightOption]

class FlightParams(BaseModel):
    destination: str
    departure_city: str
    start_date: str
    end_date: str
    num_travelers: int = Field(ge=1)


chat = ChatOpenAI(temperature=0, model="gpt-5.4-mini")

from datetime import datetime

def format_date(value: str | None) -> str:
    if not value:
        raise ValueError("A date is required for round-trip searches.")
    
    cleaned = re.sub(
        r"\b(\d{1,2})(?:st|nd|rd|th)\b",
        r"\1",
        value.strip(),
        flags=re.IGNORECASE,
    )


    for date_format in ("%Y-%m-%d", "%B %d, %Y"):
        try:
            return datetime.strptime(cleaned, date_format).strftime(
                "%Y-%m-%d"
            )
        except ValueError:
            continue

    raise ValueError(f"Unsupported date format: {value!r}")


class AirportCodes(BaseModel):
    destination: str
    departure_city: str


preference_prompt = ChatPromptTemplate.from_messages([
    ("system",
     "Convert origin_city and destination_city to their respective IATA airport codes. "),
    ("human", "{user_preferences}"),
])

preference_chain = preference_prompt | chat.with_structured_output(
    AirportCodes,
    method="json_schema",
)

def convert_preferences_to_flight_params(
    user_preferences: UserPreferences,
) -> FlightParams:
    start_date = format_date(user_preferences.get("start_date"))
    end_date = format_date(user_preferences.get("end_date"))

    if end_date < start_date:
        raise ValueError("Return date cannot precede departure date.")

    airports = preference_chain.invoke({
        "user_preferences": json.dumps({
            "origin_city": user_preferences["origin_city"],
            "destination_city": user_preferences["destination_city"],
        })
    })
    airportCode = airports.model_dump()
    print("Airport Codes:", airportCode)
    print("Start date:", start_date)
    print("End date:", end_date)

    return FlightParams(
        departure_city=airports.departure_city,
        destination=airports.destination,
        start_date=start_date,
        end_date=end_date,
        num_travelers=user_preferences["travelers"],
    )
def leg_details(option: dict) -> dict | None:
    segments = option.get("flights") or []
    if not segments:
        return None

    first = segments[0].get("departure_airport") or {}
    last = segments[-1].get("arrival_airport") or {}

    if not first.get("time") or not last.get("time"):
        return None

    airlines = list(dict.fromkeys(
        segment.get("airline", "Unknown") for segment in segments
    ))

    return {
        "airline": ", ".join(airlines),
        "departure_airport": first.get("id", ""),
        "arrival_airport": last.get("id", ""),
        "stops": len(option.get("layovers") or []),
        "summary": f"Departs {first['time']}; arrives {last['time']}.",
    }


def valid_price(value: object) -> bool:
    return (
        not isinstance(value, bool)
        and isinstance(value, (int, float))
        and math.isfinite(value)
        and value >= 0
    )


@tool
def search_round_trip_flights(
    departure_city: str,
    destination: str,
    start_date: str,
    end_date: str,
    num_travelers: int,
    runtime: ToolRuntime[None, FlightState],
) -> Command:
    """Search outbound flights and compatible returns for each outbound."""
    start_date = format_date(start_date)
    end_date = format_date(end_date)

    client = serpapi.Client(api_key=flight_api_key)

    search_params = {
        "engine": "google_flights",
        "departure_id": departure_city,
        "arrival_id": destination,
        "currency": "USD",
        "type": "1",
        "outbound_date": start_date,
        "return_date": end_date,
        "adults": num_travelers,
    }

    outbound_results = client.search(search_params)
    if outbound_results.get("error"):
        raise ValueError(outbound_results["error"])

    outbound_options = (
        outbound_results.get("best_flights", [])
        + outbound_results.get("other_flights", [])
    )

    pairs: list[RoundTripFlightOption] = []

    # Limit API requests while testing: 1 outbound search + up to 3 return searches.
    for raw_outbound in outbound_options[:10]:
        token = raw_outbound.get("departure_token")
        outbound_details = leg_details(raw_outbound)
        outbound_price = raw_outbound.get("price")

        if not token or not outbound_details or not valid_price(outbound_price):
            continue

        return_results = client.search({
            **search_params,
            "departure_token": token,
        })
        if return_results.get("error"):
            continue

        return_options = (
            return_results.get("best_flights", [])
            + return_results.get("other_flights", [])
        )

        for raw_return in return_options[:2]:
            return_details = leg_details(raw_return)
            pair_price = raw_return.get("price")

            if not return_details or not valid_price(pair_price):
                continue

            outbound: FlightOption = {
                **outbound_details,
                "price": float(outbound_price),  # Initial displayed price
                "booking_hint": "",
                "departure_token": token,
            }

            return_flight: ReturnFlightOption = return_details

            pairs.append({
                "outbound": outbound,
                "return_flight": return_flight,
                "total_price": float(pair_price),
            })

    return Command(update={
        "round_trip_flights": pairs,
        "messages": [
            ToolMessage(
                content=json.dumps(pairs),
                tool_call_id=runtime.tool_call_id,
            )
        ],
    })


tools = [search_round_trip_flights]
search_prompt = """
You search for flights using the search_round_trip_flights tool. You must use the tools to find flight options. 

When flight search parameters are provided:
1. Call search_round_trip_flights before answering.
2. Pass the supplied airport codes, dates, and traveler count unchanged.
3. Wait for the tool result before comparing flights.
4. If the tool returns no options, report that.


Do not invent flights, prices, or availability.
Do not book anything.
"""

search_flight_agent = create_agent(
    model=chat,
    tools=tools,
    system_prompt=search_prompt,
    state_schema=FlightState,
)

def flight_agent(state: PlannerState) -> dict:
    preferences = state["user_preferences"]
    params = convert_preferences_to_flight_params(preferences)

    task = state.get("flight_task", {})
    instructions = task.get("instructions", "Research flight options.")
    result = search_flight_agent.invoke({
        "user_preferences": preferences,
        "round_trip_flights": [],
        "messages": [{
            "role": "user",
            "content": (
                f"{instructions}\n"
                f"Search using these parameters: {params.model_dump_json()}\n"
                f"Flight preferences: {preferences.get('flight_preferences', [])}"
            ),
        }],
    })
    print("Flight agent result:", result)
    return {"round_trip_flights": result.get("round_trip_flights", []),}





