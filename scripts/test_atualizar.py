from unittest import TestCase
from datetime import date, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.error import HTTPError
import json

from atualizar import CODES, DEST, source, validate, refresh, publish, read_current

SEED = json.loads(DEST.read_text(encoding='utf-8'))
DAY = date.fromisoformat(SEED['data'])
RAW = SEED['csv'].encode()

class ValidationTests(TestCase):
    def test_seed(self):
        tab = validate(RAW, DAY)
        self.assertEqual(tab['moedas'], 43)
        self.assertEqual(len(CODES), 43)
        self.assertEqual(tab['csv'], SEED['csv'])
    def test_mixed_dates(self):
        with self.assertRaises(ValueError):
            validate(RAW.replace(DAY.strftime('%d/%m/%Y').encode(), (DAY-timedelta(days=1)).strftime('%d/%m/%Y').encode(), 1), DAY)
    def test_duplicate_and_missing(self):
        first, tail = RAW.split(b'\n',1)
        for raw in (tail, RAW+first+b'\n'):
            with self.assertRaises(ValueError):
                validate(raw, DAY)
    def test_bad_rates(self):
        rows=SEED['csv'].splitlines()
        parts=rows[0].split(';')
        parts[4] = '0,0'
        rows[0]=';'.join(parts)
        with self.assertRaises(ValueError):
            validate('\n'.join(rows).encode(),DAY)
    def test_unavailable_preserves(self):
        with TemporaryDirectory() as td:
            p = Path(td)/'data.json'
            publish(SEED,p)
            before=p.read_bytes()
            def missing(d):
                raise HTTPError(source(d),403,'forbidden',{},None)
            with self.assertRaises(RuntimeError):
                refresh(p,fetch=missing,now=DAY+timedelta(days=1))
            self.assertEqual(p.read_bytes(),before)
    def test_missing_today_fallback(self):
        with TemporaryDirectory() as td:
            p = Path(td)/'data.json'
            def fetch(d):
                if d==DAY:return RAW
                raise HTTPError(source(d),404,'missing',{},None)
            self.assertIn('43 moedas',refresh(p,fetch=fetch,now=DAY+timedelta(days=1)))
            self.assertEqual(read_current(p)['data'],DAY.isoformat())
    def test_invalid_never_overwrites(self):
        with TemporaryDirectory() as td:
            p=Path(td)/'data.json';publish(SEED,p);before=p.read_bytes()
            with self.assertRaises(ValueError):
                refresh(p,fetch=lambda _:b'not csv',now=DAY+timedelta(days=1))
            self.assertEqual(p.read_bytes(),before)
