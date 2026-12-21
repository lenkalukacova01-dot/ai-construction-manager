"""Vymeniteľní poskytovatelia AI. Všetci okrem skúšobného režimu používajú rozhranie kompatibilné s OpenAI
Chat Completions, takže prepnutie poskytovateľa je iba zmena adresy, kľúča a modelu v nastavení firmy.

Kľúče sa čítajú výhradne z premenných prostredia (ACM_AI_*). Do logov ani chybových hlásení sa nedostanú."""
from dataclasses import dataclass

import httpx

from .config import get_settings


@dataclass(frozen=True)
class Provider:
    code: str
    label: str
    base_url: str | None          # None = skúšobný režim alebo adresa z nastavenia (Ollama)
    key_setting: str | None       # názov atribútu v Settings
    default_model: str | None
    external: bool                # údaje odchádzajú k tretej strane (vyžaduje súhlas správcu)
    note: str
    vision: bool = False          # model vie čítať obrázky (OCR naskenovaných PDF)


PROVIDERS: dict[str, Provider] = {p.code: p for p in [
    Provider("mock", "Skúšobný režim (bez AI)", None, None, None, False,
             "Bez kľúča a zadarmo. Odpoveď zostaví server priamo z údajov aplikácie, bez jazykového modelu."),
    Provider("mistral", "Mistral AI (EÚ)", "https://api.mistral.ai/v1", "ai_mistral_api_key", "mistral-small-latest", True,
             "Francúzsky poskytovateľ so serverom v EÚ, bezplatná skúšobná úroveň.", vision=True),
    Provider("gemini", "Google Gemini", "https://generativelanguage.googleapis.com/v1beta/openai", "ai_gemini_api_key",
             "gemini-flash-latest", True,
             "Bezplatná úroveň; pri nej môže Google údaje použiť na zlepšovanie služieb. Na citlivé údaje použite platenú.", vision=True),
    Provider("groq", "Groq", "https://api.groq.com/openai/v1", "ai_groq_api_key", "llama-3.3-70b-versatile", True,
             "Rýchle otvorené modely, bezplatná úroveň s limitmi."),
    Provider("openrouter", "OpenRouter", "https://openrouter.ai/api/v1", "ai_openrouter_api_key",
             "meta-llama/llama-3.3-70b-instruct:free", True, "Jeden kľúč na mnoho modelov vrátane bezplatných (označených :free)."),
    Provider("openai", "OpenAI", "https://api.openai.com/v1", "ai_openai_api_key", "gpt-4.1-mini", True, "Platené podľa spotreby.",
             vision=True),
    Provider("ollama", "Ollama (lokálny model)", None, None, "llama3.1", False,
             "Model beží na vašom serveri, údaje ho neopustia. Vyžaduje vlastný výkonný server."),
]}

# V testoch sa sem dosadí httpx.MockTransport; v prevádzke None (skutočná sieť).
_transport: httpx.AsyncBaseTransport | None = None


class ProviderError(Exception):
    """Zrozumiteľná chyba poskytovateľa bez citlivých údajov (kľúč sa nikdy neuvádza)."""


def _key(p: Provider) -> str | None:
    return getattr(get_settings(), p.key_setting) if p.key_setting else None


def base_url(p: Provider) -> str | None:
    if p.code == "ollama":
        return (get_settings().ai_ollama_url or "").rstrip("/") or None
    return p.base_url


def is_configured(code: str) -> bool:
    p = PROVIDERS.get(code)
    if p is None:
        return False
    if p.code == "mock":
        return True
    if p.code == "ollama":
        return base_url(p) is not None
    return bool(_key(p))


async def chat(code: str, model: str | None, messages: list[dict],
               max_tokens: int | None = None) -> tuple[str, int | None, int | None]:
    """Zavolá poskytovateľa a vráti (text odpovede, prompt_tokens, completion_tokens)."""
    p = PROVIDERS[code]
    url = base_url(p)
    if url is None or (p.key_setting and not _key(p)):
        raise ProviderError(f"Poskytovateľ {p.label} nie je na serveri nastavený (chýba kľúč alebo adresa).")
    s = get_settings()
    headers = {"Content-Type": "application/json"}
    if p.key_setting:
        headers["Authorization"] = f"Bearer {_key(p)}"
    if p.code == "openrouter":
        headers["X-Title"] = "AI Construction Manager"
    body = {"model": model or p.default_model, "messages": messages, "temperature": 0.2,
            "max_tokens": max_tokens or s.ai_max_output_tokens}
    try:
        async with httpx.AsyncClient(timeout=s.ai_timeout_seconds, transport=_transport) as client:
            r = await client.post(f"{url}/chat/completions", json=body, headers=headers)
    except httpx.TimeoutException as e:
        raise ProviderError(f"{p.label} neodpovedal včas. Skúste to znova.") from e
    except httpx.HTTPError as e:
        raise ProviderError(f"{p.label} nie je dostupný ({type(e).__name__}).") from e
    if r.status_code in (401, 403):
        raise ProviderError(f"{p.label} odmietol kľúč (HTTP {r.status_code}). Skontrolujte kľúč na serveri.")
    if r.status_code == 404:
        raise ProviderError(f"{p.label}: model „{body['model']}“ neexistuje alebo k nemu nemáte prístup.")
    if r.status_code == 429:
        raise ProviderError(f"{p.label}: prekročený limit poskytovateľa (HTTP 429). Skúste to neskôr.")
    if r.status_code >= 400:
        raise ProviderError(f"{p.label} vrátil chybu HTTP {r.status_code}.")
    try:
        data = r.json()
        text = data["choices"][0]["message"]["content"]
    except (ValueError, KeyError, IndexError, TypeError) as e:
        raise ProviderError(f"{p.label} vrátil odpoveď v neočakávanom tvare.") from e
    if not isinstance(text, str) or not text.strip():
        raise ProviderError(f"{p.label} vrátil prázdnu odpoveď.")
    usage = data.get("usage") or {}
    return text.strip(), usage.get("prompt_tokens"), usage.get("completion_tokens")
