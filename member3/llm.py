from functools import lru_cache
from langchain_ollama import ChatOllama
from langchain_core.messages import SystemMessage, HumanMessage

from .config import OLLAMA_MODEL, OLLAMA_BASE_URL, TEMPERATURE


@lru_cache(maxsize=1)
def get_llm():
    return ChatOllama(
        model=OLLAMA_MODEL,
        base_url=OLLAMA_BASE_URL,
        temperature=TEMPERATURE
    )


def invoke_llm(system_prompt, user_prompt):
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt)
    ]

    response = get_llm().invoke(messages)
    return response.content


def invoke_structured(system_prompt, user_prompt, schema):
    messages = [
        SystemMessage(content=system_prompt),
        HumanMessage(content=user_prompt)
    ]

    model = get_llm().with_structured_output(
        schema, method="json_schema"
    )

    return model.invoke(messages)