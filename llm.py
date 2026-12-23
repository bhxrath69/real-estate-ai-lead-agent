"""Gemini adapter with bounded retries for transient API failures.

The agent owns the tool loop. Gemini returns text or function-call requests;
Python executes tools and sends their results back to Gemini.
"""
import base64
import json
import time
import uuid

from config import GEMINI_API_KEY, GEMINI_MODEL


class LLMError(Exception):
    """A provider/API failure that the agent loop can handle safely."""


_CLIENT = None

# Retry only transient provider/network failures. Do not retry invalid requests,
# authentication failures, or other permanent 4xx responses.
_RETRYABLE_STATUS_CODES = ("408", "429", "500", "502", "503", "504")
_MAX_ATTEMPTS = 3
_RETRY_DELAYS_SECONDS = (1, 2)


def _get_client(genai, types):
    """Create the Gemini client once and reuse it across calls."""
    global _CLIENT

    if _CLIENT is None:
        # Disable SDK-level retries; chat() below owns the bounded retry policy.
        retry_options = types.HttpRetryOptions(attempts=1)
        http_options = types.HttpOptions(
            timeout=30000,  # 30 seconds per attempt, in milliseconds
            retry_options=retry_options,
        )
        _CLIENT = genai.Client(
            api_key=GEMINI_API_KEY,
            http_options=http_options,
        )

    return _CLIENT


def _is_retryable_error(exc):
    """Return True only for known transient HTTP/API failures."""
    message = str(exc).upper()
    return any(
        marker in message
        for code in _RETRYABLE_STATUS_CODES
        for marker in (
            f" {code} ",
            f"HTTP {code}",
            f"STATUS {code}",
            f"CODE': {code}",
            f'"CODE": {code}',
        )
    )


def _to_gemini_contents(messages, types):
    """Convert provider-neutral conversation history into Gemini Content objects."""
    contents = []
    call_names = {}

    for message in messages:
        role = message.get("role")

        if role == "system":
            continue

        elif role == "user":
            contents.append(
                types.Content(
                    role="user",
                    parts=[types.Part.from_text(text=message.get("content") or "")],
                )
            )

        elif role == "assistant":
            parts = []
            content = message.get("content")

            if content:
                parts.append(types.Part.from_text(text=content))

            for call in message.get("tool_calls") or []:
                fn = call.get("function", {})
                name = fn.get("name")

                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except json.JSONDecodeError:
                    args = {}

                call_names[call.get("id")] = name
                part_kwargs = {
                    "function_call": types.FunctionCall(name=name, args=args)
                }

                signature = call.get("thought_signature")
                if signature:
                    try:
                        part_kwargs["thought_signature"] = base64.b64decode(signature)
                    except Exception as exc:
                        raise LLMError(f"Invalid Gemini thought signature: {exc}") from exc

                parts.append(types.Part(**part_kwargs))

            if parts:
                contents.append(types.Content(role="model", parts=parts))

        elif role == "tool":
            call_id = message.get("tool_call_id")
            name = call_names.get(call_id)

            if not name:
                raise LLMError(
                    f"Cannot match Gemini tool response to call id: {call_id}"
                )

            try:
                result = json.loads(message.get("content") or "{}")
            except json.JSONDecodeError:
                result = {"raw_result": message.get("content")}

            contents.append(
                types.Content(role="user", parts=[types.Part.from_function_response(name=name, response=result)])
            )

    return contents


def chat(messages, tools=None, max_retries=2):
    """Call Gemini with bounded retries for transient failures.

    max_retries is the number of retries after the first attempt. The default
    therefore allows at most three API attempts, with short 1s/2s backoff.
    """
    if not GEMINI_API_KEY:
        raise LLMError("GEMINI_API_KEY is not set")

    try:
        from google import genai
        from google.genai import types
    except ImportError as exc:
        raise LLMError(
            "Gemini SDK is missing. Install it with: pip install google-genai"
        ) from exc

    system_instruction = next(
        (m.get("content", "") for m in messages if m.get("role") == "system"),
        "",
    )
    contents = _to_gemini_contents(messages, types)

    gemini_tools = None
    if tools:
        declarations = []
        for item in tools:
            fn = item.get("function", {})
            declarations.append(
                types.FunctionDeclaration(
                    name=fn["name"],
                    description=fn.get("description", ""),
                    parameters_json_schema=fn.get(
                        "parameters",
                        {"type": "object", "properties": {}},
                    ),
                )
            )
        gemini_tools = [types.Tool(function_declarations=declarations)]

    config_kwargs = {
        "system_instruction": system_instruction,
        "temperature": 0,
    }
    if gemini_tools:
        config_kwargs["tools"] = gemini_tools
        config_kwargs["automatic_function_calling"] = (
            types.AutomaticFunctionCallingConfig(disable=True)
        )

    generation_config = types.GenerateContentConfig(**config_kwargs)

    client = _get_client(genai, types)
    attempts = max(1, min(int(max_retries) + 1, _MAX_ATTEMPTS))
    last_error = None

    for attempt in range(attempts):
        try:
            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=contents,
                config=generation_config,
            )
            break
        except Exception as exc:
            last_error = exc
            if attempt >= attempts - 1 or not _is_retryable_error(exc):
                raise LLMError(f"Gemini request failed: {exc}") from exc

            delay = _RETRY_DELAYS_SECONDS[min(attempt, len(_RETRY_DELAYS_SECONDS) - 1)]
            time.sleep(delay)
    else:
        # Defensive fallback; normally the loop either breaks or raises.
        raise LLMError(f"Gemini request failed: {last_error}") from last_error

    candidate = response.candidates[0] if response.candidates else None
    parts = candidate.content.parts if candidate and candidate.content else []

    text_parts = []
    tool_calls = []

    for part in parts:
        if getattr(part, "text", None):
            text_parts.append(part.text)

        function_call = getattr(part, "function_call", None)
        if function_call and function_call.name:
            signature = getattr(part, "thought_signature", None)
            encoded_signature = (
                base64.b64encode(signature).decode("ascii") if signature else None
            )

            tool_call = {
                "id": f"gemini_{uuid.uuid4().hex}",
                "type": "function",
                "function": {
                    "name": function_call.name,
                    "arguments": json.dumps(dict(function_call.args or {})),
                },
            }
            if encoded_signature:
                tool_call["thought_signature"] = encoded_signature
            tool_calls.append(tool_call)

    return {
        "role": "assistant",
        "content": "\n".join(text_parts).strip() or None,
        "tool_calls": tool_calls,
    }
