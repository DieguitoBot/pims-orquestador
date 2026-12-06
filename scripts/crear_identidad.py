"""Genera un archivo NUEVO de identidad; no imprime ni almacena contraseña en claro."""
import argparse
import getpass
import hashlib
import json
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("usuario")
    parser.add_argument("--role", choices=["viewer", "operator", "admin"], default="viewer")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    password = getpass.getpass("Contraseña local (mínimo 16 caracteres): ")
    if len(password) < 16 or password != getpass.getpass("Repetir: "):
        parser.error("La contraseña no cumple el mínimo o no coincide")
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=16384, r=8, p=1).hex()
    fd = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump({args.usuario: {"role":args.role, "password_hash":salt.hex()+":"+digest}}, f)
    print("Archivo de identidad creado. No versionarlo.")


if __name__ == "__main__":
    main()
