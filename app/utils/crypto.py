#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Chiffrement des exports

- Code aléatoire fait de mots courants (ex: pomme-feutre-porte-nuage-sentier) ou code choisi
- Clé dérivée du code avec scrypt (lent volontairement, pour freiner les essais en masse)
- Chiffrement AES-256-GCM : le fichier est à la fois confidentiel et protégé contre la modification

Format du fichier chiffré : MAGIC | sel (16 octets) | nonce (12 octets) | données chiffrées + tag
Nécessite le paquet « cryptography » (pip install cryptography).
"""

import math
import os
import secrets
import unicodedata
from typing import List

from app.utils.wordlist import WORDS

MAGIC = b'ITENC1\n'
SALT_LEN, NONCE_LEN = 16, 12
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2 ** 16, 8, 1
MIN_CUSTOM_LENGTH = 8


class CryptoUnavailable(Exception):
    """Le paquet 'cryptography' n'est pas installé"""


class WrongPassphrase(Exception):
    """Mauvais code ou fichier modifié"""


def _load():
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        from cryptography.hazmat.primitives.kdf.scrypt import Scrypt
        return AESGCM, Scrypt
    except ImportError as e:
        raise CryptoUnavailable(
            "Le chiffrement nécessite le paquet « cryptography ». Installez-le avec : pip install cryptography"
        ) from e


def generate_passphrase(words: int = 5, separator: str = '-') -> str:
    """Code aléatoire (générateur cryptographique) fait de mots courants"""
    return separator.join(secrets.choice(WORDS) for _ in range(max(1, words)))


def passphrase_bits(words: int = 5) -> float:
    """Force approximative d'un code aléatoire de n mots (en bits)"""
    return words * math.log2(len(WORDS))


def custom_passphrase_problem(passphrase: str) -> str:
    """Renvoie un message si le code choisi est trop faible, sinon ''"""
    if len(passphrase) < MIN_CUSTOM_LENGTH:
        return f"Le code doit contenir au moins {MIN_CUSTOM_LENGTH} caractères."
    if len(set(passphrase)) < 4:
        return "Ce code est trop répétitif."
    return ''


def _derive_key(passphrase: str, salt: bytes) -> bytes:
    _, Scrypt = _load()
    kdf = Scrypt(salt=salt, length=32, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P)
    return kdf.derive(unicodedata.normalize('NFKC', passphrase).encode('utf-8'))


def is_encrypted(data: bytes) -> bool:
    return data.startswith(MAGIC)


def encrypt_bytes(data: bytes, passphrase: str) -> bytes:
    AESGCM, _ = _load()
    salt, nonce = os.urandom(SALT_LEN), os.urandom(NONCE_LEN)
    key = _derive_key(passphrase, salt)
    return MAGIC + salt + nonce + AESGCM(key).encrypt(nonce, data, MAGIC)


def _candidates(passphrase: str) -> List[str]:
    """Variantes tolérantes (espaces en trop, majuscules, espaces au lieu de tirets)"""
    base = passphrase.strip()
    variants = [passphrase, base, '-'.join(base.lower().split()), base.lower()]
    seen, result = set(), []
    for v in variants:
        if v and v not in seen:
            seen.add(v)
            result.append(v)
    return result


def decrypt_bytes(blob: bytes, passphrase: str) -> bytes:
    AESGCM, _ = _load()
    if not is_encrypted(blob) or len(blob) < len(MAGIC) + SALT_LEN + NONCE_LEN + 16:
        raise ValueError("Ce fichier n'est pas un export chiffré valide.")
    offset = len(MAGIC)
    salt = blob[offset:offset + SALT_LEN]
    nonce = blob[offset + SALT_LEN:offset + SALT_LEN + NONCE_LEN]
    ciphertext = blob[offset + SALT_LEN + NONCE_LEN:]
    for candidate in _candidates(passphrase):
        try:
            key = _derive_key(candidate, salt)
            return AESGCM(key).decrypt(nonce, ciphertext, MAGIC)
        except Exception:
            continue
    raise WrongPassphrase("Code incorrect (ou fichier modifié).")
