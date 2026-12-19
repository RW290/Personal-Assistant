"""A scripted stand-in for the Claude client, so the agent loop can be tested with no key."""
from anthropic.types import Message, TextBlock, ThinkingBlock, ToolUseBlock, Usage


class FakeModel:
    def __init__(self, replies: list):
        self.replies = list(replies)
        self.reviews = [review(True)] * 20
        self.requests = []
        self.messages = self  # so client.messages.create(...) lands on create() below

    def parse(self, **request):
        self.requests.append({**request, "messages": list(request["messages"])})
        if not self.reviews:
            raise AssertionError("the loop asked for a review the test didn't script")
        return self.reviews.pop(0)

    def create(self, **request):
        # Copy the list: the loop keeps adding to its own after this call.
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
    return _message([TextBlock(type="text", text=text)], "end_turn")


def tool_call(name: str, arguments: dict, call_id: str = "toolu_test_1") -> Message:
    return _message(
        [
            ThinkingBlock(type="thinking", thinking="", signature="made-up"),
            ToolUseBlock(type="tool_use", id=call_id, name=name, input=arguments),
        ],
        "tool_use",
    )


def cut_off_tool_call(name: str) -> Message:
    return _message([ToolUseBlock(type="tool_use", id="toolu_test_cut", name=name, input={})], "max_tokens")


class _Parsed:
    def __init__(self, parsed_output, stop_reason="end_turn"):
        self.parsed_output = parsed_output
        self.stop_reason = stop_reason


def review(ok: bool, *problems: str):
    from backend.core.review import Review

    return _Parsed(Review(ok=ok, problems=list(problems)))
