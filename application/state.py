from typing import Literal, NotRequired, TypedDict

SearchTarget = Literal["flight", "hotel", "activities"]
WorkflowStatus = Literal[
	"collecting_preferences",
	"awaiting_preferences_confirmation",
	"research_routing_complete",
	"itinerary_ready",
	"awaiting_user_approval",
	"needs_revision",
	"complete",
]

ALL_TARGETS = ["flights", "hotels", "activities"]


class Message(TypedDict):
	role: Literal["system", "user", "assistant"]
	content: str


class UserPreferences(TypedDict):
	origin_city: str
	destination_city: str
	start_date: str
	end_date: str
	budget_total: float
	travelers: int
	activity_types: list[str]
	hotel_preferences: list[str]
	flight_preferences: list[str]


class SearchTask(TypedDict):
	target: SearchTarget
	instructions: str
	filters: dict[str, object]


# consider adding unique ID's for each option, s.t. it's easier to prune state options once the user has approved
class FlightOption(TypedDict):
	airline: str
	price: float
	departure_airport: str
	arrival_airport: str
	stops: int
	summary: str
	booking_hint: str
	departure_token: NotRequired[str]

class ReturnFlightOption(TypedDict):
	airline: str
	departure_airport: str
	arrival_airport: str
	stops: int
	summary: str
	booking_hint: str

class RoundTripFlightOption(TypedDict):
	outbound: FlightOption
	return_flight: ReturnFlightOption
	total_price: float

class HotelOption(TypedDict):
	id: str
	name: str
	description: str
	price_nightly: float
	price_total: float
	amenities: list[str]
	link: str
	check_in_time: str
	check_out_time: str
	hotel_class: str
	overall_rating: str
	reviews: str
	

class ActivityOption(TypedDict):
	name: str
	category: str
	estimated_cost: float
	day: str
	summary: str


class ApprovalState(TypedDict, total=False):
	flights_approved: bool
	hotels_approved: bool
	activities_approved: bool


class PlannerState(TypedDict):
	messages: list[Message]
	user_preferences: UserPreferences
	approvals: ApprovalState
	user_feedback: str
	flight_task: SearchTask
	hotel_task: SearchTask
	activities_task: SearchTask
	pending_research: list[SearchTarget]
	flights: list[FlightOption]
	return_flights: list[ReturnFlightOption]
	round_trip_flights: list[RoundTripFlightOption]
	hotels: list[HotelOption]
	activities: list[ActivityOption]
	itinerary_markdown: str
	final_response: str
	status: WorkflowStatus
