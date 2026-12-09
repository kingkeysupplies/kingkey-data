#!/usr/bin/env python3
"""Daily PDF price list: writes today's MoneyWorks Electric (level E, sellpricee) prices into the brochure template
and locks the result to keys/pub.txt (same lock as data/live.json). No promo prices, no password needed.

  python3 tools/kk_pdf.py --products <product export file> [--today yyyy-mm-dd]

pdf/template.pdf + pdf/positions.json are made once per price list edition (blank price boxes + where each price goes).
Output: data/pricelist.json  {v, epk, iv, c}  - c is the encrypted PDF (base64).
"""
import argparse, base64, datetime as dt, json, os, sys
import pymupdf as f
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kk_live import read_products, encrypt_bytes, num

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MONTHS = 'January February March April May June July August September October November December'.split()


def main():
    a = argparse.ArgumentParser()
    a.add_argument('--products', required=True)
    a.add_argument('--today', default=dt.date.today().isoformat())
    a.add_argument('--out', default=os.path.join(ROOT, 'data', 'pricelist.json'))
    a.add_argument('--plain', help='also save the unlocked PDF here (local checks only, never commit)')
    o = a.parse_args()
    prods = read_products(o.products)
    if len(prods) < 1000:
        sys.exit(f'Only {len(prods)} products in the export - stopping.')
    pos = json.load(open(os.path.join(ROOT, 'pdf', 'positions.json')))
    font = f.Font(fontfile=os.path.join(ROOT, 'pdf', 'Carlito-Bold.ttf'))
    d = f.open(os.path.join(ROOT, 'pdf', 'template.pdf'))
    pages = {}
    differ = []
    for code, pg, x1, y in pos['prices']:
        mem = code.split('|')          # colour groups print one price for all colours
        vals = {num((prods.get(c) or {}).get('sellpricee')) for c in mem if c in prods}
        if len(vals) > 1:
            differ.append(mem[0])
        v = num((prods.get(mem[0]) or {}).get('sellpricee'))
        txt = f'{v:,.2f}'.replace(',', ' ') if v > 0 else 'POA'
        pages.setdefault(pg, []).append((x1 - font.text_length(txt, fontsize=pos['size']), y, txt))
    missing = sum(1 for c, *_ in pos['prices'] if c.split('|')[0] not in prods)
    for pg, items in pages.items():
        tw = f.TextWriter(d[pg].rect, color=pos['color'])
        for x, y, t in items:
            tw.append((x, y), t, font=font, fontsize=pos['size'])
        tw.write_text(d[pg])
    t = dt.date.fromisoformat(o.today)
    dtxt = f'Prices at {t.day} {MONTHS[t.month - 1]} {t.year}'
    pg, x1, y, fs, col = pos['date']
    tw = f.TextWriter(d[pg].rect, color=col); tw.append((x1 - font.text_length(dtxt, fontsize=fs), y), dtxt, font=font, fontsize=fs); tw.write_text(d[pg])
    d.set_metadata({**d.metadata, 'title': f'Kingkey Electrical Price List - {dtxt}'})
    pdf = d.tobytes(garbage=3, deflate=True)
    # keep the viewer from opening the attachments pane (MuPDF default)
    pdf = pdf.replace(b'/UseAttachments', b'/UseNone       ')
    if o.plain:
        open(o.plain, 'wb').write(pdf)
    pub = open(os.path.join(ROOT, 'keys', 'pub.txt')).read().strip()
    os.makedirs(os.path.dirname(o.out), exist_ok=True)
    json.dump(encrypt_bytes(pdf, pub), open(o.out, 'w'))
    print(f'{o.today}: PDF price list {len(pos["prices"])} prices ({missing} codes not in MoneyWorks -> POA), {len(pdf)/1e6:.1f} MB')
    if differ:
        print('Colour groups whose colours now have different prices (first colour shown):', ' '.join(differ))


if __name__ == '__main__':
    main()
