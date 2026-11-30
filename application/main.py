import sys
from typing import Literal

from langgraph.graph import END, START, StateGraph

from application.agents.activities_agent import activities_agent
from application.agents.chat_agent import chat_agent
from application.agents.flight_agent import flight_agent
from application.agents.hotel_agent import hotel_agent
from application.agents.planner_agent import planner_agent
from application.agents.routing_agent import routing_agent
from application.state import ALL_TARGETS, PlannerState

# preserved code from Zion's main.py
# from agents.chat_agent import collect_trip_preferences
# # from agents.routing_agent import handoff_to_subagents
# from application.agents.routing_agent import handoff_to_subagents

# trip_request = collect_trip_preferences()


# handoff_to_subagents(trip_request)

# chat_agent = collect_trip_preferences()


def after_chat_condition(state: PlannerState) -> str:
    print("Inside After_Chat_Condition Graph Function")
    print("Current status is: ", state.get("status"))
    if state.get("status") == "preferences_collected":
        return "routing_agent"
    if state.get("status") == "feedback_collected":
        return "routing_agent"
    
    return END


def which_subagents_condition(state: PlannerState) -> list[str]:
    node_for = {
        "flight": "flight_agent",
        "hotel": "hotel_agent",
        "activities": "activities_agent",
    }
    return [
        node_for[target]
        for target in state["pending_research"]
    ] or ["planner_agent"]


builder = StateGraph(PlannerState)
builder.add_node("chat_agent", chat_agent)
builder.add_node("routing_agent", routing_agent)
builder.add_node("flight_agent", flight_agent)
builder.add_node("hotel_agent", hotel_agent)
builder.add_node("activities_agent", activities_agent)
builder.add_node("planner_agent", planner_agent, defer=True)

builder.add_edge(START, "chat_agent")
builder.add_conditional_edges("chat_agent", after_chat_condition)
builder.add_conditional_edges(
    "routing_agent",
    which_subagents_condition,
    ["flight_agent", "hotel_agent", "activities_agent", "planner_agent"],
)

builder.add_edge("flight_agent", "planner_agent")
builder.add_edge("hotel_agent", "planner_agent")
builder.add_edge("activities_agent", "planner_agent")
builder.add_edge("planner_agent", "chat_agent")

graph = builder.compile()

if __name__ == "__main__":
    initial_state: PlannerState = {
        "messages": [
            {"role": "user", "content": "I want assistance planning a trip for vacation."}
        ],
        "user_preferences": {},
        "approvals": {},
        "user_feedback": "",
        "status": "collecting_preferences",
        "pending_research": [],
    }

    result = graph.invoke(initial_state)
    print(result["messages"][-1]["content"])


# if __name__ == "__main__":
#     if "--draw" in sys.argv:
#         with open("trekai_graph.png", "wb") as f:
#             f.write(graph.get_graph().draw_mermaid_png())
#         print("Saved trekai_graph.png")
#     else:
#         print(graph.invoke({}))


