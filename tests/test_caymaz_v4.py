"""CAYMAZ V4 testi: V4 şeması (V2 kopyası; L2, L3, R2, R3 → servo yuvalı -V4G, 08, 09 → -V4, flap kapağı → kanat servo
kapağı), başlangıçta idempotent kurulum (ensure_versions: V3 + V4; iki çalıştırmada çift kayıt yok), ürün ağacı (V2 ile
aynı yapı), yalnızca V4'te olan 7 parçanın yedek parça kayıtları (baskı dosyası / süresi), montaj sarfı kullanımı,
G-code bağlama (gcode_file / gcode_preview / gcode_thumb; 2B resim ÜRETİLMEZ, V2 karşılığının resmi aynen kullanılır), sipariş.
Tasarım revizyonları: servolar kanada alınmadan önce verilen siparişler kendi revizyonuyla sürer (orders.schema_rev:
'caymaz-v4-r1' gövdede Servo Kapak V2, 'caymaz-v4-r2' gövdede Servo Kapak V3; ikisinde de ilk kanat çizimi ve flap
kapağı), ürün ağacı ve yeni siparişler güncel tasarıma geçer.

Çalıştırma: CAYMAZ_FORCE_SECURE_COOKIE=0 .venv/bin/python -m tests.test_caymaz_v4
"""
import json
import os
import shutil
import tempfile
from pathlib import Path

tmp = tempfile.mkdtemp()
os.environ.update(CAYMAZ_DATA_DIR=tmp, CAYMAZ_PRINTER_POLL='0', CAYMAZ_GCODE_SYNC='1',
                  CAYMAZ_ADMIN_USERNAME='admin@test', CAYMAZ_ADMIN_PASSWORD='admin-sifre-1')

from fastapi.testclient import TestClient  # noqa: E402

from app import catalogs, db, plane_v2, plane_v4, production, semis, spares  # noqa: E402
from app.print_files import PER_PRINT, PRINT_FILES  # noqa: E402
from app.main import app  # noqa: E402

# G-code klasörleri: ilk çizimler (08 / 09 güncel tasarımda da bunlardır) ve servo yuvalı güncel kanat parçaları + kapak
GCODE_SRC = Path(os.environ.get('CAYMAZ_V4_GCODE', '/opt/hepgo/incoming/caymazv4_parcalar'))
GUNCEL_SRC = Path(os.environ.get('CAYMAZ_V4_GUNCEL_GCODE', '/opt/hepgo/incoming/caymazv4_guncel_servo'))
V2K, V3K, KK = 'SERVO-KAPAK-V2', 'SERVO-KAPAK-V3', 'SERVO-KAPAK-V2G'
WINGS = {'L2-V4': 'L2-V4G', 'L3-V4': 'L3-V4G', 'R2-V4': 'R2-V4G', 'R3-V4': 'R3-V4G'}   # ilk çizim → servo yuvalı
NEW = ['L2-V4G', 'L3-V4G', 'R2-V4G', 'R3-V4G', '08-V4', '09-V4', KK]
OLD = [*WINGS, '08-V4', '09-V4']   # R1 / R2 revizyonlarının V4'e özgü parçaları (+ gövde servo kapağı)


def ok(r, code=200):
    assert r.status_code == code, (r.status_code, r.text)
    return r.json()


def main():
    v2, v4 = set(plane_v2.part_ids()), set(plane_v4.part_ids())
    assert len(v4) == len(v2) == 63 and plane_v4.NEW_PARTS == NEW
    assert v4 - v2 == set(NEW) and v2 - v4 == set(plane_v4.CHANGED)
    assert plane_v4.REPLACED == {**WINGS, 'FLAP-KAPAK': KK} and plane_v4.REMOVED == [V3K]
    # kanat servo kapağı: flap kapağının yerinde (aynı dört şekil), servo yuvalı kanat parçalarının üstünde
    kapak = next(p for p in plane_v4.build() if p['id'] == KK)
    flap = next(p for p in plane_v2.build() if p['id'] == 'FLAP-KAPAK')
    assert kapak['name'] == 'Servo Kapak V2 Güncel' and kapak['group'] == 'cover' and kapak['layer'] == 'cover'
    assert kapak['shapes'] == flap['shapes'] and len(kapak['shapes']) == 4 and kapak['section'] == flap['section']
    assert set(kapak['hosts']) == set(WINGS.values())
    assert not ({V2K, V3K, 'FLAP-KAPAK', *WINGS} & v4)   # gövde servo kapağı ve flap kapağı güncel tasarımda yok
    # dondurulmuş revizyonlar: ilk kanat çizimi + flap kapağı + gövde servo kapağı (R1: V2, R2: V3)
    for rev, var, yok in ((plane_v4.R1, V2K, V3K), (plane_v4.R2, V3K, V2K)):
        ids = rev.part_ids()
        assert len(ids) == 64 and set(ids) - v2 == {*OLD, var} and 'FLAP-KAPAK' in ids and yok not in ids and KK not in ids
        govde = next(p for p in rev.build() if p['id'] == var)
        assert govde['section'] == 'GOVDE' and govde['hosts'] == ['02'] and govde['name'] == f'Servo Kapak {var[-2:]}'
    assert [V3K if i == V2K else i for i in plane_v4.R1.part_ids()] == plane_v4.R2.part_ids()
    for key, rev, var in (('caymaz-v4-r1', plane_v4.R1, V2K), ('caymaz-v4-r2', plane_v4.R2, V3K)):
        assert catalogs.part_ids(key) == rev.part_ids() and set(catalogs.cover_parts(key)) >= {var, 'FLAP-KAPAK'}
        assert catalogs.layout_key(key) == 'caymaz-v4'
    assert KK in catalogs.cover_parts('caymaz-v4') and not ({V2K, V3K, 'FLAP-KAPAK'} & set(catalogs.cover_parts('caymaz-v4')))
    for k in (V2K, V3K, KK, *WINGS, *WINGS.values()):
        assert catalogs.part_ids('part-' + k) == [k], k
    assert V2K in catalogs.part_ids('semi-v4r1-gvd') and V3K in catalogs.part_ids('semi-v4r2-gvd')
    assert KK in catalogs.part_ids('semi-v4-gvd') and 'FLAP-KAPAK' not in catalogs.part_ids('semi-v4-gvd')
    assert 'L2-V4' in catalogs.part_ids('semi-v4r2-slk') and 'L2-V4G' in catalogs.part_ids('semi-v4-slk')
    assert 'R3-V4' in catalogs.part_ids('semi-v4r2-sgk') and 'R3-V4G' in catalogs.part_ids('semi-v4-sgk')
    assert catalogs.layout_key('caymaz-v4') == 'caymaz-v4'
    for p in plane_v4.build():   # yeni parçalar V2 parçasıyla aynı yer / aynı yarı mamul
        if p['id'] in plane_v4.CHANGED.values():
            old = next(k for k, v in plane_v4.CHANGED.items() if v == p['id'])
            o = next(q for q in plane_v2.build() if q['id'] == old)
            assert p['shapes'] == o['shapes'] and p['section'] == o['section'], p['id']
    assert all(k in PRINT_FILES for k in [*NEW, *OLD, V2K, V3K])
    assert PRINT_FILES['L2-V4'] == ('L2 - V3 _ABS_7h33m', 453) and PRINT_FILES['L2-V4G'] == ('L2 - V4 - GUNCEL SERVO_ABS_10h12m', 612)
    assert PRINT_FILES['R3-V4G'] == ('R3 - V4 - GUNCEL SERVO_ABS_9h30m', 570) and PRINT_FILES['08-V4'][1] == 16 * 60 + 46
    assert PRINT_FILES[KK] == ('SERVO KAPAK_V2GÜNCEL__ABS_7h32m', 452) and PER_PRINT == {V3K: 4, KK: 4}

    # G-code dosyaları veri klasörüne (uploads/gcode): başlangıçta bağlanır
    folder = Path(tmp) / 'uploads' / 'gcode'
    folder.mkdir(parents=True)
    have_gcode = GCODE_SRC.is_dir() and GUNCEL_SRC.is_dir()
    if have_gcode:
        for f in [*GCODE_SRC.glob('*.gcode'), *GUNCEL_SRC.glob('*.gcode')]:
            try:
                os.link(f, folder / f.name)
            except OSError:
                shutil.copy2(f, folder / f.name)

    with TestClient(app) as a:
        ok(a.post('/api/auth/login', json={'username': 'admin@test', 'password': 'admin-sifre-1'}))
        with db.connect() as conn:
            assert semis.ensure_versions(conn) is None   # V2 yokken dokunmaz
            semis.create_v2(conn)
        before = len(ok(a.get('/api/products')))
        with db.connect() as conn:
            mid = semis.ensure_versions(conn)
            conn.commit()
        with db.connect() as conn:
            assert semis.ensure_versions(conn) == mid   # ikinci başlangıç: yeni kayıt yok
            conn.commit()
        products = {p['code']: p for p in ok(a.get('/api/products'))}
        # V3: mamul + 4 yarı mamul + 3 parça; V4: mamul + 4 yarı mamul + 7 parça (eski revizyonların parçaları açılmaz)
        assert len(products) == before + (1 + 4 + 3) + (1 + 4 + 7)
        assert set(NEW) <= set(products) and not ({V2K, V3K, *WINGS} & set(products))
        m = products['CYZ4']
        assert (m['name'], m['serial'], m['type'], m['orderable'], m['schema'], m['queue_prefix'], m['part_count']) == \
            ('CAYMAZ V4', 'CYZ-S4', 'MAMUL', 1, 'caymaz-v4', 'CYZ4', 63)
        assert m['description'] == semis.V4_DESCRIPTION and 'SERVO KAPAK_V2GÜNCEL' in m['description']
        for code in NEW:   # yedek parça kayıtları
            p = products[code]
            assert p['schema'] == f'part-{code}' and p['parent']['code'] in ('SLK4', 'SGK4', 'GVD4') and not p['orderable']
            assert (p['print_file'], p['print_minutes']) == PRINT_FILES[code], code
        assert products['L2-V4G']['parent']['code'] == 'SLK4' and products['R3-V4G']['parent']['code'] == 'SGK4'
        assert products['08-V4']['parent']['code'] == 'GVD4' and products[KK]['parent']['code'] == 'GVD4'
        kk = products[KK]
        assert (kk['name'], kk['serial'], kk['queue_prefix'], kk['type'], kk['per_print']) == \
            ('Servo Kapak V2 Güncel', f'{KK}-YP', 'YP', 'YARI_MAMUL', 4)
        assert all(products[c]['per_print'] == 1 for c in NEW if c != KK)
        # dondurulmuş revizyon yeni ürüne şema olarak seçilemez
        keys = {x['key'] for x in ok(a.get('/api/products/schemas'))}
        assert 'caymaz-v4' in keys and not ({'caymaz-v4-r1', 'caymaz-v4-r2', 'semi-v4r1-gvd', 'semi-v4r2-gvd',
                                             'semi-v4r2-slk', 'semi-v4r2-sgk'} & keys)
        assert [x['code'] for x in products['L2']['used_in']] == ['SLK', 'SLK2', 'SLK3']   # eski L2 V4'te yok
        assert [x['code'] for x in products['L2-V4G']['used_in']] == ['SLK4']
        assert [x['code'] for x in products['L17']['used_in']] == ['SLK', 'SLK2', 'SLK3', 'SLK4']   # ortak parça
        assert [x['code'] for x in products['FLAP-KAPAK']['used_in']] == ['GVD', 'GVD2', 'GVD3']   # flap kapağı V4'te yok
        assert [x['code'] for x in kk['used_in']] == ['GVD4']

        tree = ok(a.get(f'/api/products/{m["id"]}/tree'))
        assert [n['code'] for n in tree['children']] == ['SLK4', 'SGK4', 'GVD4', 'ELK4']
        parts = {n['code']: {c['code'] for c in n['children'] if c['part_spare']} for n in tree['children']}
        assert [len(parts[c]) for c in ('SLK4', 'SGK4', 'GVD4', 'ELK4')] == [22, 22, 17, 2]   # V2 ile aynı sayılar
        assert {'L2-V4G', 'L3-V4G', 'L4-V2', 'L17'} <= parts['SLK4'] and not ({'L2', 'L3', 'L4-V3', 'L2-V4'} & parts['SLK4'])
        assert {'08-V4', '09-V4', KK, '01-V2', 'K08'} <= parts['GVD4'] and not ({'08-V2', '09', '01-V3', 'FLAP-KAPAK'} & parts['GVD4'])
        sarf = {n['code']: {c['code']: c['qty'] for c in n['children'] if not c['part_spare']} for n in tree['children']}
        assert sarf == {'SLK4': {'BBK': 27, 'KBK': 3}, 'SGK4': {'BBK': 27, 'KBK': 3}, 'GVD4': {'KMH': 1, 'BBK': 14}, 'ELK4': {}}
        with db.connect() as conn:
            assert spares.per_product(conn, m['id']) == {products['KMH']['id']: 1, products['BBK']['id']: 68, products['KBK']['id']: 6}
            # V2 ağacı değişmedi; V4 ağacı aynı büyüklükte (flap kapağının yerinde servo kapağı)
            n2 = conn.execute('SELECT COUNT(*) FROM product_bom WHERE parent_id IN (SELECT id FROM products WHERE code IN (?,?,?,?))',
                              ('SLK2', 'SGK2', 'GVD2', 'ELK2')).fetchone()[0]
            n4 = conn.execute('SELECT COUNT(*) FROM product_bom WHERE parent_id IN (SELECT id FROM products WHERE code IN (?,?,?,?))',
                              ('SLK4', 'SGK4', 'GVD4', 'ELK4')).fetchone()[0]
            assert n4 == n2 == 63 + 6

        plane_json = ok(a.get(f'/api/products/{m["id"]}/plane'))
        pj = {p['id']: p for p in plane_json['parts']}
        assert len(pj) == 63 and not ({V2K, V3K, 'FLAP-KAPAK'} & set(pj))
        assert pj['L2-V4G']['print_file'] == 'L2 - V4 - GUNCEL SERVO_ABS_10h12m' and pj[KK]['print_file'] == PRINT_FILES[KK][0]
        # üstten 2B görünüş: yeni parça V2 karşılığının resmini aynen kullanır (aynı dosya yolu; şekil zaten aynı)
        for old, new in plane_v4.CHANGED.items():
            assert products[new]['image'] == products[old]['image'], (old, new)
        assert [p['id'] for p in ok(a.get(f'/api/products/{products["09-V4"]["id"]}/plane'))['parts']] == ['09-V4']

        if have_gcode:   # G-code bağlandı: 3B önizleme, gömülü 300x300 thumbnail, süre; 2B resim üretilmez
            up = Path(tmp) / 'uploads'
            for code in NEW:
                p = products[code]
                assert p['gcode_file'] == f'gcode/{PRINT_FILES[code][0]}.gcode', code
                assert p['gcode_preview'] and (up / p['gcode_preview']).is_file(), code
                assert p['gcode_thumb'] and (up / p['gcode_thumb']).is_file(), code
                assert pj[code]['gcode_preview'] == p['gcode_preview']
            assert not (up / 'products').exists() or not list((up / 'products').glob('gcode-top-*'))
            gm = json.loads(kk['gcode_meta'])   # süre dilimleyiciden (7 sa 32 dk), yazıcı modeli
            assert kk['print_minutes'] == 452 and gm['material'] == 'ABS' and 'K2 Plus' in gm['printer']
            assert products['L2-V4G']['print_minutes'] == 612 and products['R2-V4G']['print_minutes'] == 617
            with db.connect() as conn:   # üçüncü başlangıç: G-code bağlı, yeniden işlenmez
                meta = dict(conn.execute("SELECT code, gcode_meta FROM products WHERE code IN ('L2-V4G', '09-V4')").fetchall())
                semis.ensure_versions(conn)
                assert dict(conn.execute("SELECT code, gcode_meta FROM products WHERE code IN ('L2-V4G', '09-V4')").fetchall()) == meta
        else:
            print('UYARI: G-code klasörü yok, bağlama testi atlandı:', GCODE_SRC, GUNCEL_SRC)

        # Sipariş: 63 parça; montaj bölümleri V2 ile aynı; kuyruk öneki CYZ4
        o = ok(a.post('/api/orders', json={'product_id': m['id'], 'note': 'CAYMAZ V4 ilk sipariş'}))[0]
        d = ok(a.get(f'/api/orders/{o["id"]}'))
        assert len(d['parts']) == 63 and d['product_name'] == 'CAYMAZ V4' and d['status'] == 'SIPARIS' and o['code']
        with db.connect() as conn:   # üretim kuyruğu öneki (üretim izleme) CYZ4
            assert conn.execute('SELECT p.queue_prefix FROM orders o JOIN products p ON p.id = o.product_id WHERE o.id = ?',
                                (o['id'],)).fetchone()[0] == 'CYZ4'
        dids = {p['part_id'] for p in d['parts']}
        assert set(NEW) <= dids and not ({'L2', '09', '08-V2', 'FLAP-KAPAK', V2K, V3K, *WINGS} & dids)
        assert set(d['assembly']['sections']) == {'SOL_KANAT', 'SAG_KANAT', 'GOVDE'}
        assert d['assembly']['covers']['parts'].count(KK) == 1

        design_revision(a, m, o, products)
    print('CAYMAZ V4 testleri geçti.')


def design_revision(a, m, o, products):
    """Servolar kanada alınmadan önceki kurulum yeniden kurulur (ilk kanat çizimi, flap kapağı ve gövdede Servo Kapak V3
    olan ağaç; bir R2 siparişi ve daha eski bir R1 siparişi) ve başlangıç adımları çalıştırılır: eski siparişler kendi
    revizyonlarıyla kalır (parça listesi, montaj, çizim), ağaç ve yeni sipariş güncel tasarıma geçer."""
    ids = {c: products[c]['id'] for c in ('SLK4', 'SGK4', 'GVD4', 'FLAP-KAPAK', *NEW)}
    own = 'CAYMAZ V4 parçası · mamul siparişiyle üretilir'
    ek = lambda conn, code, name, parent, per=1: conn.execute(
        """INSERT INTO products (code, name, serial, description, schema, queue_prefix, type, per_print, parent_id, orderable,
                                  print_file, print_minutes, created_at) VALUES (?,?,?,?,?,?,?,?,?,0,?,?,?)""",
        (code, name, f'{code}-YP', own, f'part-{code}', 'YP', 'YARI_MAMUL', per, parent, *PRINT_FILES[code], db.now())).lastrowid
    with db.connect() as conn:
        bom0 = conn.execute('SELECT COUNT(*) FROM product_bom').fetchone()[0]
        flap_bom0 = conn.execute('SELECT COUNT(*) FROM product_bom WHERE child_id = ?', (ids['FLAP-KAPAK'],)).fetchone()[0]
        # tasarım değişmeden önceki durum: güncel parçaların ürünü yok; ağaçta ilk çizimler, flap kapağı, Servo Kapak V3
        for code in (*WINGS.values(), KK):
            conn.execute('DELETE FROM product_bom WHERE child_id = ?', (ids[code],))
            conn.execute('DELETE FROM products WHERE id = ?', (ids[code],))
        eski = {}
        for old in WINGS:
            semi = ids['SLK4'] if old.startswith('L') else ids['SGK4']
            eski[old] = ek(conn, old, f'Kanat {old}', semi)
            conn.execute('INSERT INTO product_bom (parent_id, child_id, qty, pos) VALUES (?,?,1,?)', (semi, eski[old], 3 if old == 'L2-V4' else 0))
        k3 = ek(conn, V3K, 'Servo Kapak V3', ids['GVD4'], 4)
        conn.execute('INSERT INTO product_bom (parent_id, child_id, qty) VALUES (?,?,1)', (ids['GVD4'], k3))
        conn.execute('INSERT INTO product_bom (parent_id, child_id, qty, pos) VALUES (?,?,2,7)', (ids['GVD4'], ids['FLAP-KAPAK']))
        k2 = ek(conn, V2K, 'Servo Kapak V2', ids['GVD4'])   # R1'in kapağı: ağaçtan önceki değişiklikte çıkmıştı
        conn.execute('UPDATE products SET description = ? WHERE id = ?',
                     ('CAYMAZ V4 parçası · Servo Kapak V3 ile değiştirildi; yalnız önceki siparişlerde üretilir', k2))
        conn.execute('UPDATE products SET description = ? WHERE id = ?', (semis.V4_DESCRIPTION_R2, m['id']))
        # R2 siparişi: ilk çizim kanatlar (biri depoda, biri üretimde), flap kapağı, gövdede Servo Kapak V3
        for old, new in {**WINGS, 'FLAP-KAPAK': KK}.items():
            conn.execute('UPDATE order_parts SET part_id = ? WHERE order_id = ? AND part_id = ?', (old, o['id'], new))
        conn.execute("UPDATE order_parts SET state = 'DEPO' WHERE order_id = ? AND part_id = 'R2-V4'", (o['id'],))
        conn.execute("UPDATE order_parts SET state = 'URETIMDE' WHERE order_id = ? AND part_id = 'R3-V4'", (o['id'],))
        conn.execute('INSERT INTO order_parts (order_id, part_id, updated_at) VALUES (?,?,?)', (o['id'], V3K, db.now()))
        # R1 siparişi: aynı parçalar, gövdede Servo Kapak V2; önceki değişiklikte sabitlenmişti
        o1 = conn.execute('INSERT INTO orders (code, created_by, created_at, product_id, schema_rev) SELECT ?, created_by, created_at, product_id, ? FROM orders WHERE id = ?',
                          ('SP-0000', 'caymaz-v4-r1', o['id'])).lastrowid
        conn.execute('INSERT INTO order_parts (order_id, part_id, state, updated_at) SELECT ?, REPLACE(part_id, ?, ?), state, updated_at FROM order_parts WHERE order_id = ?',
                     (o1, V3K, V2K, o['id']))
        assert conn.execute('SELECT schema_rev FROM orders WHERE id = ?', (o['id'],)).fetchone()[0] is None
        liste = lambda oid: [tuple(r) for r in conn.execute('SELECT part_id, state FROM order_parts WHERE order_id = ? ORDER BY id', (oid,)).fetchall()]
        parts0, parts1 = liste(o['id']), liste(o1)
        assert len(parts0) == len(parts1) == 64
        conn.commit()

    for tur in (1, 2):   # başlangıç adımları (main.py sırası); ikinci tur: idempotent
        with db.connect() as conn:
            db_init_seed(conn)
            assert production.sync_catalog_parts(conn) == 0, tur   # eski siparişlere güncel tasarımın parçası eklenmez
            semis.ensure_versions(conn)
            conn.commit()
            assert conn.execute('SELECT schema_rev FROM orders WHERE id = ?', (o['id'],)).fetchone()[0] == 'caymaz-v4-r2'
            assert conn.execute('SELECT schema_rev FROM orders WHERE id = ?', (o1,)).fetchone()[0] == 'caymaz-v4-r1'
            assert liste(o['id']) == parts0 and liste(o1) == parts1
            # ağaç: 4 kanat + kapak yer değiştirdi, gövde servo kapağı çıktı
            assert conn.execute('SELECT COUNT(*) FROM product_bom').fetchone()[0] == bom0, tur
            # flap kapağı diğer sürümlerin ağacında kaldı
            assert conn.execute('SELECT COUNT(*) FROM product_bom WHERE child_id = ?', (ids['FLAP-KAPAK'],)).fetchone()[0] == flap_bom0

    products = {p['code']: p for p in ok(a.get('/api/products'))}
    gvd = ids['GVD4']
    # eski parçalar durur (eski siparişler onlarla basılır), ağaçta yoklar; yerlerini güncel parçalar alır (adet ve sıra korunur)
    for old, new in WINGS.items():
        e, y = products[old], products[new]
        assert e['active'] and e['used_in'] == [] and e['print_file'] == PRINT_FILES[old][0], old
        assert f'{y["name"]} ile değiştirildi' in e['description'] and 'önceki siparişlerde' in e['description']
        assert (y['print_file'], y['print_minutes'], y['per_print'], y['orderable']) == (*PRINT_FILES[new], 1, 0)
        assert [x['code'] for x in y['used_in']] == [y['parent']['code']] == ['SLK4' if new.startswith('L') else 'SGK4']
        assert y['image'] == products[new[:2]]['image']
    k3, k2, kk, flap = products[V3K], products[V2K], products[KK], products['FLAP-KAPAK']
    assert k3['active'] and k3['used_in'] == [] and 'tasarımdan çıkarıldı' in k3['description'] and k3['print_file'] == PRINT_FILES[V3K][0]
    assert k2['active'] and k2['used_in'] == [] and 'Servo Kapak V3 ile değiştirildi' in k2['description']
    assert [x['code'] for x in flap['used_in']] == ['GVD', 'GVD2', 'GVD3'] and flap['description'] != k3['description']
    assert (kk['per_print'], kk['parent']['code'], [x['code'] for x in kk['used_in']]) == (4, 'GVD4', ['GVD4'])
    assert (kk['print_file'], kk['print_minutes']) == PRINT_FILES[KK]
    assert products['CYZ4']['description'] == semis.V4_DESCRIPTION and products['CYZ4']['part_count'] == 63
    with db.connect() as conn:
        assert tuple(conn.execute('SELECT qty, pos FROM product_bom WHERE parent_id = ? AND child_id = ?', (gvd, kk['id'])).fetchone()) == (2, 7)
        assert conn.execute('SELECT pos FROM product_bom WHERE child_id = ?', (products['L2-V4G']['id'],)).fetchone()[0] == 3
        # kaldırılan kapak elle ağaca geri eklenirse sonraki başlangıç dokunmaz
        conn.execute('INSERT INTO product_bom (parent_id, child_id, qty) VALUES (?,?,1)', (gvd, k3['id']))
        semis.ensure_versions(conn)
        assert conn.execute('SELECT 1 FROM product_bom WHERE parent_id = ? AND child_id = ?', (gvd, k3['id'])).fetchone()
        conn.execute('DELETE FROM product_bom WHERE parent_id = ? AND child_id = ?', (gvd, k3['id']))
        conn.commit()
    if GUNCEL_SRC.is_dir():
        assert kk['gcode_file'] == f'gcode/{PRINT_FILES[KK][0]}.gcode' and kk['gcode_preview'] and kk['gcode_thumb']
        assert products['L3-V4G']['gcode_file'] == f'gcode/{PRINT_FILES["L3-V4G"][0]}.gcode'

    # eski siparişler: parça listesi, montaj kapakları ve çizimi kendi revizyonuyla; yeni sipariş güncel tasarımla
    cizim = lambda oid: {p['id'] for p in ok(a.get(f'/api/products/{m["id"]}/plane', params={'order': oid} if oid else None))['parts']}
    for oid, rev, var, yok in ((o['id'], 'caymaz-v4-r2', V3K, V2K), (o1, 'caymaz-v4-r1', V2K, V3K)):
        eski = ok(a.get(f'/api/orders/{oid}'))
        pids = {p['part_id'] for p in eski['parts']}
        assert len(eski['parts']) == 64 and {var, 'FLAP-KAPAK', *WINGS} <= pids and not ({yok, KK, *WINGS.values()} & pids)
        assert eski['schema_rev'] == rev and {var, 'FLAP-KAPAK'} <= set(eski['assembly']['covers']['parts'])
        assert next(p for p in eski['parts'] if p['part_id'] == 'R2-V4')['state'] == 'DEPO'
        for pid in (var, 'L2-V4', 'FLAP-KAPAK'):
            ok(a.get(f'/api/orders/{oid}/parts/{pid}'))   # parça ayrıntısı eski revizyonun kataloğundan
        c = cizim(oid)
        assert {var, 'FLAP-KAPAK', 'L2-V4'} <= c and not ({yok, KK, 'L2-V4G'} & c)
        assert ok(a.get(f'/api/products/{m["id"]}/plane', params={'order': oid}))['schema'] == rev
    # eski siparişin bekleyen kanat parçası ilk çizimin dosyasıyla basılır
    pl = {p['id']: p for p in ok(a.get(f'/api/products/{m["id"]}/plane', params={'order': o['id']}))['parts']}
    assert pl['L2-V4']['print_file'] == 'L2 - V3 _ABS_7h33m' and pl[V3K]['print_file'] == PRINT_FILES[V3K][0]
    yeni = ok(a.post('/api/orders', json={'product_id': m['id'], 'note': 'servolar kanatta'}))[0]
    yd = ok(a.get(f'/api/orders/{yeni["id"]}'))
    yids = {p['part_id'] for p in yd['parts']}
    assert len(yd['parts']) == 63 and set(NEW) <= yids and not ({V2K, V3K, 'FLAP-KAPAK', *WINGS} & yids) and yd['schema_rev'] is None
    assert cizim(yeni['id']) == cizim(None) == set(plane_v4.part_ids())
    assert ok(a.get(f'/api/products/{m["id"]}/plane', params={'order': 999999}))['schema'] == 'caymaz-v4'   # olmayan sipariş: güncel şema
    with db.connect() as conn:
        o_eski = production.order_summaries(conn, 'o.id = ?', (o['id'],))[0]
        o_yeni = production.order_summaries(conn, 'o.id = ?', (yeni['id'],))[0]
        assert (o_eski['product_schema'], o_yeni['product_schema']) == ('caymaz-v4-r2', 'caymaz-v4')
        assert production.freeze_revisions(conn) == 0
        assert production.sync_catalog_parts(conn) == 0
    # 3B montaj: her revizyon kendi parçalarıyla; V4'e özgü parçalar da yerleşir (türediği V2 şemasının listesine düşmez)
    for key, var, yok in (('caymaz-v4', set(NEW), {V2K, V3K, 'FLAP-KAPAK', *WINGS}),
                          ('caymaz-v4-r2', {*OLD, V3K, 'FLAP-KAPAK'}, {V2K, KK, *WINGS.values()}),
                          ('caymaz-v4-r1', {*OLD, V2K, 'FLAP-KAPAK'}, {V3K, KK, *WINGS.values()})):
        a3 = ok(a.get(f'/api/products/assembly3d/{key}'))
        ids3 = {p['id'] for p in a3['parts']} | set(a3['missing'])
        assert var <= ids3 and not (yok & ids3), key
        if key == 'caymaz-v4' and GUNCEL_SRC.is_dir() and GCODE_SRC.is_dir():
            assert var <= {p['id'] for p in a3['parts']}, key   # güncel parçaların hepsi G-code'lu: yerleşir

    convert(a, m, o['id'], o1)


def convert(a, m, oid, o1):
    """Eski tasarımdaki (R2) siparişi güncel tasarıma çevirme: kanat parçaları yeni koda geçip yeniden üretilecek olur
    (basılmış / basılmakta olan dahil; süren baskı siparişten ayrılır), basılmış Servo Kapak V3 aynı baskı olduğundan
    yeni kapak olarak durumunu korur, flap kapağının satırı kalkar ve geçmişi kapağa taşınır. R1 siparişi çevrilmez."""
    pr = ok(a.post('/api/printers', json={'name': 'K2-1', 'ip': '10.9.9.1'}))
    with db.connect() as conn:
        sat = {r[0]: r[1] for r in conn.execute('SELECT part_id, id FROM order_parts WHERE order_id = ?', (oid,))}
        conn.execute("UPDATE order_parts SET state = 'DEPO', printer_id = ?, approved_at = ?, printer_done_at = ? WHERE id = ?",
                     (pr['id'], db.now(), db.now(), sat[V3K]))
        conn.execute("UPDATE order_parts SET printer_id = ?, printer_started_at = ? WHERE id = ?", (pr['id'], db.now(), sat['R3-V4']))
        conn.execute('UPDATE printers SET current_part_id = ? WHERE id = ?', (sat['R3-V4'], pr['id']))
        conn.execute("UPDATE order_parts SET state = 'HATA' WHERE id = ?", (sat['FLAP-KAPAK'],))
        conn.execute("INSERT INTO part_events (order_part_id, event, at) VALUES (?, 'HATA', ?)", (sat['FLAP-KAPAK'], db.now()))
        diger = {r[0]: tuple(r) for r in conn.execute('SELECT part_id, id, state, approved_at FROM order_parts WHERE order_id = ?', (oid,))
                 if r[0] not in (*WINGS, V3K, 'FLAP-KAPAK')}
        r1_once = [tuple(r) for r in conn.execute('SELECT id, part_id, state FROM order_parts WHERE order_id = ? ORDER BY id', (o1,))]
        conn.commit()
        for bad, msg in ((o1, 'çevrilemez'), (999999, 'çevrilemez')):   # R1'in kuralı yok; olmayan sipariş
            try:
                production.convert_to_current(conn, bad)
                raise AssertionError('çevrilmemeliydi')
            except ValueError as e:
                assert msg in str(e)
        assert production.convert_to_current(conn, oid, None) == 6   # 4 kanat + kapak + flap kapağı
        conn.commit()
        try:   # ikinci kez: artık güncel
            production.convert_to_current(conn, oid)
            raise AssertionError('ikinci kez çevrilmemeliydi')
        except ValueError:
            pass
        rows = {r[0]: r for r in conn.execute('SELECT part_id, id, state, printer_id, approved_at, printer_started_at '
                                              'FROM order_parts WHERE order_id = ?', (oid,))}
        assert set(rows) == set(plane_v4.part_ids()) and len(rows) == 63
        for old, new in WINGS.items():   # aynı satır, yeni kod, üretilmemiş
            assert tuple(rows[new]) == (new, sat[old], 'BEKLIYOR', None, None, None), new
        assert tuple(rows[KK])[:4] == (KK, sat[V3K], 'DEPO', pr['id']) and rows[KK][4]   # basılmış kapak: durumu korundu
        for k, v in diger.items():   # diğer parçalara dokunulmadı
            assert tuple(rows[k])[:3] == v[:3] and rows[k][4] == v[3], k
        assert conn.execute('SELECT current_part_id FROM printers WHERE id = ?', (pr['id'],)).fetchone()[0] is None
        assert not conn.execute('SELECT 1 FROM order_parts WHERE id = ?', (sat['FLAP-KAPAK'],)).fetchone()
        ev = [tuple(r) for r in conn.execute('SELECT event, note FROM part_events WHERE order_part_id = ? ORDER BY id', (sat[V3K],))]
        assert [e[0] for e in ev] == ['HATA', 'TASARIM_DEGISTI', 'TASARIM_DEGISTI']   # flap kapağının hata kaydı kapağa taşındı
        assert 'aynı baskı' in ev[1][1] and 'FLAP-KAPAK tasarımdan çıktı (durumu: HATA)' in ev[2][1]
        assert 'yeniden üretilecek, önceki durumu: DEPO' in conn.execute(
            "SELECT note FROM part_events WHERE order_part_id = ? AND event = 'TASARIM_DEGISTI'", (sat['R2-V4'],)).fetchone()[0]
        assert conn.execute('SELECT schema_rev, status FROM orders WHERE id = ?', (oid,)).fetchone()[0] is None
        assert [tuple(r) for r in conn.execute('SELECT id, part_id, state FROM order_parts WHERE order_id = ? ORDER BY id', (o1,))] == r1_once
        assert conn.execute("SELECT detail FROM audit_logs WHERE action = 'Siparişi güncel tasarıma çevirdi'").fetchone()[0].endswith(
            'caymaz-v4-r2 → caymaz-v4, 6 parça')
        assert production.freeze_revisions(conn) == 0 and production.sync_catalog_parts(conn) == 0   # yeniden sabitlenmez
    d = ok(a.get(f'/api/orders/{oid}'))
    assert d['schema_rev'] is None and len(d['parts']) == 63 and d['status'] != 'HATA'
    pl = ok(a.get(f'/api/products/{m["id"]}/plane', params={'order': oid}))
    assert pl['schema'] == 'caymaz-v4' and {p['id'] for p in pl['parts']} == set(plane_v4.part_ids())
    olaylar = ok(a.get(f'/api/orders/{oid}/parts/L2-V4G'))
    assert 'Sipariş güncel tasarıma çevrildi' in json.dumps(olaylar, ensure_ascii=False)


def db_init_seed(conn):
    """Başlangıçtaki yarı mamul tohumlaması (db.init içindeki semis.seed): katalogdan çıkan parçayı temizler —
    eski revizyonların parçaları (ilk kanat çizimi, gövde servo kapakları) katalogda sayılır, silinmez / pasifleşmez."""
    semis.seed(conn)
    conn.commit()


if __name__ == '__main__':
    main()
