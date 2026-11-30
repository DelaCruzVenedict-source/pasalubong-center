"""LLM providers. Pick one with LLM_PROVIDER in .env:

  anthropic  - Anthropic Messages API (LLM_API_KEY, LLM_MODEL)
  openai     - OpenAI or any OpenAI-compatible server (LLM_API_KEY, LLM_MODEL, optional LLM_BASE_URL)
  mock       - no API call; a simple keyword answerer for demos and tests (NOT a real AI)
"""
import logging
import re

import requests

from .prompts import NO_INFO_MARKER, money

log = logging.getLogger(__name__)
TIMEOUT = 40


class LLMError(RuntimeError):
    pass


def generate_reply(cfg, system_prompt, messages, context=None):
    provider = cfg["LLM_PROVIDER"]
    if provider == "mock":
        return _mock(messages, context or {})
    if provider == "anthropic":
        return _anthropic(cfg, system_prompt, messages)
    if provider == "openai":
        return _openai(cfg, system_prompt, messages)
    raise LLMError(f"Unsupported LLM_PROVIDER {provider!r}")


def _post(url, headers, payload):
    try:
        resp = requests.post(url, headers=headers, json=payload, timeout=TIMEOUT)
    except requests.RequestException as exc:
        log.error("LLM request failed: %s", exc.__class__.__name__)
        raise LLMError("Could not reach the AI service.")
    if resp.status_code >= 400:
        # Log the provider's error body (never the API key) to help the store owner debug.
        log.error("LLM provider returned HTTP %s: %s", resp.status_code, resp.text[:500])
        raise LLMError("The AI service returned an error.")
    try:
        return resp.json()
    except ValueError:
        raise LLMError("The AI service returned an unreadable response.")


def _anthropic(cfg, system_prompt, messages):
    base = (cfg.get("LLM_BASE_URL") or "https://api.anthropic.com").rstrip("/")
    data = _post(
        f"{base}/v1/messages",
        {"x-api-key": cfg["LLM_API_KEY"], "anthropic-version": "2023-06-01", "content-type": "application/json"},
        {"model": cfg["LLM_MODEL"], "max_tokens": 700, "system": system_prompt, "messages": messages},
    )
    text = "".join(b.get("text", "") for b in data.get("content", []) if b.get("type") == "text").strip()
    if not text:
        raise LLMError("The AI service returned an empty answer.")
    return text


def _openai(cfg, system_prompt, messages):
    base = (cfg.get("LLM_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
    data = _post(
        f"{base}/chat/completions",
        {"Authorization": f"Bearer {cfg['LLM_API_KEY']}", "content-type": "application/json"},
        {"model": cfg["LLM_MODEL"], "messages": [{"role": "system", "content": system_prompt}] + messages},
    )
    try:
        text = (data["choices"][0]["message"]["content"] or "").strip()
    except (KeyError, IndexError, TypeError):
        raise LLMError("The AI service returned an unexpected response.")
    if not text:
        raise LLMError("The AI service returned an empty answer.")
    return text


# --- mock provider (demo only) -----------------------------------------------------------------
def _mock(messages, ctx):
    store, products, selected = ctx.get("store"), ctx.get("products", []), ctx.get("selected")
    text = messages[-1]["content"].lower()
    contact = f"{store['contact_number']}" if store else "the store"

    def has(*words):
        return any(w in text for w in words)

    mentioned = [p for p in products if p["name"].lower() in text]
    subject = mentioned[0] if mentioned else selected

    if has("hour", "open", "close", "oras", "bukas"):
        return f"We are open: {store['opening_hours']}."
    if has("where", "address", "location", "saan", "diin"):
        return f"You can find us at {store['address']}."
    if has("order", "buy", "bili", "purchase", "deliver"):
        return store["how_to_order"]
    if subject and has("price", "how much", "magkano", "cost", "tag-pila", "pila"):
        return f"{subject['name']} is {money(subject['price'])}."
    if subject and has("stock", "available", "meron", "may "):
        return f"{subject['name']} is {'in stock' if subject['in_stock'] else 'currently out of stock'}."
    if subject and has("ingredient", "made", "material", "sangkap", "size", "weight", "tell me", "about", "what is"):
        bits = [f"{subject['name']}: {subject['description']}"]
        if subject.get("ingredients_or_materials"):
            bits.append(f"Ingredients/materials: {subject['ingredients_or_materials']}.")
        if subject.get("size_or_weight"):
            bits.append(f"Size/weight: {subject['size_or_weight']}.")
        bits.append(f"Price: {money(subject['price'])}.")
        return " ".join(bits)
    if has("product", "sell", "have", "list", "menu", "gift", "recommend"):
        names = ", ".join(f"{p['name']} ({money(p['price'])})" for p in products[:12]) or "no products yet"
        return f"Here is what we have: {names}."
    return (f"{NO_INFO_MARKER} Sorry, I don't have that information. Please contact the store at {contact} "
            "and we will gladly help you. (Demo mode: this is a simple keyword answerer, not the real AI.)")


_MARKER_RE = re.compile(re.escape(NO_INFO_MARKER))


def split_marker(reply):
    """Return (clean_reply, is_unanswered). Removes the hidden marker wherever the model put it."""
    unanswered = NO_INFO_MARKER in reply
    clean = _MARKER_RE.sub("", reply).strip()
    return clean, unanswered
