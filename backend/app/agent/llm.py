from functools import lru_cache

from app.config import settings


class LLMUnavailable(Exception):
    pass


@lru_cache
def get_llm():
    if settings.llm_model.startswith("ollama:"):
        from langchain_ollama import ChatOllama

        return ChatOllama(model=settings.llm_model.removeprefix("ollama:"),
                          base_url=settings.ollama_base_url, temperature=0)

    from langchain.chat_models import init_chat_model

    # Current Claude models reject `temperature` and forced tool calls, so neither is sent.
    return init_chat_model(settings.llm_model, max_tokens=16000, timeout=60)


def ask(schema, prompt: str):
    """Get an answer in the shape of `schema`, or raise LLMUnavailable."""
    try:
        answer = get_llm().with_structured_output(schema, method="json_schema").invoke(prompt)
    except Exception as error:  # every provider has its own error types
        raise LLMUnavailable(str(error)) from error
    if answer is None:
        raise LLMUnavailable("The model gave no answer.")
    return answer
