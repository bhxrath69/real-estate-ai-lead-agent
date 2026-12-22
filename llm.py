
"""Gemini adapter.

The agent still owns the tool loop: Gemini only returns text or function-call requests.
Python dispatches the calls and sends their results back to Gemini.
"""

import base64
import json
import time
import uuid

from config import GEMINI_API_KEY, GEMINI_MODEL


class LLMError(Exception):
    """A provider/API failure that the agent loop can handle safely."""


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
                    parts=[
                        types.Part.from_text(
                            text=message.get("content") or ""
                        )
                    ],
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

                # Restore the thought signature Gemini supplied earlier.
                part_kwargs = {
                    "function_call": types.FunctionCall(
                        name=name,
                        args=args,
                    )
                }

                signature = call.get("thought_signature")

                if signature:
                    try:
                        part_kwargs["thought_signature"] = (
                            base64.b64decode(signature)
                        )
                    except Exception as exc:
                        raise LLMError(
                            f"Invalid Gemini thought signature: {exc}"
                        ) from exc

                parts.append(types.Part(**part_kwargs))

            if parts:
                contents.append(
                    types.Content(
                        role="model",
                        parts=parts,
                    )
                )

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
                result = {
                    "raw_result": message.get("content")
                }

            # Gemini function responses use role="user", not "tool".
            contents.append(
                types.Content(
                    role="user",
                    parts=[
                        types.Part.from_function_response(
                            name=name,
                            response=result,
                        )
                    ],
                )
            )

    return contents


def chat(messages, tools=None, max_retries=3):
    """Call Gemini and return a normalized assistant message."""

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
        (
            m.get("content", "")
            for m in messages
            if m.get("role") == "system"
        ),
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
                        {
                            "type": "object",
                            "properties": {},
                        },
                    ),
                )
            )

        gemini_tools = [
            types.Tool(
                function_declarations=declarations
            )
        ]

    config_kwargs = {
        "system_instruction": system_instruction,
        "temperature": 0,
    }

    if gemini_tools:
        config_kwargs["tools"] = gemini_tools

        # Our Python agent manually executes the requested tools.
        config_kwargs["automatic_function_calling"] = (
            types.AutomaticFunctionCallingConfig(
                disable=True
            )
        )

    generation_config = types.GenerateContentConfig(
        **config_kwargs
    )

    last_error = "unknown"

    for attempt in range(max_retries):
        try:
            client = genai.Client(
                api_key=GEMINI_API_KEY
            )

            response = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=contents,
                config=generation_config,
            )

            candidate = (
                response.candidates[0]
                if response.candidates
                else None
            )

            parts = (
                candidate.content.parts
                if candidate and candidate.content
                else []
            )

            text_parts = []
            tool_calls = []

            for part in parts:

                if getattr(part, "text", None):
                    text_parts.append(part.text)

                function_call = getattr(
                    part,
                    "function_call",
                    None,
                )

                if function_call and function_call.name:

                    # Preserve Gemini's thought signature.
                    signature = getattr(
                        part,
                        "thought_signature",
                        None,
                    )

                    encoded_signature = None

                    if signature:
                        encoded_signature = base64.b64encode(
                            signature
                        ).decode("ascii")

                    tool_call = {
                        "id": f"gemini_{uuid.uuid4().hex}",
                        "type": "function",
                        "function": {
                            "name": function_call.name,
                            "arguments": json.dumps(
                                dict(function_call.args or {})
                            ),
                        },
                    }

                    # Keep the signature in conversation history
                    # so it can be restored on the next Gemini call.
                    if encoded_signature:
                        tool_call["thought_signature"] = (
                            encoded_signature
                        )

                    tool_calls.append(tool_call)

            return {
                "role": "assistant",
                "content": "\n".join(text_parts).strip() or None,
                "tool_calls": tool_calls,
            }

        except Exception as exc:
            last_error = str(exc)

            if attempt + 1 < max_retries:
                time.sleep(2 ** attempt)

    raise LLMError(
        f"Gemini request failed after {max_retries} attempts: {last_error}"
    )
