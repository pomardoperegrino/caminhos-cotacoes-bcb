"""Republish a verified BCB daily closing bulletin. No personal data or API keys."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import re
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zoneinfo import ZoneInfo

CODES = frozenset("USD EUR CHF GBP CAD AUD JPY DKK NOK SEK CNY NZD ARS UYU PYG CLP COP PEN MXN BOB CRC DOP GTQ HNL CZK PLN HUF RON ISK TRY ILS AED SAR QAR EGP MAD ZAR INR KRW SGD HKD THB IDR".split())
BASE = "https://www4.bcb.gov.br/Download/fechamento/"
MAX_BYTES = 1_000_000
DEST = Path(__file__).resolve().parents[1] / "data" / "fechamento.json"

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

def today():
    return datetime.now(ZoneInfo("America/Sao_Paulo")).date()

def source(day):
    return BASE + day.strftime("%Y%m%d") + ".csv"

def number(value):
    if not re.fullmatch(r"\d+(?:\.\d{3})*(?:,\d+)?", value):
        raise ValueError("Número fora do padrão PTAX")
    d = Decimal(value.replace(".", "").replace(",", "."))
    if not d.is_finite() or d <= 0:
        raise ValueError("Taxa não positiva")
    return d

def validate(raw, day):
    if not 0 < len(raw) <= MAX_BYTES:
        raise ValueError("Arquivo vazio ou excessivo")
    rows = {}
    for raw_row in csv.reader(io.StringIO(raw.decode("utf-8-sig")), delimiter=";"):
        row = [c.strip() for c in raw_row]
        if len(row) < 4 or row[3] not in CODES:
            continue
        if len(row) != 8:
            raise ValueError("Linha incompleta")
        dt, identifier, kind, code, buy, sell, par_buy, par_sell = row
        if code in rows or dt != day.strftime("%d/%m/%Y") or not re.fullmatch(r"\d{1,4}", identifier) or kind not in {"A", "B"}:
            raise ValueError("Data, moeda, tipo ou código inválido")
        if number(sell) < number(buy):
            raise ValueError("Venda menor que compra")
        number(par_buy)
        number(par_sell)
        rows[code] = row
    if set(rows) != CODES:
        raise ValueError("Boletim incompleto: faltam moedas")
    subset = "\n".join(";".join(rows[c]) for c in sorted(CODES)) + "\n"
    return {
        "schema": 1,
        "data": day.isoformat(),
        "fonte": source(day),
        "moedas": len(CODES),
        "sha256_boletim": hashlib.sha256(raw).hexdigest(),
        "csv": subset,
    }

def obtain(day):
    request = Request(source(day), headers={"Accept": "text/csv, text/plain, application/octet-stream", "User-Agent": "Caminhos-Descobertas/1.0 (+public BCB closing bulletin)"})
    with build_opener(NoRedirect).open(request, timeout=15) as response:
        if response.status != 200 or response.geturl() != source(day):
            raise ValueError("Resposta ou endereço inesperado")
        return response.read(MAX_BYTES + 1)

def read_current(dest):
    if not dest.exists():
        return None
    data = json.loads(dest.read_text(encoding="utf-8"))
    day = date.fromisoformat(data["data"])
    verified = validate(data["csv"].encode(), day)
    if data.get("schema") != 1 or data.get("fonte") != source(day) or data.get("moedas") != len(CODES) or verified["csv"] != data["csv"] or not re.fullmatch(r"[0-9a-f]{64}", data.get("sha256_boletim", "")) or day > today():
        raise ValueError("Tabela existente inválida")
    return data

def publish(table, dest):
    current = read_current(dest)
    if current and table["data"] < current["data"]:
        raise ValueError("Recusa a substituir dados por um fechamento anterior")
    if table == current:
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    tmp.write_text(json.dumps(table, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(dest)
    return True

def refresh(dest=DEST, fetch=obtain, now=None):
    now = now or today()
    current = read_current(dest)
    for i in range(7):
        day = now - timedelta(days=i)
        if day.weekday() >= 5:
            continue
        if current and day.isoformat() < current["data"]:
            return "Sem boletim mais recente; tabela anterior mantida."
        try:
            raw = fetch(day)
        except HTTPError as exc:
            if exc.code == 404:  # Boletim ainda não publicado ou feriado.
                continue
            raise RuntimeError(f"Consulta recusada ou indisponível: HTTP {exc.code}") from None
        # A bad/incomplete bulletin never overwrites the previous successful file.
        table = validate(raw, day)
        changed = publish(table, dest)
        return f"{'Atualizado' if changed else 'Já atualizado'}: {day.isoformat()} · 43 moedas."
    if current:
        return "Sem boletim recente; tabela anterior mantida."
    raise RuntimeError("Nenhum boletim completo encontrado nos últimos sete dias")

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dest", type=Path, default=DEST)
    args = parser.parse_args()
    try:
        print(refresh(args.dest))
        return 0
    except Exception as exc:
        print(f"Não foi publicada uma nova tabela: {exc}", file=sys.stderr)
        return 1

if __name__ == "__main__":
    sys.exit(main())
