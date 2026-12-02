"""CAYMAZ V4 parça şeması (GÖKKUBBE, 2026-10-19).

V2'nin (app/plane_v2.py) kopyasıdır; farklar:
- Kanat parçaları L2, L3, R2, R3 ile burun parçaları 08 ve 09 yeniden çizildi ve ayrı parçalar oldu.
- Servolar kanada alındı (2026-12-02): kanat parçaları servo yuvalı yeni çizimdir (L2-V4G, L3-V4G, R2-V4G, R3-V4G;
  'L2 - V4 - GUNCEL SERVO' … G-code'ları), kanattaki flap kapaklarının yerine servo kapağı gelir (SERVO-KAPAK-V2G,
  'SERVO KAPAK_V2GÜNCEL' G-code'u, bir baskıda dördü) ve gövde üstündeki servo kapağı tasarımdan çıkar.
Diğer tüm parçalar V2 ile aynıdır (aynı yedek parça ürünü, aynı stok). Yeniden çizilen parçaların üstten 2B görünüşü
V2'deki karşılıklarıyla aynıdır: şekiller V2'den aynen alınır, yedek parça kaydı V2 parçasının resmini (aynı dosya) kullanır.

Önceki revizyonlar dondurulmuştur; o tarihlerde verilen siparişler kendi revizyonuyla (orders.schema_rev) üretilir,
parça listeleri değişmez:
- R1 (2026-11-12'ye dek): ilk kanat çizimi (L2-V4 … R3-V4, 'L2 - V3' … G-code'ları), flap kapağı, gövdede Servo Kapak V2.
- R2 (2026-12-02'ye dek): R1 ile aynı, gövdede Servo Kapak V3 (bir baskıda 4 adet).
"""
import copy
from functools import lru_cache

from . import plane as root
from . import plane_v2 as base

GROUPS = base.GROUPS
ASSEMBLY_SECTIONS = base.ASSEMBLY_SECTIONS
ELECTRONICS_PARTS = base.ELECTRONICS_PARTS
VIEWBOX = base.VIEWBOX

WING_COVER = 'SERVO-KAPAK-V2G'      # kanattaki servo kapağı (flap kapağının yerinde; tek baskıda dördü)
BODY_COVER_R1 = 'SERVO-KAPAK-V2'    # gövde üstündeki servo kapağı: ilk revizyon
BODY_COVER_R2 = 'SERVO-KAPAK-V3'    # gövde üstündeki servo kapağı: ikinci revizyon
NAMES = {WING_COVER: 'Servo Kapak V2 Güncel', BODY_COVER_R1: 'Servo Kapak V2', BODY_COVER_R2: 'Servo Kapak V3'}
# V2 parça kodu → V4 parça kodu. İlk çizim (R1 / R2 revizyonları):
CHANGED_OLD = {'L2': 'L2-V4', 'L3': 'L3-V4', 'R2': 'R2-V4', 'R3': 'R3-V4', '08-V2': '08-V4', '09': '09-V4'}
# güncel: servo yuvalı kanat parçaları, flap kapağı yerine servo kapağı
CHANGED = {**CHANGED_OLD, 'L2': 'L2-V4G', 'L3': 'L3-V4G', 'R2': 'R2-V4G', 'R3': 'R3-V4G', 'FLAP-KAPAK': WING_COVER}
NEW_PARTS = list(CHANGED.values())
# sonradan değişen parça: eski kod → yerine geçen kod (ürün ağacında yer değiştirir; semis.replace_parts)
REPLACED = {'L2-V4': 'L2-V4G', 'L3-V4': 'L3-V4G', 'R2-V4': 'R2-V4G', 'R3-V4': 'R3-V4G', 'FLAP-KAPAK': WING_COVER}
REMOVED = [BODY_COVER_R2]   # tasarımdan çıkan parça: ürün ağacından kalkar, yerine geçen yok
# R2 revizyonundaki siparişi güncel tasarıma çevirme (production.convert_to_current):
#   renew: yeni çizim — parça yeniden üretilir;  same: baskısı aynı, yalnız adı / yeri değişti — durumu korunur
#   ('SERVO KAPAK - V3' ile 'SERVO KAPAK_V2GÜNCEL' G-code'ları aynı dosyadır);  drop: kalkar, geçmişi yerine geçene taşınır
CONVERT_R2 = {'renew': {k: v for k, v in REPLACED.items() if v != WING_COVER},
              'same': {BODY_COVER_R2: WING_COVER},
              'drop': {'FLAP-KAPAK': WING_COVER}}


def v4(pid):
    return CHANGED.get(pid, pid)


def _body_cover(cover_id):
    """Gövde servo kapağı (yalnız eski revizyonlar; uçak koordinatları): gövde 02 parçası üzerinde, baskı ölçülerine
    (244×204 mm) uygun oranda dikdörtgen kapak, dört köşede vida deliği; gövde genişliğine (192) sığacak şekilde ölçeklenmiştir."""
    w, h = 146, 122
    cx, cy = 921, 1406
    x0, y0, x1, y1 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
    pts = root.box(x0, y0, x1, y1)
    holes = [[x, y, 3.0] for x in (x0 + 9, x1 - 9) for y in (y0 + 9, y1 - 9)]
    return {'id': cover_id, 'group': 'cover', 'side': 'M', 'name': NAMES[cover_id],
            'shapes': [{'pts': pts, 'holes': holes, 'slots': [], 'inner': []}]}


@lru_cache(maxsize=None)
def _build(changed, body_cover):
    """changed: (V2 kodu, V4 kodu) çiftleri; body_cover: gövde servo kapağının kodu (güncel tasarımda None)."""
    changed = dict(changed)
    parts = []
    for p in copy.deepcopy(base.build()):
        p['id'] = changed.get(p['id'], p['id'])
        if p['id'] in NAMES:
            p['name'] = NAMES[p['id']]
        if p.get('parent'):
            p['parent'] = changed.get(p['parent'], p['parent'])
        if p.get('hosts'):
            p['hosts'] = [changed.get(x, x) for x in p['hosts']]
        parts.append(p)
    if not body_cover:
        return parts
    cover = _body_cover(body_cover)
    pts = cover['shapes'][0]['pts']
    mid = [sum(x for x, _ in pts) / 4, sum(y for _, y in pts) / 4]
    structure = [p for p in parts if p['group'] not in ('cover', 'electronics')]
    cover['hosts'] = [p['id'] for p in structure if p['section'] == 'GOVDE' and root.in_poly(mid, p['shapes'][0]['pts'])]
    cover['area'] = round(root.poly_area(pts))
    cover['section'] = root.section_of(cover)
    cover['layer'] = root.layer_of(cover)
    ek = [p for p in parts if p['layer'] == 'electronics' and p['group'] == 'electronics']
    rest = [p for p in parts if p not in ek]
    return rest + [cover] + ek


def build():
    return _build(tuple(CHANGED.items()), None)


def part_ids():
    return [p['id'] for p in build()]


def plane_json():
    return {'viewBox': VIEWBOX, 'groups': GROUPS, 'sections': ASSEMBLY_SECTIONS, 'parts': build()}


class Revision:
    """Şemanın dondurulmuş eski revizyonu (modülle aynı arayüz): ilk kanat çizimi, flap kapağı ve gövde servo kapağı."""
    GROUPS, ASSEMBLY_SECTIONS, ELECTRONICS_PARTS, VIEWBOX, CHANGED = GROUPS, ASSEMBLY_SECTIONS, ELECTRONICS_PARTS, VIEWBOX, CHANGED_OLD

    def __init__(self, body_cover):
        self.BODY_COVER = body_cover
        self.NEW_PARTS = list(CHANGED_OLD.values()) + [body_cover]

    def build(self):
        return _build(tuple(CHANGED_OLD.items()), self.BODY_COVER)

    def part_ids(self):
        return [p['id'] for p in self.build()]

    def plane_json(self):
        return {'viewBox': VIEWBOX, 'groups': GROUPS, 'sections': ASSEMBLY_SECTIONS, 'parts': self.build()}


R1 = Revision(BODY_COVER_R1)   # 2026-11-12'den önceki siparişler: gövdede Servo Kapak V2
R2 = Revision(BODY_COVER_R2)   # 2026-12-02'den önceki siparişler: gövdede Servo Kapak V3
