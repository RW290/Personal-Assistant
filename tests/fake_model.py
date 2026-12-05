"""A scripted stand-in for the Claude client, so the agent loop can be tested with no key.

The loop only ever calls `client.messages.create(...)`. FakeModel answers that call with
replies written out ahead of time, in order, and remembers every request it was sent so a
test can check what the loop did. The replies are built from the SDK's own types, so the
loop sees exactly the shapes the real API returns.
"""
from anthropic.types import Message, TextBlock, ThinkingBlock, ToolUseBlock, Usage


class FakeModel:
    def __init__(self, replies: list):
        self.replies = list(replies)
        self.requests = []  # one dict per call: the arguments the loop passed
        self.messages = self  # so that client.messages.create(...) lands on create() below

    def create(self, **request):
        # Copy the message list: the loop keeps adding to its own list after this call.
        self.requests.append({**request, "messages": list(request["messages"])})
        if not self.replies:
            raise AssertionError("the loop asked the model for more replies than the test scripted")
        return self.replies.pop(0)


def _message(content: list, stop_reason: str) -> Message:
    return Message(
        id="msg_test",
        type="message",
        role="assistant",
        model="fake-model",
        content=content,
        stop_reason=stop_reason,
        stop_sequence=None,
        usage=Usage(input_tokens=100, output_tokens=20),
    )


def answer(text: str) -> Message:
    """The model gives a final answer."""
    return _message([TextBlock(type="text", text=text)], "end_turn")


def tool_call(name: str, arguments: dict, call_id: str = "toolu_test_1") -> Message:
    """The model asks for a tool. Like the real one, it starts with a thinking block."""
    return _message(
        [
            ThinkingBlock(type="thinking", thinking="", signature="made-up"),
            ToolUseBlock(type="tool_use", id=call_id, name=name, input=arguments),
        ],
        "tool_use",
    )


def cut_off_tool_call(name: str) -> Message:
    """The model ran out of tokens partway through writing a tool call."""
    return _message([ToolUseBlock(type="tool_use", id="toolu_test_cut", name=name, input={})], "max_tokens")
