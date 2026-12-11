import os
from PIL import Image, ImageDraw, ImageFont
from datetime import datetime
from zoneinfo import ZoneInfo

LARGEUR, HAUTEUR = 2160, 1080

def choisir_mon_conseil(result):
    markets = result.get("markets", {})
    ordre = [
        ("Double chance", "double_chance"),
        ("Total de buts", "over_15"),
        ("Total de buts", "over_25"),
        ("Les deux équipes marquent", "btts"),
    ]

    choix = []
    for label, cle in ordre:
        market = markets.get(cle)
        if not isinstance(market, dict):
            continue
        selection = market.get("selection")
        probability = market.get("probability")
        if selection and isinstance(probability, (int, float)):
            choix.append({
                "label": label,
                "selection": selection,
                "probability": probability
            })

    return max(choix, key=lambda x: x["probability"]) if choix else None


def generer_carte_conseil(match, result, chemin="test.png"):
    conseil = choisir_mon_conseil(result)
    if not conseil:
        raise ValueError("Aucun marché valide pour créer la carte.")

    image = Image.new("RGB", (LARGEUR, HAUTEUR), "#F3F4F6")
    draw = ImageDraw.Draw(image)

    polices_normales = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
    ]
    polices_grasses = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
    ]

    def font(taille, gras=False):
        candidates = polices_grasses if gras else polices_normales
        for chemin_police in candidates:
            if os.path.isfile(chemin_police):
                return ImageFont.truetype(chemin_police, taille)
        return ImageFont.load_default()

    # Carte principale
    draw.rounded_rectangle(
        (60, 60, 2100, 1020),
        radius=56,
        fill="#F0FAF4",
        outline="#22C55E",
        width=8
    )

    # Grand cadre blanc arrondi autour de tout le contenu
    draw.rounded_rectangle(
        (100, 120, 2060, 960),
        radius=42,
        fill="#FFFFFF",
        outline="#E5E7EB",
        width=4
    )

    # Filets dorés en haut et en bas
    for y in (105, 975):
        for x in range(180, 1980):
            distance = abs(x - 1080) / 900
            intensite = max(0, int(255 * (1 - distance)))
            couleur = (250, 204, 21, intensite)
            draw.line((x, y, x, y + 2), fill="#FACC15" if intensite > 100 else "#E8E8D0", width=2)

    def centrer(texte, y, police_texte, couleur):
        boite = draw.textbbox((0, 0), texte, font=police_texte)
        largeur = boite[2] - boite[0]
        draw.text(((LARGEUR - largeur) / 2, y), texte, font=police_texte, fill=couleur)

    # En-tête
    centrer("JPRONO  |  ANALYSE SPORTIVE", 155, font(42, True), "#64748B")
    centrer("MON CONSEIL", 250, font(76, True), "#16A34A")

    domicile = str(result.get("home") or match.get("homeTeam", {}).get("name") or "Équipe domicile")
    exterieur = str(result.get("away") or match.get("awayTeam", {}).get("name") or "Équipe extérieure")
    affiche = f"{domicile}  VS  {exterieur}"

    # Réduire la police si l'affiche est longue
    taille = 58
    while taille > 34 and draw.textbbox((0, 0), affiche, font=font(taille, True))[2] > 1850:
        taille -= 2
    centrer(affiche, 385, font(taille, True), "#111827")

    centrer(conseil["selection"].upper(), 535, font(82, True), "#111827")

    # Pastille de probabilité
    draw.rounded_rectangle(
        (620, 690, 1540, 830),
        radius=45,
        fill="#16A34A"
    )
    centrer(f"PROBABILITÉ ESTIMÉE : {conseil['probability']} %", 730, font(38, True), "#FFFFFF")

    date_publication = datetime.now(ZoneInfo("Africa/Ouagadougou")).strftime("%d/%m/%Y à %H:%M")
    draw.text((135, 905), f"Publication : {date_publication}", font=font(28), fill="#64748B")
    draw.text((1710, 900), "JPRONO", font=font(42, True), fill="#16A34A")

    image = image.resize((1080, 540), Image.Resampling.LANCZOS)
    image.save(chemin, "PNG", optimize=True)
    return conseil


if __name__ == "__main__":
    match = {
        "homeTeam": {"name": "ÉQUIPE DOMICILE"},
        "awayTeam": {"name": "ÉQUIPE EXTÉRIEURE"}
    }
    result = {
        "home": "ÉQUIPE DOMICILE",
        "away": "ÉQUIPE EXTÉRIEURE",
        "markets": {
            "double_chance": {"selection": "1X", "probability": 72},
            "over_15": {"selection": "+1,5 BUT", "probability": 81},
            "over_25": {"selection": "+2,5 BUT", "probability": 64},
            "btts": {"selection": "OUI", "probability": 58}
        }
    }

    conseil = generer_carte_conseil(match, result, "test.png")
    print("Carte créée : test.png")
    print("Dimensions : 1080 x 540")
    print("Mon conseil :", conseil["selection"], "-", conseil["probability"], "%")
