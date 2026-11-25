"""Native custom graph: insert caller-owned context before the default model node."""

import asyncio

from langgraph.graph import END, START, StateGraph

from yourmeow import AgentConfig, Message, MockBackend, ModelConfig, YourMeow
from yourmeow.runtime import AgentState
from yourmeow.runtime.graph import LangGraphRuntime


class ContextState(AgentState):
    context: str


class ContextRuntime(LangGraphRuntime):
    def build_graph(self, model_node, tool_node, route) -> StateGraph:
        graph = StateGraph(ContextState)

        async def context_node(state: ContextState) -> dict:
            # Replace this literal with a caller-owned retrieval function when needed.
            context = "Example context supplied by this custom workflow."
            return {
                "context": context,
                "messages": [Message(role="system", content=context), *state["messages"]],
            }

        graph.add_node("context", context_node)
        graph.add_node("model", model_node)
        graph.add_node("tools", tool_node)
        graph.add_edge(START, "context")
        graph.add_edge("context", "model")
        graph.add_conditional_edges("model", route, {"tools": "tools", "end": END})
        graph.add_edge("tools", "model")
        return graph


async def main() -> None:
    async with YourMeow(
        config=AgentConfig(name="Demo", model=ModelConfig(provider="mock", name="echo")),
        backend=MockBackend(),
        runtime=ContextRuntime(),
    ) as agent:
        result = await agent.run("Hello")
        print(result.status, result.response.content)


if __name__ == "__main__":
    asyncio.run(main())
