"""Confere as cópias de preservação já extraídas com o manifesto da primeira coleta."""

from pathlib import Path
import argparse, hashlib, csv


def verificar(raiz):
    erros = 0
    ausentes = 0
    ok = 0
    with (raiz / "manifesto_arquivos.csv").open(
        encoding="utf-8-sig", newline=""
    ) as arq:
        for row in csv.DictReader(arq, delimiter=";"):
            f = (raiz / row["caminho"]).resolve()
            if not f.is_relative_to((raiz / "arquivo-rr").resolve()):
                raise ValueError("Caminho inválido no manifesto")
            if not f.is_file():
                ausentes += 1
                continue
            with f.open("rb") as fonte:
                if hashlib.file_digest(fonte, "sha256").hexdigest() != row["sha256"]:
                    print("Divergente", row["caminho"])
                    erros += 1
                else:
                    ok += 1
    print("Confere", ok, "| Ausente", ausentes, "| Divergente", erros)
    return 1 if erros else 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raiz", type=Path, default=Path("."))
    raise SystemExit(verificar(parser.parse_args().raiz))
