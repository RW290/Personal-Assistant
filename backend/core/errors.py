"""Errors shared by the tools and the agent loop."""


class ToolError(Exception):
    """A tool failure whose message says what went wrong and what to try next. It never holds content."""
