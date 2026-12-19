"""The agent as a LangGraph graph: the runtime the app uses (decided Dec 19).

Same tools, prompt, model, checks, approval queue and action log as my own loop in backend/core/agent.py, which stays
for side-by-side evals: both call agent.handle_calls for a round of tool calls. What LangGraph adds is the shape:
state is a typed dict, each step is a node (model, tools), and conditional edges decide what runs next.

    START -> model -> tools -> model -> ... -> END
              |  ^      |
              +--+      +-> END when a write waits for my tap
           (pause_turn)

A write never runs inside the graph unless it may run on its own: it goes to the approval queue, and my tap runs it
later through agent.run_approved, in another request."""
import datetime as dt
from typing import TypedDict
from zoneinfo import ZoneInfo

from langgraph.graph import END, START, StateGraph

from backend.core import agent
from backend.core.action_log import ActionLog
from backend.core.approvals import ApprovalQueue


class State(TypedDict, total=False):
    messages: list
    rounds: int
    container: str | None
    paused: bool
    calls: list
    answer: str
    result: dict


def build(turn: dict, system: list, tools: list[str] | None = None):
    """turn is agent.new_turn's dict; tools narrows the graph to one worker's tools, for the router."""
    offered = None if tools is None else [d for d in agent.TOOL_DEFINITIONS if d["name"] in tools]

    def call_model(state: State) -> dict:
        rounds = state.get("rounds", 0) + 1
        if rounds > agent.MAX_ROUNDS:
            raise agent.AgentError("too_many_rounds", f"Stopped after {agent.MAX_ROUNDS} rounds without a final answer.")
        turn["on_step"]("Thinking" if rounds == 1 else "Putting the answer together")
        response = agent.ask_model(turn["client"], system, state["messages"], state.get("container"), offered)
        agent.log_searches(response.content, turn["request"], turn["request_id"], turn["actions"], turn["tool_calls"])
        if response.stop_reason == "refusal":
            raise agent.AgentError("refused", "Claude declined this request.")
        update = {
            "rounds": rounds,
            "container": getattr(getattr(response, "container", None), "id", None) or state.get("container"),
            # Claude's reply goes back exactly as it came, thinking blocks included.
            "messages": state["messages"] + [{"role": "assistant", "content": response.content}],
            "paused": response.stop_reason == "pause_turn",
            "calls": [block for block in response.content if block.type == "tool_use"],
        }
        if not update["paused"] and not update["calls"]:
            answer = agent.answer_text(response.content)
            if not answer:
                raise agent.AgentError("empty_answer", "Claude finished without saying anything.")
            update["answer"] = answer
        return update

    def after_model(state: State) -> str:
        if state.get("paused"):
            return "model"
        return "tools" if state["calls"] else END

    def run_tools(state: State) -> dict:
        calls = state["calls"]
        refused = [call for call in calls if tools is not None and call.name not in tools]
        allowed = [call for call in calls if call not in refused]
        results, waiting, done_now = agent.handle_calls(turn, allowed) if allowed else ([], [], [])
        for call in refused:
            turn["tool_calls"].append({"tool": call.name, "arguments": call.input, "ok": False})
            results.append({"type": "tool_result", "tool_use_id": call.id, "is_error": True,
                            "content": f"{call.name} isn't offered for this part of the request. Use the tools you have."})
        if waiting:
            return {"result": agent.waiting_result(turn, calls, waiting, done_now, state["rounds"])}
        return {"messages": state["messages"] + [{"role": "user", "content": results}]}

    def after_tools(state: State) -> str:
        return END if state.get("result") else "model"

    graph = StateGraph(State)
    graph.add_node("model", call_model)
    graph.add_node("tools", run_tools)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", after_model, ["model", "tools", END])
    graph.add_conditional_edges("tools", after_tools, ["model", END])
    return graph.compile()


def finished(turn: dict, state: State) -> dict:
    if state.get("result"):
        return state["result"]
    return {
        "answer": state["answer"],
        "tool_calls": turn["tool_calls"],
        "rounds": state["rounds"],
        "waiting": [],
        "cards": turn["cards"][: agent.MAX_CARDS],
    }


def run_agent(
    request: str,
    local_tz: ZoneInfo,
    client=None,
    now: dt.datetime | None = None,
    actions: ActionLog | None = None,
    queue: ApprovalQueue | None = None,
    earlier: list[dict] | None = None,
    location: tuple | None = None,
    on_step=None,
    attachments: list[dict] | None = None,
) -> dict:
    """Takes and returns exactly what agent.run_agent does, so the app can use either."""
    now = now or dt.datetime.now(local_tz)
    queue = agent.approvals if queue is None else queue
    turn = agent.new_turn(
        client or agent.claude, request, local_tz, now, location,
        agent.action_log if actions is None else actions, queue, on_step or (lambda step: None),
    )
    system, messages = agent.start_request(request, now, queue, earlier, attachments)
    state = build(turn, system).invoke({"messages": messages}, {"recursion_limit": 4 * agent.MAX_ROUNDS + 4})
    return finished(turn, state)
