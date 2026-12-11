
import os
import hmac
import hashlib
import json
import urllib.request
import urllib.error
from datetime import datetime
from zoneinfo import ZoneInfo

from flask import Flask, request, Response

from sports import get_matches
from analysis import analyze_match

app = Flask(__name__)

VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
APP_SECRET = os.getenv("META_APP_SECRET", "")
ACCESS_TOKEN = os.getenv("WHATSAPP_ACCESS_TOKEN", "")
PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")

GRAPH_VERSION = "v26.0"
TIMEZONE = ZoneInfo("Africa/Ouagadougou")
SEEN_MESSAGES = set()


@app.get("/")
def home():
    return "JPRONO WhatsApp webhook actif", 200


@app.get("/webhook")
def verify_webhook():
    mode = request.args.get("hub.mode", "")
    token = request.args.get("hub.verify_token", "")
    challenge = request.args.get("hub.challenge", "")

    if mode == "subscribe" and VERIFY_TOKEN and hmac.compare_digest(token, VERIFY_TOKEN):
        print("Webhook Meta verifie !", flush=True)
        return Response(challenge, status=200, mimetype="text/plain")

    return Response("Forbidden", status=403)


def envoyer_message_whatsapp(destinataire, texte):
    if not ACCESS_TOKEN or not PHONE_NUMBER_ID:
        print("ERREUR : jeton ou identifiant du numero absent", flush=True)
        return False

    url = f"https://graph.facebook.com/{GRAPH_VERSION}/{PHONE_NUMBER_ID}/messages"

    contenu = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": destinataire,
        "type": "text",
        "text": {"body": texte[:4000]}
    }

    donnees = json.dumps(contenu).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=donnees,
        headers={
            "Authorization": f"Bearer {ACCESS_TOKEN}",
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=20) as reponse:
            resultat = reponse.read().decode("utf-8")
            print("REPONSE WHATSAPP ENVOYEE :", resultat, flush=True)
            return True

    except urllib.error.HTTPError as erreur:
        detail = erreur.read().decode("utf-8", errors="replace")
        print("ERREUR META :", erreur.code, detail, flush=True)
        return False

    except Exception as erreur:
        print("ERREUR ENVOI :", str(erreur), flush=True)
        return False


def obtenir_matchs():
    return get_matches(1)


def formater_matchs():
    matches = obtenir_matchs()

    if not matches:
        return ["⚽ Aucun match disponible aujourd'hui et demain."]

    lignes = ["⚽ MATCHS JPRONO", ""]

    for match in matches[:12]:
        try:
            dt = datetime.fromisoformat(
                match["utcDate"].replace("Z", "+00:00")
            ).astimezone(TIMEZONE)

            domicile = match.get("homeTeam", {}).get("name", "Équipe domicile")
            exterieur = match.get("awayTeam", {}).get("name", "Équipe extérieure")
            competition = match.get("competition", {}).get("name", "Compétition")

            bloc = (
                f"🏆 {competition}\n"
                f"🕒 {dt.strftime('%d/%m à %H:%M')}\n"
                f"⚽ {domicile} - {exterieur}"
            )

            lignes.append(bloc)
            lignes.append("")

        except Exception as erreur:
            print("Erreur formatage match :", str(erreur), flush=True)

    texte = "\n".join(lignes)

    # Découpage en messages compatibles avec WhatsApp.
    return [
        texte[i:i + 3500]
        for i in range(0, len(texte), 3500)
    ]


def formater_analyse(match, resultat):
    if not isinstance(resultat, dict):
        return (
            f"⚽ {match.get('homeTeam', {}).get('name', 'Équipe domicile')} "
            f"🆚 {match.get('awayTeam', {}).get('name', 'Équipe extérieure')}\n"
            f"{resultat}"
        )

    domicile = resultat.get("home", "Équipe domicile")
    exterieur = resultat.get("away", "Équipe extérieure")
    stats_dom = resultat.get("home_stats", {})
    stats_ext = resultat.get("away_stats", {})
    marches = resultat.get("markets", {})

    date_match = ""
    try:
        dt = datetime.fromisoformat(
            match["utcDate"].replace("Z", "+00:00")
        ).astimezone(TIMEZONE)
        date_match = f"🗓️ {dt.strftime('%d/%m/%Y à %H:%M')}\n"
    except Exception:
        pass

    texte = [
        "⚽ JPRONO — ANALYSE",
        "",
        f"{domicile} 🆚 {exterieur}",
        date_match,
        "📊 STATISTIQUES RÉCENTES",
        f"Victoires : {stats_dom.get('wins', '—')} / {stats_ext.get('wins', '—')}",
        f"Nuls : {stats_dom.get('draws', '—')} / {stats_ext.get('draws', '—')}",
        f"Défaites : {stats_dom.get('losses', '—')} / {stats_ext.get('losses', '—')}",
        f"Buts marqués : {stats_dom.get('goals_for', '—')} / {stats_ext.get('goals_for', '—')}",
        f"Buts encaissés : {stats_dom.get('goals_against', '—')} / {stats_ext.get('goals_against', '—')}",
        "",
        "🎯 PRONOSTICS PAR MARCHÉ"
    ]

    noms = [
        ("double_chance", "Double chance"),
        ("over_15", "Total buts +1,5"),
        ("over_25", "Total buts +2,5"),
        ("btts", "Les deux équipes marquent")
    ]

    for cle, nom in noms:
        marche = marches.get(cle, {})
        if isinstance(marche, dict):
            selection = marche.get("selection", "—")
            probabilite = marche.get("probability", "—")
            texte.append(f"• {nom} : {selection} — {probabilite} %")

    if marches.get("expected_home_goals") is not None:
        texte.extend([
            "",
            "⚽ BUTS ATTENDUS",
            f"{domicile} : {marches.get('expected_home_goals')}",
            f"{exterieur} : {marches.get('expected_away_goals')}"
        ])

    texte.extend([
        "",
        "⚠️ Estimations statistiques indicatives. Aucun résultat garanti.",
        "",
        "JPRONO — ANALYSE & PRONOSTICS"
    ])

    return "\n".join(str(element) for element in texte if element is not None)


def traiter_matchs(destinataire):
    try:
        envoyer_message_whatsapp(
            destinataire,
            "Recherche des matchs JPRONO en cours... ⚽"
        )

        messages = formater_matchs()

        for message in messages:
            envoyer_message_whatsapp(destinataire, message)

    except Exception as erreur:
        print("ERREUR MATCHS :", str(erreur), flush=True)
        envoyer_message_whatsapp(
            destinataire,
            "Impossible de récupérer les matchs pour le moment. Réessaie plus tard."
        )


def traiter_analyses(destinataire):
    try:
        envoyer_message_whatsapp(
            destinataire,
            "Préparation des analyses JPRONO... ⚽"
        )

        matches = obtenir_matchs()

        if not matches:
            envoyer_message_whatsapp(
                destinataire,
                "Aucun match disponible pour les analyses aujourd'hui et demain."
            )
            return

        nombre_envoye = 0

        for match in matches[:3]:
            try:
                resultat = analyze_match(match)
                message = formater_analyse(match, resultat)
                envoyer_message_whatsapp(destinataire, message)
                nombre_envoye += 1

            except Exception as erreur:
                print("ERREUR ANALYSE :", str(erreur), flush=True)

        if nombre_envoye == 0:
            envoyer_message_whatsapp(
                destinataire,
                "Les analyses sont temporairement indisponibles. Réessaie plus tard."
            )

    except Exception as erreur:
        print("ERREUR ANALYSES :", str(erreur), flush=True)
        envoyer_message_whatsapp(
            destinataire,
            "Impossible de préparer les analyses pour le moment."
        )


def traiter_message(destinataire, texte):
    commande = texte.strip().lower()

    if commande in ("matchs", "match", "matchs du jour", "📅 matchs du jour"):
        traiter_matchs(destinataire)

    elif commande in (
        "analyse", "analyses", "pronostics", "⚽ pronostics", "📊 analyses"
    ):
        traiter_analyses(destinataire)

    elif commande in ("bonjour", "salut", "bonsoir", "hello", "hi"):
        envoyer_message_whatsapp(
            destinataire,
            "Bonjour ! Bienvenue chez JPRONO. 👋\n\n"
            "Voici ce que je peux faire :\n"
            "⚽ Écris MATCHS pour voir les rencontres.\n"
            "📊 Écris ANALYSE pour recevoir les analyses et pronostics."
        )

    else:
        envoyer_message_whatsapp(
            destinataire,
            "Bienvenue chez JPRONO ! 👋\n\n"
            "Écris simplement :\n"
            "⚽ MATCHS — pour voir les rencontres.\n"
            "📊 ANALYSE — pour recevoir les pronostics statistiques."
        )


@app.post("/webhook")
def receive_webhook():
    if not APP_SECRET:
        return Response("Secret Meta non configure", status=503)

    body = request.get_data()
    signature = request.headers.get("X-Hub-Signature-256", "")

    expected = "sha256=" + hmac.new(
        APP_SECRET.encode(),
        body,
        hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(signature, expected):
        return Response("Invalid signature", status=401)

    try:
        data = json.loads(body)

        for entry in data.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})

                for msg in value.get("messages", []):
                    message_id = msg.get("id", "")
                    expediteur = msg.get("from", "")

                    if not message_id or not expediteur:
                        continue

                    if message_id in SEEN_MESSAGES:
                        continue

                    SEEN_MESSAGES.add(message_id)

                    if len(SEEN_MESSAGES) > 5000:
                        SEEN_MESSAGES.clear()
                        SEEN_MESSAGES.add(message_id)

                    print(
                        "MESSAGE WHATSAPP | De:",
                        expediteur,
                        "| Type:",
                        msg.get("type"),
                        "| Texte:",
                        msg.get("text", {}).get("body", ""),
                        flush=True
                    )

                    if msg.get("type") == "text":
                        texte = msg.get("text", {}).get("body", "")
                        traiter_message(expediteur, texte)

                    else:
                        envoyer_message_whatsapp(
                            expediteur,
                            "Merci pour ton message ! 👋\n"
                            "Écris MATCHS ou ANALYSE pour utiliser JPRONO."
                        )

    except Exception as erreur:
        print("ERREUR DE TRAITEMENT :", str(erreur), flush=True)

    return Response("EVENT_RECEIVED", status=200)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
 Response(challenge, status=200, mimetype="text/plain")

    return Response("Forbidden", status=403)


def envoyer_message_whatsapp(destinataire, texte):
    if not ACCESS_TOKEN or not PHONE_NUMBER_ID:
        print("ERREUR : jeton ou identifiant du numero absent", flush=True)
        return False

    url = (
        f"https://graph.facebook.com/{GRAPH_VERSION}/"
        f"{PHONE_NUMBER_ID}/messages"
    )

    contenu = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": destinataire,
        "type": "text",
        "text": {"body": texte}
    }

    donnees = json.dumps(contenu).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=donnees,
        headers={
            "Authorization": f"Bearer {ACCESS_TOKEN}",
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:
        with urllib.request.urlopen(req, timeout=20) as reponse:
            resultat = reponse.read().decode("utf-8")
            print("REPONSE WHATSAPP ENVOYEE :", resultat, flush=True)
            return True

    except urllib.error.HTTPError as erreur:
        detail = erreur.read().decode("utf-8", errors="replace")
        print("ERREUR META :", erreur.code, detail, flush=True)
        return False

    except Exception as erreur:
        print("ERREUR ENVOI :", str(erreur), flush=True)
        return False


@app.post("/webhook")
def receive_webhook():
    if not APP_SECRET:
        return Response("Secret Meta non configure", status=503)

    body = request.get_data()
    signature = request.headers.get("X-Hub-Signature-256", "")

    expected = "sha256=" + hmac.new(
        APP_SECRET.encode(),
        body,
        hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(signature, expected):
        return Response("Invalid signature", status=401)

    try:
        data = json.loads(body)

        for entry in data.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})

                for msg in value.get("messages", []):
                    message_id = msg.get("id", "")
                    expediteur = msg.get("from", "")

                    if not message_id or not expediteur:
                        continue

                    if message_id in SEEN_MESSAGES:
                        continue

                    SEEN_MESSAGES.add(message_id)

                    print(
                        "MESSAGE WHATSAPP | De:",
                        expediteur,
                        "| Type:",
                        msg.get("type"),
                        "| Texte:",
                        msg.get("text", {}).get("body", ""),
                        flush=True
                    )

                    if msg.get("type") == "text":
                        texte_reponse = (
                            "Bonjour ! Bienvenue chez JPRONO. 👋\n\n"
                            "Merci de nous avoir contactes.\n"
                            "Comment pouvons-nous vous aider ?"
                        )
                    else:
                        texte_reponse = (
                            "Merci pour votre message ! "
                            "Bienvenue chez JPRONO. 👋"
                        )

                    envoyer_message_whatsapp(
                        expediteur,
                        texte_reponse
                    )

    except Exception as erreur:
        print("ERREUR DE TRAITEMENT :", str(erreur), flush=True)

    return Response("EVENT_RECEIVED", status=200)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
