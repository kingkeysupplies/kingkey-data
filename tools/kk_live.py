#!/usr/bin/env python3
"""Builds data/live.json: today's prices, promos and stock indicators for the Kingkey online price list.

Inputs are MoneyWorks exports saved to files by the daily task (see tools/DAILY.md):
  --products  product export: code, sellpricee, selldiscountmode, selldiscount, stockonhand (tab separated, header row)
  --orders    open sales order XML pages (type SOC, ordershipped<ordertotal), one or more files
  --sales     server-side Analyse output (code <tab> qty), one or more files covering the last ~3 months
  --since     first day covered by the sales files (yyyy-mm-dd)
The result is encrypted to the public key in keys/pub.txt (ECDH P-256 + AES-256-GCM), so only the
price list page (which holds the password-locked private key) can read it. No password is needed here.

Stock indicator: available = on hand - still owed on open sales orders.
  3 out of stock (available <= 0) - can still be ordered, goes on backorder
  2 low stock    (available <= 2 weeks of average sales, or <= 2 units for slow sellers)
  1 in stock
Promos: products with sell discount mode 3 ("by product") get price x (1 - discount%), rounded half-up,
until the end date in tools/promo.json. Prices are the Electric2 level (sellpricee).
"""
import argparse, base64, datetime as dt, gzip, json, os, re, sys
from decimal import Decimal, ROUND_HALF_UP
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
b64 = lambda b: base64.b64encode(b).decode()
num = lambda s: float(s) if s not in ('', None) else 0.0


def money(v):
    return float(Decimal(str(v)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP))


def read_products(path):
    rows = {}
    with open(path, encoding='utf-8', errors='replace') as f:
        head = None
        for line in f:
            parts = line.rstrip('\r\n').split('\t')
            if head is None:
                head = [h.strip('[]').lower() for h in parts]
                continue
            if len(parts) < 5:
                continue
            r = dict(zip(head, parts))
            rows[r['code']] = r
    return rows


def read_orders(paths):
    owed = {}
    for p in paths:
        t = open(p, encoding='utf-8', errors='replace').read()
        for d in re.findall(r'<detail>(.*?)</detail>', t, re.S):
            g = lambda k: (re.search(r'<detail\.' + k + r'>(.*?)</detail\.' + k + '>', d) or [None, ''])[1]
            code = g('stockcode')
            if not code:
                continue
            q = num(g('orderqty')) - num(g('prevshipqty'))
            if q > 0:
                owed[code] = owed.get(code, 0) + q
    return owed


def read_sales(paths):
    sold = {}
    for p in paths:
        for line in open(p, encoding='utf-8', errors='replace'):
            line = line.split('.....')[0].rstrip('|\r\n ')
            parts = line.split('\t')
            if len(parts) >= 2 and parts[0] and re.match(r'^-?[\d.]+$', parts[1]):
                sold[parts[0]] = sold.get(parts[0], 0) + float(parts[1])
    return sold


def encrypt_bytes(data, pub_b64):
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), base64.b64decode(pub_b64))
    eph = ec.generate_private_key(ec.SECP256R1())
    key = eph.exchange(ec.ECDH(), pub)
    iv = os.urandom(12)
    epk = eph.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return {'v': 1, 'epk': b64(epk), 'iv': b64(iv), 'c': b64(AESGCM(key).encrypt(iv, data, None))}


def encrypt(payload, pub_b64):
    pub = ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), base64.b64decode(pub_b64))
    eph = ec.generate_private_key(ec.SECP256R1())
    key = eph.exchange(ec.ECDH(), pub)          # 32 bytes = WebCrypto ECDH deriveKey AES-256 input
    iv = os.urandom(12)
    ct = AESGCM(key).encrypt(iv, gzip.compress(json.dumps(payload, separators=(',', ':')).encode(), 9), None)
    epk = eph.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return {'v': 1, 'epk': b64(epk), 'iv': b64(iv), 'c': b64(ct)}


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--products', required=True)
    a.add_argument('--orders', nargs='*', default=[])
    a.add_argument('--sales', nargs='*', default=[])
    a.add_argument('--since', required=True)
    a.add_argument('--today', default=dt.date.today().isoformat())
    a.add_argument('--out', default=os.path.join(ROOT, 'data', 'live.json'))
    a.add_argument('--plain', help='also write the unencrypted payload here (local checks only, never commit)')
    o = a.parse_args()

    codes = json.load(open(os.path.join(ROOT, 'tools', 'codes.json')))
    promo = json.load(open(os.path.join(ROOT, 'tools', 'promo.json')))
    pub = open(os.path.join(ROOT, 'keys', 'pub.txt')).read().strip()
    prods = read_products(o.products)
    owed = read_orders(o.orders)
    sold = read_sales(o.sales)
    weeks = max(1.0, (dt.date.fromisoformat(o.today) - dt.date.fromisoformat(o.since)).days / 7)

    if len(prods) < 1000:
        sys.exit(f'Only {len(prods)} products in the export - stopping, the export looks incomplete.')
    promo_on = promo.get('end', '') >= o.today
    P, M, K, B, miss = {}, {}, {}, {}, []
    for c in codes:
        r = prods.get(c)
        if not r:
            miss.append(c)
            continue
        price = num(r.get('sellpricee'))
        if price > 0:
            P[c] = money(price)
            if promo_on and r.get('selldiscountmode') == '3' and num(r.get('selldiscount')) > 0:
                M[c] = money(price * (1 - num(r['selldiscount']) / 100))
        bc = (r.get('barcode') or '').strip()
        if bc:
            B[c] = bc
        avail = num(r.get('stockonhand')) - owed.get(c, 0)
        weekly = max(sold.get(c, 0), 0) / weeks
        K[c] = 3 if avail <= 0 else 2 if avail <= max(2, 2 * weekly) else 1

    # products added since the locked edition data was made: the page inserts each row after code 'a'
    xp = os.path.join(ROOT, 'tools', 'extra.json')
    X = json.load(open(xp)) if os.path.exists(xp) else []
    payload = {'d': o.today, 'p': P, 'm': {'end': promo['end'], 'label': promo['label'], 'items': M} if M else None, 'k': K, 'b': B, 'x': X}
    os.makedirs(os.path.dirname(o.out), exist_ok=True)
    json.dump(encrypt(payload, pub), open(o.out, 'w'))
    if o.plain:
        json.dump(payload, open(o.plain, 'w'), indent=0)
    n = {s: sum(1 for v in K.values() if v == s) for s in (1, 2, 3)}
    print(f'{o.today}: {len(P)} prices, {len(B)} barcodes, {len(M)} promo items, in stock {n[1]}, low {n[2]}, out {n[3]}; '
          f'{len(miss)} web codes not in MoneyWorks; open-order lines for {len(owed)} codes; sales weeks {weeks:.1f}')
    if miss:
        print('Not found:', ' '.join(miss[:30]) + (' ...' if len(miss) > 30 else ''))


if __name__ == '__main__':
    main()
