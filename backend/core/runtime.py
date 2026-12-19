"""Which agent runs a request: the LangGraph graph (the default), the LangGraph supervisor and workers, or my own loop.
All three take and return the same things, so the routes don't care which one it is."""
from backend.core import config


def run_agent(*args, **kwargs) -> dict:
    if config.AGENT_RUNTIME == "loop":
        from backend.core import agent

        return agent.run_agent(*args, **kwargs)
    if config.AGENT_RUNTIME == "router":
        from backend.langgraph_agent import router

        return router.run_agent(*args, **kwargs)
    from backend.langgraph_agent import graph

    return graph.run_agent(*args, **kwargs)
