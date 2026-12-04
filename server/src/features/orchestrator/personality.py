"""The owner's preferred assistant personality: a few fixed choices, stored in
`onboarding.personality`."""
from fastapi import HTTPException


OPTIONS = {
    "tone": {"warm": "Warm and encouraging.", "neutral": "Calm and matter-of-fact.", "playful": "Light and playful, never at the owner's expense."},
    "formality": {"casual": "Casual, like a trusted colleague.", "formal": "Formal and polite."},
    "language": {"en": "Reply in English unless the owner writes in another language.",
                 "id": "Reply in Bahasa Indonesia unless the owner writes in another language."},
    "emoji": {"none": "Don't use emoji.", "some": "An occasional emoji is fine."},
}
DEFAULT = {"tone": "warm", "formality": "casual", "language": "en", "emoji": "none"}

def clean(choices):
    """The four choices, each one of OPTIONS; anything missing takes the default."""
    if not isinstance(choices, dict):
        raise HTTPException(422, "Send the personality as an object.")
    unknown = set(choices) - set(OPTIONS)
    if unknown:
        raise HTTPException(422, "Unknown personality setting.")
    cleaned = {}
    for key, allowed in OPTIONS.items():
        value = choices.get(key)
        if value is None:
            value = DEFAULT[key]
        if value not in allowed:
            raise HTTPException(422, f"Choose one of the listed options for {key}.")
        cleaned[key] = value
    return cleaned
