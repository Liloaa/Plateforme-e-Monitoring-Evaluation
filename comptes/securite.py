"""Règles de sécurité des comptes.

RG15 : mot de passe d'au moins 10 caractères, avec lettres et chiffres.
RG16 : 5 échecs (mot de passe ou code) -> compte verrouillé 15 minutes.
RG17 : session fermée après 1 heure d'inactivité (settings).
RG26 : double authentification obligatoire (code TOTP à 6 chiffres, ou code de secours à usage unique).
RG27 : mot de passe temporaire donné par l'administrateur, valable 72 heures, à changer à la première connexion.
"""
import io
import secrets
import string
from datetime import timedelta

import pyotp
import segno
from django.contrib.auth.hashers import check_password, make_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone

from journal.models import Evenement, noter

MAX_ECHECS = 5
DUREE_VERROUILLAGE = timedelta(minutes=15)
VALIDITE_MDP_TEMPORAIRE = timedelta(hours=72)
NB_CODES_SECOURS = 8
EMETTEUR_TOTP = "e-ME UCP"  # sans « & » : mal lu par certaines applications


# --- RG15 : validateur ajouté à AUTH_PASSWORD_VALIDATORS --------------------------------

class LettresEtChiffresValidator:
    def validate(self, password, user=None):
        if not any(c.isalpha() for c in password) or not any(c.isdigit() for c in password):
            raise ValidationError("Le mot de passe doit contenir au moins une lettre et un chiffre.",
                                  code="lettres_et_chiffres")

    def get_help_text(self):
        return "Votre mot de passe doit contenir au moins une lettre et un chiffre."


def generer_mdp_temporaire(user=None):
    alphabet = string.ascii_letters + string.digits
    while True:
        mdp = "".join(secrets.choice(alphabet) for _ in range(10)) + "-" + "".join(secrets.choice(string.digits) for _ in range(2))
        try:
            validate_password(mdp, user)
            return mdp
        except ValidationError:
            continue


def definir_mdp_temporaire(user, mdp):
    validate_password(mdp, user)
    user.set_password(mdp)
    user.doit_changer_mdp = True
    user.expiration_mdp_temporaire = timezone.now() + VALIDITE_MDP_TEMPORAIRE


# --- RG16 : échecs et verrouillage ------------------------------------------------------

def noter_echec(user, request, type_=Evenement.ECHEC):
    """Compte un échec ; au 5e, verrouille le compte 15 minutes. Renvoie True si le compte vient d'être verrouillé."""
    noter(type_, request, utilisateur=user, identifiant=user.username)
    user.nb_echecs += 1
    if user.nb_echecs >= MAX_ECHECS:
        user.nb_echecs = 0
        user.verrouille_jusqua = timezone.now() + DUREE_VERROUILLAGE
        user.save(update_fields=["nb_echecs", "verrouille_jusqua"])
        noter(Evenement.VERROUILLAGE, request, utilisateur=user, identifiant=user.username,
              detail=f"{MAX_ECHECS} échecs : verrouillé jusqu'à {timezone.localtime(user.verrouille_jusqua):%H:%M}")
        return True
    user.save(update_fields=["nb_echecs"])
    return False


def remettre_a_zero(user):
    if user.nb_echecs or user.verrouille_jusqua:
        user.nb_echecs = 0
        user.verrouille_jusqua = None
        user.save(update_fields=["nb_echecs", "verrouille_jusqua"])


# --- RG26 : double authentification ------------------------------------------------------

def nouveau_secret():
    return pyotp.random_base32()


def uri_totp(user, secret):
    return pyotp.TOTP(secret).provisioning_uri(name=user.username, issuer_name=EMETTEUR_TOTP)


def qr_png_base64(texte):
    """QR code en PNG (data URI), sans service extérieur : le secret ne quitte pas le serveur.
    Marge blanche de 4 modules (norme QR) et pixels nets : indispensable pour la lecture par téléphone."""
    import base64
    tampon = io.BytesIO()
    segno.make(texte, error="m").save(tampon, kind="png", scale=8, border=4)
    return "data:image/png;base64," + base64.b64encode(tampon.getvalue()).decode()


def code_valide(secret, code):
    code = (code or "").replace(" ", "")
    return bool(secret) and code.isdigit() and len(code) == 6 and pyotp.TOTP(secret).verify(code, valid_window=1)


def generer_codes_secours(user):
    """Remplace les codes de secours ; renvoie les codes en clair (affichés une seule fois)."""
    codes = ["-".join("".join(secrets.choice(string.digits) for _ in range(4)) for _ in range(2))
             for _ in range(NB_CODES_SECOURS)]
    user.codes_secours = [make_password(c) for c in codes]
    user.save(update_fields=["codes_secours"])
    return codes


def utiliser_code_secours(user, code):
    code = (code or "").strip()
    for i, empreinte in enumerate(user.codes_secours):
        if check_password(code, empreinte):
            user.codes_secours = user.codes_secours[:i] + user.codes_secours[i + 1:]
            user.save(update_fields=["codes_secours"])
            return True
    return False


def verifier_second_facteur(user, code):
    """Code de l'application, ou code de secours (usage unique). Renvoie (ok, 'totp'|'secours'|None)."""
    if code_valide(user.totp_secret, code):
        return True, "totp"
    if "-" in (code or "") and utiliser_code_secours(user, code):
        return True, "secours"
    return False, None
