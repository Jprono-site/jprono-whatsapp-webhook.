
import os
import hmac
import hashlib
import json
import urllib.request
import urllib.error

from flask import Flask, request, Response

app = Flask(__name__)

VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
APP_SECRET = os.getenv("META_APP_SECRET", "")
ACCESS_TOKEN = os.getenv("WHATSAPP_ACCESS_TOKEN", "")
PHONE_NUMBER_ID = os.getenv("WHATSAPP_PHONE_NUMBER_ID", "")

GRAPH_VERSION = "v26.0"

# Evite de repondre deux fois au meme message
SEEN_MESSAGES = set()


@app.get("/")
def home():
    return "JPRONO WhatsApp webhook actif", 200


@app.get("/webhook")
def verify_webhook():
    mode = request.args.get("hub.mode", "")
    token = request.args.get("hub.verify_token", "")
    challenge = request.args.get("hub.challenge", "")

    if (
        mode == "subscribe"
        and VERIFY_TOKEN
        and hmac.compare_digest(token, VERIFY_TOKEN)
    ):
        print("Webhook Meta verifie !", flush=True)
        return Response(challenge, status=200, mimetype="text/plain")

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
