import json
import logging
import os
import threading
import time
from datetime import datetime, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

# Configuration
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(dotenv_path=BASE_DIR / ".env", override=False)

API_KEY = os.getenv("API_FOOTBALL_KEY")
BASE_URL = "https://v3.football.api-sports.io"

DAILY_INTERNAL_LIMIT = 80
MIN_REQUEST_INTERVAL = 6.2
REQUEST_TIMEOUT = 20

QUOTA_FILE = BASE_DIR / "api_football_quota.json"

logger = logging.getLogger("JPRONO.live_api")

# Protection contre les appels simultanés
_request_lock = threading.Lock()
_cache_lock = threading.Lock()

_last_request_time = 0.0
_cache = {}

# Durées du cache, en secondes
CACHE_TTL = {
    "live": 45,
    "statistics": 60,
    "events": 45,
    "fixture": 600,
}

_session = requests.Session()


def _utc_date():
    return datetime.now(timezone.utc).date().isoformat()


def _load_quota():
    """Charge le compteur journalier sans exposer de données sensibles."""
    today = _utc_date()

    try:
        with open(QUOTA_FILE, "r", encoding="utf-8") as file:
            quota = json.load(file)
    except (OSError, ValueError, TypeError):
        quota = {}

    if quota.get("date") != today:
        quota = {
            "date": today,
            "local_used": 0,
            "remote_remaining": None,
        }

    quota.setdefault("local_used", 0)
    quota.setdefault("remote_remaining", None)
    return quota


def _save_quota(quota):
    """Enregistre le compteur de manière atomique."""
    temporary = QUOTA_FILE.with_suffix(".tmp")

    try:
        with open(temporary, "w", encoding="utf-8") as file:
            json.dump(quota, file, indent=2)
            file.flush()
            os.fsync(file.fileno())

        os.replace(temporary, QUOTA_FILE)

    except OSError:
        logger.error("Impossible d'enregistrer le compteur API.")


def get_quota_status():
    """Retourne le compteur local, sans effectuer d'appel API."""
    with _request_lock:
        quota = _load_quota()

        return {
            "date_utc": quota["date"],
            "local_used": quota["local_used"],
            "internal_limit": DAILY_INTERNAL_LIMIT,
            "remote_remaining": quota["remote_remaining"],
        }


def _cache_key(endpoint, params):
    normalized = tuple(sorted(
        (str(key), str(value))
        for key, value in (params or {}).items()
    ))
    return endpoint, normalized


def _get_cached(endpoint, params):
    key = _cache_key(endpoint, params)

    with _cache_lock:
        item = _cache.get(key)

        if item and time.monotonic() - item["time"] < item["ttl"]:
            return item["data"]

    return None


def _set_cached(endpoint, params, data, ttl):
    key = _cache_key(endpoint, params)

    with _cache_lock:
        _cache[key] = {
            "time": time.monotonic(),
            "ttl": ttl,
            "data": data,
        }


def _update_remote_quota(headers, quota):
    """Récupère le quota journalier restant communiqué par API-Football."""
    for header in (
        "x-ratelimit-requests-remaining",
        "X-RateLimit-Requests-Remaining",
        "x-ratelimit-days-remaining",
        "X-RateLimit-Days-Remaining",
    ):
        value = headers.get(header)
        if value is not None:
            try:
                quota["remote_remaining"] = max(0, int(value))
            except (TypeError, ValueError):
                logger.warning("En-tête de quota API-Football invalide.")
            break


def _api_get(endpoint, params=None, cache_name=None):
    """Effectue un appel GET protégé par le quota et le cache."""
    if not API_KEY:
        logger.error("Clé API-Football absente de la configuration.")
        return None

    if cache_name:
        cached = _get_cached(endpoint, params)

        if cached is not None:
            return cached

    global _last_request_time

    with _request_lock:
        quota = _load_quota()

        if quota["local_used"] >= DAILY_INTERNAL_LIMIT:
            logger.warning("Limite quotidienne interne atteinte.")
            return None

        remote_remaining = quota.get("remote_remaining")

        if remote_remaining is not None and remote_remaining <= 0:
            logger.warning("Quota quotidien distant épuisé.")
            return None

        # Respecte la limite de fréquence de l'API.
        elapsed = time.monotonic() - _last_request_time
        if _last_request_time and elapsed < MIN_REQUEST_INTERVAL:
            time.sleep(MIN_REQUEST_INTERVAL - elapsed)

        # Compte l'appel avant son exécution pour éviter les dépassements.
        quota["local_used"] += 1
        _save_quota(quota)

        try:
            # Enregistrer l'heure de départ, même si la connexion échoue.
            _last_request_time = time.monotonic()
            response = _session.get(
                f"{BASE_URL}/{endpoint.lstrip('/')}",
                headers={"x-apisports-key": API_KEY},
                params=params or {},
                timeout=REQUEST_TIMEOUT,
            )

            _last_request_time = time.monotonic()

            _update_remote_quota(response.headers, quota)
            _save_quota(quota)

            response.raise_for_status()
            payload = response.json()

            if not isinstance(payload, dict):
                logger.warning("Réponse API inattendue.")
                return None

            if payload.get("errors"):
                logger.warning("L'API a signalé une erreur.")
                return None

            if not isinstance(payload.get("response"), list):
                logger.warning("Données API incomplètes ou invalides.")
                return None

            if cache_name:
                _set_cached(
                    endpoint,
                    params,
                    payload,
                    CACHE_TTL[cache_name],
                )

            return payload

        except requests.RequestException:
            logger.warning("Échec de communication avec API-Football.")
            return None

        except (ValueError, TypeError):
            logger.warning("Réponse JSON API invalide.")
            return None


def get_live_fixtures():
    """Récupère les matchs actuellement en direct."""
    return _api_get(
        "fixtures",
        params={"live": "all"},
        cache_name="live",
    )


def get_fixture_statistics(fixture_id):
    """Récupère les statistiques d'un match."""
    if not fixture_id:
        return None

    return _api_get(
        "fixtures/statistics",
        params={"fixture": int(fixture_id)},
        cache_name="statistics",
    )


def get_fixture_events(fixture_id):
    """Récupère les événements d'un match."""
    if not fixture_id:
        return None

    return _api_get(
        "fixtures/events",
        params={"fixture": int(fixture_id)},
        cache_name="events",
    )


def get_fixture(fixture_id):
    """Récupère les informations et le score final d'un match."""
    if not fixture_id:
        return None

    return _api_get(
        "fixtures",
        params={"id": int(fixture_id)},
        cache_name="fixture",
    )
