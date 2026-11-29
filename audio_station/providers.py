import re
from urllib.parse import urlsplit


PROVIDERS = {
    "youtube": ("YouTube", "https://www.youtube.com/", {"youtube.com", "www.youtube.com", "youtu.be"}),
    "youtube-music": ("YouTube Music", "https://music.youtube.com/", {"music.youtube.com"}),
    "apple-music": ("Apple Music", "https://music.apple.com/fr/browse", {"music.apple.com"}),
}


def provider_url(provider, value=""):
    if provider not in PROVIDERS:
        raise ValueError("Service audio inconnu.")
    _, default, domains = PROVIDERS[provider]
    value = value.strip()
    if not value:
        return default
    if len(value) > 2048 or re.search(r"[\s\\\x00-\x1f\x7f]", value):
        raise ValueError("Lien de lecture invalide.")
    parsed = urlsplit(value)
    if parsed.scheme != "https" or parsed.netloc.lower() not in domains:
        raise ValueError("Collez un lien HTTPS du service sélectionné.")
    return value
