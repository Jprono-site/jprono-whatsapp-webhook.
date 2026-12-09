

import os
import hmac
import hashlib
import json
from flask import Flask, request, Response

app = Flask(__name__)

VERIFY_TOKEN = os.getenv("WHATSAPP_VERIFY_TOKEN", "")
APP_SECRET = os.getenv("META_APP_SECRET", "")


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
        and hmac.compare_digest(token.encode("utf-8"), VERIFY_TOKEN.encode("utf-8"))
    ):
        print("Webhook Meta vérifié !", flush=True)
        return Response(challenge, status=200, mimetype="text/plain")

    return Response("Forbidden", status=403)


@app.post("/webhook")
def receive_webhook():
    if not APP_SECRET:
        return Response("Secret Meta non configuré", status=503)

    body = request.get_data()
    signature = request.headers.get("X-Hub-Signature-256", "")
    expected = "sha256=" + hmac.new(
        APP_SECRET.encode(), body, hashlib.sha256
    ).hexdigest()

    if not hmac.compare_digest(signature, expected):
        return Response("Invalid signature", status=401)

    try:
        data = json.loads(body)

        for entry in data.get("entry", []):
            for change in entry.get("changes", []):
                value = change.get("value", {})

                for msg in value.get("messages", []):
                    print(
                        "MESSAGE WHATSAPP | De:",
                        msg.get("from"),
                        "| Type:",
                        msg.get("type"),
                        "| Texte:",
                        msg.get("text", {}).get("body", ""),
                        flush=True
                    )

    except Exception as error:
        print("Erreur de traitement:", str(error), flush=True)

    return Response("EVENT_RECEIVED", status=200)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 10000))
    app.run(host="0.0.0.0", port=port)
