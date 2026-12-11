import os
import requests
from datetime import date, timedelta
from dotenv import load_dotenv

load_dotenv()

API_KEY = os.getenv("FOOTBALL_DATA_TOKEN")

COMPETITIONS = [
    "BSA", "ELC", "PL", "CL", "EC", "FL1",
    "BL1", "SA", "DED", "PPL", "CLI", "PD", "WC"
]

def get_matches(days=1):
    if not API_KEY:
        raise RuntimeError("Clé API introuvable dans .env")

    today = date.today()
    params = {
        "competitions": ",".join(COMPETITIONS),
        "dateFrom": today.isoformat(),
        "dateTo": (today + timedelta(days=days)).isoformat()
    }

    response = requests.get(
        "https://api.football-data.org/v4/matches",
        headers={"X-Auth-Token": API_KEY},
        params=params,
        timeout=30
    )

    response.raise_for_status()
    return response.json().get("matches", [])


def get_live_matches():
    if not API_KEY:
        raise RuntimeError("Clé API introuvable dans .env")

    response = requests.get(
        "https://api.football-data.org/v4/matches",
        headers={"X-Auth-Token": API_KEY},
        params={
            "competitions": ",".join(COMPETITIONS),
            "status": "IN_PLAY,PAUSED"
        },
        timeout=30
    )

    response.raise_for_status()
    return response.json().get("matches", [])

if __name__ == "__main__":
    try:
        matches = get_matches(days=1)
        print("Nombre de matchs trouvés :", len(matches))

        for match in matches:
            print(
                match["utcDate"],
                "|",
                match["competition"]["name"],
                "|",
                match["homeTeam"]["name"],
                "vs",
                match["awayTeam"]["name"]
            )
    except Exception as error:
        print("Erreur :", error)


def get_finished_matches(match_date=None):
    if not API_KEY:
        raise RuntimeError("Clé API introuvable dans .env")

    target_date = match_date or date.today().isoformat()

    response = requests.get(
        "https://api.football-data.org/v4/matches",
        headers={"X-Auth-Token": API_KEY},
        params={
            "competitions": ",".join(COMPETITIONS),
            "dateFrom": target_date,
            "dateTo": target_date,
            "status": "FINISHED"
        },
        timeout=30
    )
    response.raise_for_status()
    return response.json().get("matches", [])


def get_tomorrow_matches():
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    matches = get_matches(3)

    return [
        match for match in matches
        if match.get("utcDate", "")[:10] == tomorrow
    ]

def get_matches_by_ids(match_ids):
    """Récupère les matchs suivis par identifiants en une requête."""
    if not API_KEY:
        raise RuntimeError("Clé API introuvable dans .env")

    ids = sorted({
        str(match_id)
        for match_id in match_ids
        if match_id is not None
    })

    if not ids:
        return []

    response = requests.get(
        "https://api.football-data.org/v4/matches",
        headers={"X-Auth-Token": API_KEY},
        params={"ids": ",".join(ids)},
        timeout=30
    )
    response.raise_for_status()
    return response.json().get("matches", [])

