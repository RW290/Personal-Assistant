"""The same agent rebuilt in LangGraph, for the side-by-side comparison with my own loop (Milestone 3).

Same tools, same system prompt, same model and the same code checks: it reuses agent.py's pieces. What LangGraph
changes is the control flow: the loop is a graph (model -> tools -> model), each step is saved by a checkpointer,
and a write is an interrupt: the graph stops there, and my approval resumes it."""
import datetime as dt
import uuid
from typing import TypedDict
from zoneinfo import ZoneInfo

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt

from backend.core import agent
from backend.core import people as people_memory
from backend.core.recall import relevant
from backend.tools import web_search_tool


class State(TypedDict, total=False):
    request: str
    messages: list
    tool_calls: list
    rounds: int
    answer: str
    waiting: list
    result: str
    container: str
    paused: bool


def as_dicts(content) -> list[dict]:
    return [block.model_dump(exclude_none=True) for block in content]


def build(client, local_tz: ZoneInfo, now: dt.datetime, location=None, checkpointer=None, tools=None, note="",
          approve_here=True):
    """tools and note narrow it to one worker for the router; approve_here=False ends at a write instead of pausing."""
    remembered_cache = {}
    offered = None if tools is None else [
        definition for definition in agent.TOOL_DEFINITIONS if definition["name"] in tools
    ]

    def system(request: str) -> list[dict]:
        if "system" not in remembered_cache:
            remembered, total = relevant(request)
            memory_text = "\n\n".join(
                part for part in (agent.build_memory_context(remembered, total, now.tzinfo), people_memory.context(request)) if part
            )
            remembered_cache["system"] = [
                {"type": "text", "text": agent.SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}},
                {"type": "text", "text": agent.build_date_context(now)},
                {"type": "text", "text": memory_text},
            ] + ([{"type": "text", "text": note}] if note else [])
        return remembered_cache["system"]

    def call_model(state: State) -> dict:
        rounds = state.get("rounds", 0) + 1
        if rounds > agent.MAX_ROUNDS:
            raise agent.AgentError("too_many_rounds", f"Stopped after {agent.MAX_ROUNDS} rounds without a final answer.")
        response = agent.ask_model(client, system(state["request"]), state["messages"], state.get("container"), offered)
        if response.stop_reason == "refusal":
            raise agent.AgentError("refused", "Claude declined this request.")
        update = {
            "rounds": rounds,
            "messages": state["messages"] + [{"role": "assistant", "content": as_dicts(response.content)}],
            "paused": response.stop_reason == "pause_turn",
            "container": getattr(getattr(response, "container", None), "id", None) or state.get("container"),
            "tool_calls": state.get("tool_calls", []) + [
                {"tool": call["tool"], "arguments": call["arguments"], "ok": call["error"] is None}
                for call in web_search_tool.server_calls(response.content)
            ],
        }
        if update["paused"]:
            return update
        if not any(block.type == "tool_use" for block in response.content):
            answer = agent.answer_text(response.content)
            if not answer:
                raise agent.AgentError("empty_answer", "Claude finished without saying anything.")
            update["answer"] = answer
        return update

    def after_model(state: State) -> str:
        if state.get("paused"):
            return "model"
        return END if state.get("answer") else "tools"

    def run_tools(state: State) -> dict:
        calls = [block for block in state["messages"][-1]["content"] if block["type"] == "tool_use"]
        results, tool_calls, writes = [], list(state.get("tool_calls", [])), []
        for block in calls:
            call = agent_call(block)
            if tools is not None and call.name not in tools:
                problem, content, write = "not_offered", f"{call.name} isn't offered for this part of the request.", None
            else:
                problem, content, write = agent.run_tool(call, local_tz, now, location)
            tool_calls.append({"tool": call.name, "arguments": call.input, "ok": not problem})
            if write is not None:
                writes.append((call.name, content, write))
            results.append({"type": "tool_result", "tool_use_id": call.id,
                            "content": agent.with_attachments(call.name, problem, content), "is_error": bool(problem)})
        update = {"tool_calls": tool_calls, "messages": state["messages"] + [{"role": "user", "content": results}]}
        if writes:
            update["waiting"] = [{"tool": name, "summary": summary, "write": write} for name, summary, write in writes]
            update["answer"] = "Waiting for your tap in the app: " + "; ".join(summary for _, summary, _ in writes) + "."
        return update

    def after_tools(state: State) -> str:
        if state.get("waiting"):
            return "approve" if approve_here else END
        return "model"

    def approve(state: State) -> dict:
        decision = interrupt({"waiting": [{"tool": w["tool"], "summary": w["summary"]} for w in state["waiting"]]})
        if not decision.get("approve"):
            return {"result": "Rejected, so nothing was changed."}
        done = []
        for waiting in state["waiting"]:
            ok, said = run_write(waiting["tool"], waiting["write"])
            done.append(said if ok else f"Didn't work: {said}")
        return {"result": " ".join(done)}

    graph = StateGraph(State)
    graph.add_node("model", call_model)
    graph.add_node("tools", run_tools)
    graph.add_node("approve", approve)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", after_model, ["model", "tools", END])
    graph.add_conditional_edges("tools", after_tools, ["model", "approve", END])
    graph.add_edge("approve", END)
    return graph.compile(checkpointer=checkpointer or InMemorySaver())


class _Call:
    def __init__(self, block: dict):
        self.id, self.name, self.input = block["id"], block["name"], block["input"]


def agent_call(block: dict) -> _Call:
    return _Call(block)


def run_write(tool_name: str, write: dict) -> tuple[bool, str]:
    tool = agent.TOOLS_BY_NAME[tool_name]
    try:
        return True, tool["run"](write)
    except agent.ToolError as error:
        return False, str(error)


def run_agent(request: str, local_tz: ZoneInfo, client=None, now=None, location=None, checkpointer=None) -> dict:
    """Same answer shape as my own loop's run_agent, so the evals can grade both."""
    client = client or agent.claude
    now = now or dt.datetime.now(local_tz)
    graph = build(client, local_tz, now, location, checkpointer)
    thread = {"configurable": {"thread_id": uuid.uuid4().hex}}
    state = graph.invoke({"request": request, "messages": [{"role": "user", "content": request}]}, thread)
    return {
        "answer": state["answer"],
        "tool_calls": state.get("tool_calls", []),
        "rounds": state.get("rounds", 0),
        "waiting": [thread["configurable"]["thread_id"]] if "__interrupt__" in state else [],
        "cards": [],
        "graph": graph,
        "thread": thread,
    }


def decide(result: dict, approve: bool) -> str:
    """My tap: resumes the paused graph from its checkpoint."""
    state = result["graph"].invoke(Command(resume={"approve": approve}), result["thread"])
    return state["result"]


def postgres_checkpointer(url: str):
    """Saves each step in Postgres, so a paused write survives a restart. Use it as a `with` block."""
    from langgraph.checkpoint.postgres import PostgresSaver

    return PostgresSaver.from_conn_string(url)
