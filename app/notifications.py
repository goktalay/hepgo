"""Kişiye özel bildirim sistemi (üst çubuktaki zil simgesi).

Uyarılardan farkı: her kullanıcı yalnızca kendisini ilgilendiren bildirimleri görür.
Her bildirim türü bir kayıttır: `roles` türü hangi rollerin göreceğini verir (None: rolden bağımsız,
kayıtlar kişiye göre süzülür), `fn(conn, user)` ise o kullanıcı için bekleyen kayıtları döndürür.
Yeni tür eklemek için NOTIFICATIONS'a kayıt eklenir. Bildirimler yalnızca okur; veri değiştirmez.
"""
import json
from datetime import date

from . import auth, catalogs, db


def _result(rows, names, href, detail=None, push=None, mails=None):
    return {'rows': rows, 'names': names, 'href': href, 'detail': detail, 'push': push, 'mails': mails}


def _field_tasks(conn, where, args=()):
    from .routers.field import _tasks   # döngüsel içe aktarmayı önlemek için burada
    return _tasks(conn, where, args)


# ---------- Depo

def warehouse_pending(conn, user):
    """Üretimi tamamlanıp depoya teslim edilmiş, depo onayı bekleyen parçalar."""
    rows = db.rows(conn.execute(
        '''SELECT op.id, op.part_id, op.delivered_to, o.code AS order_code
           FROM order_parts op JOIN orders o ON o.id = op.order_id
           WHERE op.state = 'DEPO' AND op.approved_at IS NULL ORDER BY op.finished_at'''))
    mine = sum(r['delivered_to'] == user['id'] for r in rows)
    return _result(rows, [f'{r["order_code"]} / {r["part_id"]}' for r in rows], '#/mrp/approvals',
                   f'{mine} tanesi size teslim edildi' if mine else None)


# ---------- Üretim

def production_errors(conn, user):
    """Hata verip yeniden üretime alınmayı bekleyen parçalar."""
    rows = db.rows(conn.execute(
        '''SELECT op.id, op.part_id, o.id AS order_id, o.code AS order_code,
                  (SELECT e.error_code FROM part_events e WHERE e.order_part_id = op.id AND e.event = 'HATA'
                   ORDER BY e.id DESC LIMIT 1) AS error_code
           FROM order_parts op JOIN orders o ON o.id = op.order_id
           WHERE op.state = 'HATA' AND o.status NOT IN ('TAMAMLANDI', 'HURDA') ORDER BY op.finished_at'''))
    orders = {r['order_id'] for r in rows}
    return _result(rows, [f'{r["order_code"]} / {r["part_id"]}' + (f' ({r["error_code"]})' if r['error_code'] else '')
                          for r in rows],
                   f'#/production/{rows[0]["order_id"]}' if len(orders) == 1 else '#/production',
                   'Yeniden üretime alınmalı')


def assembly_waiting(conn, user):
    """Montaj aşamasındaki uçaklar ve tamamlanmamış bölümleri."""
    rows = db.rows(conn.execute(
        """SELECT o.id, o.code, COALESCE(o.schema_rev, p.schema) AS schema FROM orders o JOIN products p ON p.id = o.product_id
           WHERE o.status IN ('MONTAJ', 'SAHADA_MONTAJ') ORDER BY o.id"""))
    names = []
    for r in rows:
        sections, _ = catalogs.sections(r['schema'])
        sections = {**sections, **{catalogs.electronics_step(p): f'Elektronik: {p}'
                                   for p in catalogs.electronics_parts(r['schema'])}, 'BIRLESTIRME': 'Birleştirme',
                    **({'KAPAK': 'Kapak'} if catalogs.cover_parts(r['schema']) else {})}
        done = {x[0] for x in conn.execute('SELECT step FROM assembly_steps WHERE order_id = ?', (r['id'],))}
        names.append(f'{r["code"]} ({", ".join(v for k, v in sections.items() if k not in done)})')
    return _result(rows, names, f'#/production/{rows[0]["id"]}' if len(rows) == 1 else '#/production',
                   'Bölüm çerçevesine tıklayıp montajı tamamlayın')


def electronics_waiting(conn, user):
    """Depoya alınmış, elektronik komponentleri henüz monte edilmemiş elektronik parçalar (elektronik kat, K04)."""
    rows = []
    for o in db.rows(conn.execute(
            """SELECT o.id, o.code, COALESCE(o.schema_rev, p.schema) AS schema FROM orders o JOIN products p ON p.id = o.product_id
               WHERE o.status NOT IN ('KALIBRASYON', 'SAHA_ONAY', 'TAMAMLANDI', 'HURDA') ORDER BY o.id""")):
        for pid in catalogs.electronics_parts(o['schema']):
            if conn.execute("SELECT 1 FROM order_parts WHERE order_id = ? AND part_id = ? AND state = 'DEPO' "
                            'AND approved_at IS NOT NULL', (o['id'], pid)).fetchone():
                rows.append({**o, 'part': pid})
    ids = {r['id'] for r in rows}
    return _result(rows, [f'{r["code"]} / {r["part"]}' for r in rows],
                   f'#/production/{rows[0]["id"]}' if len(ids) == 1 else '#/production',
                   'ELEKTRONİK görünümünde parçaya tıklayıp komponent montajını onaylayın')


def calibration_waiting(conn, user):
    """Montajı bitmiş, kalibrasyonu bekleyen uçaklar."""
    rows = db.rows(conn.execute("SELECT id, code FROM orders WHERE status = 'KALIBRASYON' ORDER BY id"))
    return _result(rows, [r['code'] for r in rows],
                   f'#/production/{rows[0]["id"]}' if len(rows) == 1 else '#/production',
                   'Uçağa tıklayıp kalibrasyon kontrol listesini doldurun')


def field_depot_pending(conn, user):
    """Kalibrasyonu bitmiş, saha deposuna alınmak için depocu onayı bekleyen uçaklar."""
    rows = db.rows(conn.execute("SELECT id, code FROM orders WHERE status = 'SAHA_ONAY' ORDER BY id"))
    return _result(rows, [r['code'] for r in rows], '#/mrp/approvals/aircraft', 'Onaylanınca uçak sahaya gidebilir')


def orders_overdue(conn, user):
    """Bitiş tarihi geçtiği hâlde montajı tamamlanmamış siparişler."""
    rows = db.rows(conn.execute(
        "SELECT id, code, end_date FROM orders WHERE status NOT IN ('TAMAMLANDI', 'HURDA') AND end_date IS NOT NULL "
        "AND end_date < ? ORDER BY end_date", (date.today().isoformat(),)))
    return _result(rows, [f'{r["code"]} (bitiş {r["end_date"]})' for r in rows], '#/orders')


# ---------- Yazıcı

def printers_down(conn, user):
    """Hata bildiren ya da ağdan ulaşılamayan yazıcılar."""
    rows = db.rows(conn.execute(
        "SELECT id, name, live_state FROM printers WHERE live_state IN ('HATA', 'CEVRIMDISI') "
        "AND maint_since IS NULL AND arge_since IS NULL"))
    from . import printer_layout
    rows.sort(key=lambda r: printer_layout.name_key(r['name']))
    errors = sum(r['live_state'] == 'HATA' for r in rows)
    offline = len(rows) - errors
    parts = [f'{errors} hata veriyor' if errors else '', f'{offline} çevrimdışı' if offline else '']
    return _result(rows, [r['name'] for r in rows], '#/printers', ', '.join(p for p in parts if p))


# ---------- Saha

def _missing_reports(tasks):
    rows = [(t, f) for t in tasks for f in t['flights'] if f['log_status'] != 'TAMAM']
    failed = sum(f['log_status'] == 'HATA' for _, f in rows)
    names = [f'{t["code"]} / {f["queue_no"] or f["order_code"]}' for t, f in rows]
    ids = {t['id'] for t, _ in rows}
    href = f'#/field/task/{next(iter(ids))}' if len(ids) == 1 else '#/field'
    return _result(rows, names, href, f'{failed} logun çözümlemesi hatalı' if failed else 'Uçuş logu yüklenmeli')


def field_reports_lead(conn, user):
    """Saha sorumlusu olduğu, bitmiş görevlerde raporu (analizi tamamlanmış logu) olmayan uçuşlar."""
    return _missing_reports(_field_tasks(conn, "t.lead_id = ? AND t.status IN ('GOREV_TAMAMLANDI', 'BASARISIZ')",
                                         (user['id'],)))


def field_reports_pilot(conn, user):
    """Pilot olarak görevli olduğu bitmiş görevlerde raporu olmayan uçuşlar (saha sorumlusu bildirimiyle çakışmaz)."""
    return _missing_reports(_field_tasks(
        conn, "t.status IN ('GOREV_TAMAMLANDI', 'BASARISIZ') AND COALESCE(t.lead_id, 0) != ? "
              "AND (t.pilot_id = ? OR t.id IN (SELECT task_id FROM field_task_staff WHERE user_id = ?))",
        (user['id'], user['id'], user['id'])))


def field_road_missing(conn, user):
    """Şoförü olduğu görevlerde eksik yol bilgisi. Görevin şoförü: araç girilmemişse ve (görev bittiyse) görev yeri;
    her aracın şoförü: kendi aracının başlangıç km'si, görev bittiyse bitiş km'si."""
    tasks = _field_tasks(conn, "t.status NOT IN ('BASLANGIC', 'IPTAL') AND (t.driver_id = ? OR "
                               "t.id IN (SELECT task_id FROM field_task_vehicles WHERE driver_id = ?))", (user['id'], user['id']))
    rows = []
    for t in tasks:
        finished = t['status'] != 'GOREVDE'
        missing = []
        if t['driver_id'] == user['id']:
            if not t['vehicles']:
                missing.append('araç')
            if finished and not t['location_id']:
                missing.append('görev yeri')
        for v in t['vehicles']:
            if v['driver_id'] != user['id'] and t['driver_id'] != user['id']:
                continue
            need = ['başlangıç km'] + (['bitiş km'] if finished else [])
            gaps = [k for k in need if v['start_km' if k == 'başlangıç km' else 'end_km'] is None]
            if gaps:
                missing.append(f'{v["plate"]} {", ".join(gaps)}')
        if missing:
            rows.append((t, missing))
    ids = [t['id'] for t, _ in rows]
    return _result(rows, [f'{t["code"]}: {"; ".join(m)}' for t, m in rows],
                   f'#/field/task/{ids[0]}' if len(ids) == 1 else '#/field', "Yol Yönetimi'nden girilmeli")


def field_assigned(conn, user):
    """Kullanıcının görevli (personel, şoför ya da saha sorumlusu) olduğu, henüz başlamamış görevler."""
    tasks = _field_tasks(
        conn, "t.status = 'BASLANGIC' AND (t.driver_id = ? OR t.lead_id = ? OR t.pilot_id = ? OR "
              "t.id IN (SELECT task_id FROM field_task_staff WHERE user_id = ?) OR "
              "t.id IN (SELECT task_id FROM field_task_vehicles WHERE driver_id = ?)) AND COALESCE(t.created_by, 0) != ?",
        (user['id'],) * 6)
    return _result(tasks, [f'{t["code"]}' + (f' – {t["location_name"]}' if t['location_name'] else '') for t in tasks],
                   f'#/field/task/{tasks[0]["id"]}' if len(tasks) == 1 else '#/field', 'Görev henüz başlamadı')


def sim_assigned(conn, user):
    """Uçuş Simülatörü §27: bana atanan (başkasının tasarladığı), henüz uçmadığım kayıtlı simülasyonlar. İlk uçuşla kendiliğinden düşer."""
    from .flightsim_presets import atanan_bekleyenler
    if 'drone.sim' not in (user.get('modules') or []):
        return _result([], [], '#/drone/sim')
    rows = atanan_bekleyenler(conn, user['id'])
    return _result(rows, [r['name'] + (f' ({r["created_by_name"]})' if r.get('created_by_name') else '') for r in rows],
                   f'#/drone/sim?tab=saved&preset={rows[0]["id"]}' if len(rows) == 1 else '#/drone/sim?tab=saved', 'Kayıtlı Simülasyonlar › Başlat')


def sim_match_invite(conn, user):
    """Uçuş Simülatörü §33: bekleme salonunda beni bekleyen karşılaşma davetleri (tıklayınca salona; gelince ya da karşılaşma başlayınca düşer)."""
    if 'drone.sim' not in (user.get('modules') or []):
        return _result([], [], '#/drone/sim')
    from .flightsim_match import MANAGER
    rows = MANAGER.davetler(user['id'])
    return _result(rows, [f"{r['host_name']} · #{r['id']}" for r in rows], f'#/drone/sim/match/{rows[0]["id"]}' if rows else '#/drone/sim?tab=matches',
                   'Bekleme salonuna katılın')


def signatures_pending(conn, user):
    """Kullanıcının imzasını bekleyen evraklar (herkes; tıklayınca evrak ve İmzala / Reddet / Vazgeç)."""
    rows = db.rows(conn.execute(
        '''SELECT s.id, d.title, u.full_name AS requested_by_name FROM document_signatures s
           JOIN documents d ON d.id = s.document_id LEFT JOIN users u ON u.id = s.requested_by
           WHERE s.signer_id = ? AND s.status = 'BEKLIYOR' ORDER BY s.requested_at''', (user['id'],)))
    return _result(rows, [f'{r["title"]} ({r["requested_by_name"] or "—"})' for r in rows],
                   f'#/sign/{rows[0]["id"]}' if len(rows) == 1 else '#/sign', 'Evrakı görüp imzalayın ya da reddedin')


def spares_low(conn, user):
    """Stoğu bir mamulün (CAYMAZ) montajına yetmeyen yedek parçalar."""
    from . import spares
    rows = [r for r in spares.summary(conn) if r['per_aircraft'] and r['stock'] < r['per_aircraft']]
    return _result(rows, [f'{r["code"]}: stok {r["stock"]}, gereken {r["per_aircraft"]}' for r in rows], '#/mrp/semi',
                   'Yedek parça siparişi açın (Sipariş Yönetimi)')


def calendar_due(conn, user):
    """Takvim: bugünkü randevular ve zamanı gelmiş, tamamlanmamış hatırlatmalar (oluşturan ya da katılımcı)."""
    from .routers.crm import due_for
    rows = due_for(conn, user['id'])
    names = [f'{r["starts_at"][11:16]} {r["title"]}' + (f' ({r["subject_name"]})' if r['subject_name'] else '') for r in rows]
    return _result(rows, names, rows[0]['href'] if rows else '#/companies', 'Randevu ve hatırlatmalarınız')


# ---------- Sekreterya

def guest_visit(conn, user):
    """Görüşülecek kişi olarak ilişkilendirildiğiniz, bugün gelmiş, henüz çıkmamış ve Misafirlerim'de görmediğiniz misafirler."""
    rows = db.rows(conn.execute(
        '''SELECT g.id, g.code, g.purpose, g.arrived_at,
                  (SELECT group_concat(full_name, ', ') FROM guest_visit_people WHERE visit_id = g.id) AS names
           FROM guest_visits g JOIN guest_visit_hosts h ON h.visit_id = g.id
           WHERE h.user_id = ? AND h.seen_at IS NULL AND g.left_at IS NULL AND substr(g.arrived_at, 1, 10) = ? ORDER BY g.arrived_at''',
        (user['id'], date.today().isoformat())))
    return _result(rows, [f'{r["arrived_at"][11:16]} {r["names"] or r["code"]}' + (f' ({r["purpose"]})' if r['purpose'] else '')
                          for r in rows], '#/my-guests', 'Sekreterya misafirinizi kaydetti')


def cargo_waiting(conn, user):
    """Size gelen, teslim almadığınız kargolar."""
    rows = db.rows(conn.execute(
        'SELECT id, carrier, description, created_at FROM cargo WHERE recipient_id = ? AND delivered_at IS NULL ORDER BY created_at',
        (user['id'],)))
    return _result(rows, [r['carrier'] or r['description'] or 'Kargo' for r in rows], '#/my-cargo', 'Sekreteryadan teslim alın')


def call_waiting(conn, user):
    """Sizi arayan, henüz tamamlamadığınız (geri dönmediğiniz) telefonlar."""
    rows = db.rows(conn.execute(
        'SELECT id, caller_name, caller_company, created_at FROM phone_calls WHERE target_id = ? AND done_at IS NULL ORDER BY created_at',
        (user['id'],)))
    return _result(rows, [r['caller_name'] + (f' ({r["caller_company"]})' if r['caller_company'] else '') for r in rows], '#/my-calls',
                   'Geri dönüp tamamlayın')


def meeting_invites(conn, user):
    """Yanıt bekleyen toplantı davetleri."""
    from .routers.meetings import pending_invites
    rows = pending_invites(conn, user['id'])
    return _result(rows, [f'{r["title"]} ({r["starts_at"][8:10]}.{r["starts_at"][5:7]} {r["starts_at"][11:16]})' for r in rows],
                   f'#/meetings/{rows[0]["id"]}' if len(rows) == 1 else '#/meetings', 'Katılım durumunuzu bildirin')


def meeting_soon(conn, user):
    """Hatırlatma zamanı gelen toplantılar (toplantıdan önce seçilen süre kadar)."""
    from .routers.meetings import soon
    rows = soon(conn, user['id'])
    return _result(rows, [f'{r["starts_at"][11:16]} · {r["title"]}' + (f' · {r["location"]}' if r['location'] else '') for r in rows],
                   f'#/meetings/{rows[0]["id"]}' if len(rows) == 1 else '#/meetings', 'Toplantı yaklaşıyor')


def mail_unread(conn, user):
    """Bağlı mail hesaplarının gelen kutularındaki okunmamış e-postalar. Bildirimde YALNIZ gönderen + konu gösterilir
    (mail içeriği / önizleme gösterilmez). names: 'gönderen\\nkonu' (arayüz iki satır: üstte kimden, altında konu)."""
    from .routers.mail import unread_preview
    n, items = unread_preview(conn, user)
    rows = [{'id': i} for i in range(n)]
    if not n:
        return _result(rows, [], '#/mail')
    who = lambda x: (x['from'].get('name') or x['from'].get('email') or '').strip()[:80]
    names = [f"{who(x)}\n{x['subject'][:200]}" for x in items]   # gönderen + konu; içerik YOK
    mails = [{'box_id': x['box_id'], 'uid': x['uid'], 'folder': x.get('folder') or 'inbox',
              'from': who(x), 'subject': (x['subject'] or '')[:200]} for x in items]
    if n > len(items):
        names.append(f'+{n - len(items)} okunmamış e-posta daha')
    href = f"#/mail/{items[0]['box_id']}/m/{items[0]['uid']}" if n == 1 and items else '#/mail'
    push = None
    if items:
        x = items[0]
        push = {'title': f"✉️ {who(x)}" + (f' (+{n - 1})' if n > 1 else ''), 'body': x['subject'][:200]}   # içerik YOK
    return _result(rows, names or [f'{n} okunmamış e-posta'], href, 'Okumak için açın', push=push, mails=mails)


def announcements_unread(conn, user):
    """Okunmamış duyurular (açınca okundu sayılır)."""
    from .routers.announcements import unread_for
    rows = unread_for(conn, user['id'])
    return _result(rows, [r['title'] for r in rows], '#/announcements', 'Okumak için açın')


def hr_leave_pending(conn, user):
    """İnsan Kaynakları: onay bekleyen izin talepleri."""
    from .routers.hr import pending_leaves
    rows = pending_leaves(conn)
    return _result(rows, [f'{r["employee_name"]} · {r["req_start"][8:10]}.{r["req_start"][5:7]}–{r["req_end"][8:10]}.{r["req_end"][5:7]}'
                          for r in rows], '#/hr/leaves', 'Tarihleri kontrol edip onaylayın ya da reddedin')


def leave_decided(conn, user):
    """İzin talebim sonuçlandı (İzinlerim açılınca görüldü sayılır)."""
    from .routers.hr import decided_unseen
    rows = decided_unseen(conn, user['id'])
    return _result(rows, [f'{"Onaylandı" if r["status"] == "ONAYLANDI" else "Reddedildi"} · '
                          f'{(r["start_date"] or r["req_start"])[8:10]}.{(r["start_date"] or r["req_start"])[5:7]}' for r in rows],
                   '#/my-leaves', 'İzin talebinizin sonucunu görün')


def interview_pending(conn, user):
    """Katılımcısı olduğum mülakatlar: yaklaşanlar ve değerlendirmemi bekleyenler (Kişisel › Mülakatlarım)."""
    from .routers.hr import my_interviews
    rows = [r for r in my_interviews(conn, user) if r['pending']]
    return _result(rows, [f"{r['candidate']} · {r['start_at'][8:10]}.{r['start_at'][5:7]} {r['start_at'][11:16]}" for r in rows], '#/my-interviews',
                   'Katılacağınız / değerlendirmenizi bekleyen mülakatlar')


def duty_pending(conn, user):
    """Onayımı bekleyen görev formları (approver ya da Patron / İK)."""
    from .routers.hr import pending_duties_for
    rows = pending_duties_for(conn, user)
    return _result(rows, [f'{r["employee_name"]} · {r["destination"]}' for r in rows],
                   '#/my-duties/pending', 'Görev formunu onaylayın ya da reddedin')


def duty_decided(conn, user):
    """Oluşturduğum görev formu sonuçlandı (Görevlerim açılınca görüldü sayılır)."""
    from .routers.hr import duties_decided_unseen
    rows = duties_decided_unseen(conn, user['id'])
    return _result(rows, [f'{"Onaylandı" if r["status"] == "ONAYLANDI" else "Reddedildi"} · {r["destination"]}' for r in rows],
                   '#/my-duties', 'Görev formunuzun sonucunu görün')


def material_review(conn, user):
    """Hurdaya ayrılan uçağın içindeki malzemeler değerlendirilmedi (hurda / sağlam)."""
    from .routers.mrp import pending_reviews
    rows = pending_reviews(conn)
    if not rows:
        return _result([], [], '#/field/flights')
    fid = conn.execute('SELECT id FROM field_flights WHERE order_id = ? ORDER BY id DESC LIMIT 1', (rows[0]['id'],)).fetchone()
    return _result(rows, [r['queue_no'] or r['code'] for r in rows], f'#/field/flight/{fid[0]}' if fid and len(rows) == 1 else '#/field/flights',
                   'Uçağın içindeki malzemeler hurda mı, sağlam mı?')


def purchase_approval(conn, user):
    """Sistem Yöneticisi: onay bekleyen satın alma talepleri."""
    from .routers.purchasing import pending_approvals
    rows = pending_approvals(conn)
    return _result(rows, [f'{r["code"]} {r["title"]}' for r in rows],
                   f'#/purchasing/requests/{rows[0]["id"]}' if len(rows) == 1 else '#/purchasing/requests', 'Kalemleri inceleyip onaylayın ya da reddedin')


def purchase_decided(conn, user):
    """Açtığım satın alma talebi onaylandı / reddedildi (talep açılınca görüldü sayılır)."""
    from .routers.purchasing import decided_unseen
    rows = decided_unseen(conn, user['id'])
    return _result(rows, [f'{r["code"]} {"onaylandı" if r["status"] == "ONAYLANDI" else "reddedildi"}' for r in rows],
                   f'#/purchasing/requests/{rows[0]["id"]}' if len(rows) == 1 else '#/purchasing/requests', 'Talebinizin sonucunu görün')


def direct_part_pending(conn, user):
    """Sistem Yöneticisi: doğrudan depoya ekleme (basılmış) onayı bekleyen parçalar."""
    rows = db.rows(conn.execute(
        """SELECT d.id, o.id AS order_id, o.code, op.part_id, pr.name AS printer_name
           FROM direct_part_requests d JOIN order_parts op ON op.id = d.order_part_id JOIN orders o ON o.id = op.order_id
           LEFT JOIN printers pr ON pr.id = d.printer_id WHERE d.status = 'BEKLIYOR' ORDER BY d.requested_at"""))
    return _result(rows, [f'{r["code"]} / {r["part_id"]} → {r["printer_name"] or "?"}' for r in rows],
                   f'#/production/{rows[0]["order_id"]}' if rows else '#/production',
                   'Parçayı basılmış kabul edip depo onayına gönderin ya da reddedin')


def radio_invites(conn, user):
    rows = db.rows(conn.execute(
        '''SELECT c.id, c.name, u.full_name FROM radio_members m JOIN radio_channels c ON c.id = m.channel_id
           LEFT JOIN users u ON u.id = m.invited_by WHERE m.user_id = ? AND m.status = 'DAVET' ORDER BY m.invited_at DESC''', (user['id'],)))
    return _result(rows, [f'{r["full_name"] or "Bir kullanıcı"}: {r["name"]}' for r in rows], '#/settings/radio', 'Onaylamak için açın')


def ai_change_pending(conn, user):
    rows = db.rows(conn.execute(
        '''SELECT r.id, r.summary, u.full_name FROM ai_change_requests r JOIN users u ON u.id = r.user_id
           WHERE r.status = 'BEKLIYOR' ORDER BY r.id DESC'''))
    return _result(rows, [f'{r["full_name"]}: {r["summary"]}' for r in rows], '#/sysconfig/ai-changes', 'Onaylamak için açın')


def kvkk_requests_pending(conn, user):
    """Yönetici: açık KVKK veri sahibi başvuruları (erişim/silme/itiraz)."""
    rows = db.rows(conn.execute(
        '''SELECT r.id, r.kind, u.full_name FROM kvkk_requests r JOIN users u ON u.id = r.user_id
           WHERE r.status = 'open' ORDER BY r.created_at DESC'''))
    kinds = {'export': 'veri kopyası', 'delete': 'silme', 'object': 'itiraz'}
    return _result(rows, [f'{r["full_name"]}: {kinds.get(r["kind"], r["kind"])}' for r in rows],
                   '#/sysconfig/kvkk', 'Başvuruyu inceleyip kapatın')


def ai_change_decided(conn, user):
    rows = db.rows(conn.execute(
        '''SELECT id, summary, status FROM ai_change_requests
           WHERE user_id = ? AND status != 'BEKLIYOR' AND seen_at IS NULL ORDER BY id DESC''', (user['id'],)))
    lbl = {'ONAYLANDI': 'onaylandı ve uygulandı', 'RED': 'reddedildi', 'HATA': 'onaylandı ama uygulanamadı'}
    return _result(rows, [f'{r["summary"]} — {lbl.get(r["status"], r["status"])}' for r in rows], '#/', None)


def tickets_waiting(conn, user):
    """Merkez: firmalardan gelen, yanıt bekleyen destek talepleri (yalnızca merkez modunda, talep yetkilisine)."""
    from . import config
    if not config.FEDERATION_CENTRAL or 'tickets' not in user.get('modules', []):
        return _result([], [], '#/tickets')
    rows = db.rows(conn.execute(
        "SELECT id, code, company_name, subject FROM tickets WHERE support_unread > 0 AND status NOT IN ('kapali') ORDER BY updated_at DESC"))
    href = f'#/tickets/t/{rows[0]["id"]}' if len(rows) == 1 else '#/tickets/list'
    return _result(rows, [f'{r["company_name"] or ""}: {r["subject"]}' for r in rows], href, 'Yanıtlamak için açın')


def chats_waiting(conn, user):
    """Merkez: canlı destekte sırada bekleyen firmalar (destek ekibine)."""
    from . import config
    if not config.FEDERATION_CENTRAL or 'tickets' not in user.get('modules', []):
        return _result([], [], '#/tickets/live')
    rows = db.rows(conn.execute("SELECT id, code, company_name, topic FROM support_chats WHERE status = 'waiting' ORDER BY created_at"))
    return _result(rows, [f'{r["company_name"] or ""}: {r["topic"] or "Canlı destek"}' for r in rows], '#/tickets/live', 'Sohbeti almak için açın')


def support_replies(conn, user):
    """Firma: merkezden gelen, okunmamış destek yanıtları ve canlı destek mesajları."""
    from . import central_client, config
    if config.FEDERATION_CENTRAL or 'uyelik' not in user.get('modules', []):
        return _result([], [], '#/uyelik/tickets')
    d = central_client.support_unread()
    rows = d['tickets'] + d['chats']
    names = [f'{t["code"]}: {t["subject"]}' for t in d['tickets']] + [f'Canlı destek: {c.get("assignee_name") or "Destek"}' for c in d['chats']]
    href = f'#/uyelik/live/{d["chats"][0]["id"]}' if d['chats'] else (f'#/uyelik/tickets/{d["tickets"][0]["id"]}' if len(d['tickets']) == 1 else '#/uyelik/tickets')
    return _result(rows, names, href, 'Yanıtı okumak için açın')


def contracts_pending(conn, user):
    """Firma: Merkez'in yayınladığı, onay bekleyen zorunlu üyelik sözleşmeleri (firma yöneticisine)."""
    from . import central_client, config
    if config.FEDERATION_CENTRAL or 'uyelik' not in user.get('modules', []):
        return _result([], [], '#/uyelik/contracts')
    rows = central_client.pending_contracts()
    return _result(rows, [f"{r['title']} (v{r['version']})" for r in rows], '#/uyelik/contracts', 'Okuyup onaylamak için açın')


def certs_expiring(conn, user):
    """Sertifikasyon: geçerlilik süresi 60 gün içinde dolacak ya da dolmuş (durumu hâlâ geçerli/askıda) sertifikalar."""
    if 'certs' not in user.get('modules', []):
        return _result([], [], '#/certs')
    from datetime import date, timedelta
    lim = (date.today() + timedelta(days=60)).isoformat()
    rows = db.rows(conn.execute("""SELECT id, name, expiry_date FROM certs WHERE status IN ('gecerli','askida')
                                   AND expiry_date IS NOT NULL AND expiry_date != '' AND expiry_date <= ? ORDER BY expiry_date""", (lim,)))
    today = date.today().isoformat()
    names = [f"{r['name']} — {'süresi doldu' if r['expiry_date'] < today else 'bitiş ' + r['expiry_date'][8:10] + '.' + r['expiry_date'][5:7] + '.' + r['expiry_date'][:4]}" for r in rows]
    return _result(rows, names, f"#/certs/{rows[0]['id']}" if len(rows) == 1 else '#/certs', 'Yenileme sürecini başlatın')


def audits_upcoming(conn, user):
    """Sertifikasyon: 14 gün içindeki planlı denetimler."""
    if 'certs' not in user.get('modules', []):
        return _result([], [], '#/certs/audits')
    from datetime import date, timedelta
    t0, t1 = date.today().isoformat(), (date.today() + timedelta(days=14)).isoformat()
    rows = db.rows(conn.execute("""SELECT a.id, a.date, a.cert_id, c.name FROM cert_audits a JOIN certs c ON c.id=a.cert_id
                                   WHERE a.result='planlandi' AND a.date BETWEEN ? AND ? ORDER BY a.date""", (t0, t1)))
    return _result(rows, [f"{r['name']} · {r['date'][8:10]}.{r['date'][5:7]}" for r in rows],
                   f"#/certs/{rows[0]['cert_id']}" if len(rows) == 1 else '#/certs/audits', 'Denetim hazırlığı')


def fleet_due(conn, user):
    """Araç Yönetimi: 30 gün içinde (ya da geçmiş) muayene, trafik sigortası, kasko, kira bitişi, periyodik bakım (tarih / km)."""
    if 'fleet' not in user.get('modules', []):
        return _result([], [], '#/fleet')
    from . import fleet
    rows, names = [], []
    for v in db.rows(conn.execute('SELECT * FROM field_vehicles WHERE active = 1 ORDER BY plate')):
        for d in fleet.dues(v, fleet.km_now(conn, v['id']) if v['next_service_km'] else None):
            rows.append({'id': v['id'], 'key': d['key']})
            if 'km' in d:
                when = f"{d['left_km']} km kaldı" if d['left_km'] > 0 else 'km doldu'
            else:
                when = 'geçti' if d['days'] < 0 else f"{d['date'][8:10]}.{d['date'][5:7]}.{d['date'][:4]}"
            names.append(f"{v['plate']} · {d['label']} — {when}")
    ids = {r['id'] for r in rows}
    return _result(rows, names, f"#/fleet/{rows[0]['id']}" if len(ids) == 1 else '#/fleet', 'Randevu / yenileme planlayın')


def vehicle_assign_pending(conn, user):
    """Personele zimmetlenen ve henüz uygulamada teslim alındığı onaylanmamış araç."""
    rows = db.rows(conn.execute('''SELECT a.id, v.plate FROM vehicle_assignments a JOIN field_vehicles v ON v.id = a.vehicle_id
                                   WHERE a.user_id = ? AND a.end_date IS NULL AND a.accepted_at IS NULL''', (user['id'],)))
    return _result(rows, [f"{r['plate']} — zimmet formunu okuyup onaylayın" for r in rows], '#/my-vehicles', 'Teslim aldığınızı onaylayın')


def live_now(conn, user):
    """Şu an canlı yayın yapanlar (kendi yayını hariç) — yayın bitene kadar kalır; tıklayan yayına katılır."""
    from . import feed
    if not feed.can_see_home(user.get('modules', [])):
        return _result([], [], '#/home')
    rows = db.rows(conn.execute('''SELECT s.id, s.title, u.full_name FROM live_streams s JOIN users u ON u.id = s.user_id
                                   WHERE s.status = 'live' AND s.user_id != ? ORDER BY s.started_at DESC''', (user['id'],)))
    names = [f"🔴 {r['full_name']}" + (f": {r['title']}" if r['title'] else ' canlı yayında') for r in rows]
    return _result(rows, names, f"#/live/{rows[0]['id']}" if rows else '#/home', 'Katılmak için dokunun')


def feed_removed(conn, user):
    """Paylaşımınız sistem sahibi tarafından sebep yazılarak kaldırıldı (sebebi görmek için açın; açınca görüldü sayılır)."""
    from . import feed
    rows = feed.removed_unseen(conn, user['id'])
    return _result(rows, [f'{r["removed_reason"]} — "{feed.snippet(r["text"], r["media"])}"' for r in rows], '#/home?removed=1',
                   'Kaldırılan paylaşımınızı ve sebebini görün')


def feed_new(conn, user):
    """Şirketten Haberler: görmediğiniz yeni paylaşımlar (tıklayınca ana ekran; ana ekranda görünce kalkar)."""
    from . import feed
    if not feed.can_see_home(user.get('modules', [])):   # yalnız-Güvenlik / rolsüz: ana ekranı göremez → temizlenemeyen bildirim olmasın
        return _result([], [], '#/home')
    rows = feed.unseen_posts(conn, user['id'])
    return _result(rows, [f'{r["author_name"]}: {feed.snippet(r["text"], r["media"])}' for r in rows], '#/home', 'Ana ekranda görmek için açın')


def integrations_offline(conn, user):
    """Ayarlı ama ulaşılamayan entegrasyonlar (düzenli denetim: integration_health)."""
    from . import integration_health
    rows = [{'id': g, 'title': t, 'message': m, 'since': s} for g, t, m, s in integration_health.offline(conn)]
    return _result(rows, [r['title'] for r in rows], '#/sysconfig/integrations',
                   '; '.join(f"{r['title']}: {r['message']}" for r in rows)[:300] or None)


def file_shared(conn, user):
    """Dosya Yöneticisi: kullanıcıyla (ya da rolüyle) paylaşılmış, henüz "Benimle paylaşılanlar"da görülmemiş dosya /
    klasörler. Kendi düğümleri sayılmaz. Görüldü işareti /api/fm/shared açılınca konur (fm_share_seen)."""
    roles = user.get('roles') or []
    conds = ['(fs.target_type = ? AND fs.target_user_id = ?)']
    args = ['user', user['id']]
    if roles:
        ph = ','.join('?' * len(roles))
        conds.append(f'(fs.target_type = ? AND fs.target_role IN ({ph}))')
        args += ['role', *roles]
    where = ' OR '.join(conds)
    rows = db.rows(conn.execute(
        f'''SELECT fs.id, fs.node_id, n.name, u.full_name AS sharer
            FROM fm_shares fs JOIN fm_nodes n ON n.id = fs.node_id LEFT JOIN users u ON u.id = fs.shared_by
            WHERE n.owner_id != ? AND ({where})
              AND NOT EXISTS (SELECT 1 FROM fm_share_seen s WHERE s.share_id = fs.id AND s.user_id = ?)
            ORDER BY fs.created_at DESC''',
        (user['id'], *args, user['id'])))
    if not rows:
        return _result([], [], '#/my-files')
    return _result(rows, [f'{r["name"]} · {r["sharer"] or "—"}' for r in rows], '#/my-files')


def task_assigned(conn, user):
    """Kullanıcıya atanan ve bugün bekleyen (tamamlanmamış) günlük görevler."""
    from .routers.usertasks import pending_for
    rows = pending_for(conn, user['id'])
    return _result(rows, [r['title'] for r in rows], '#/my-tasks', 'Size atanan günlük görevler')


def todo_pending(conn, user):
    """Bana verilen açık TODO görevleri (bekleyen + devam eden)."""
    from .routers.todos import pending_for
    rows = pending_for(conn, user['id'])
    return _result(rows, [r['title'] for r in rows], '#/my-todos', 'Yapılacaklar')


def todo_done(conn, user):
    """Verdiğim TODO görevlerinden tamamlanmış ama sonucunu henüz görmediklerim."""
    from .routers.todos import done_unseen_for
    rows = done_unseen_for(conn, user['id'])
    return _result(rows, [f"{r['assignee_name']} · {r['title']}" for r in rows], '#/my-todos/given')


NOTIFICATIONS = [
    {'key': 'tickets-waiting', 'roles': None, 'fn': tickets_waiting, 'title': 'Yanıt bekleyen destek talebi'},
    {'key': 'radio-invite', 'roles': None, 'fn': radio_invites, 'title': 'Telsiz kanalı daveti'},
    {'key': 'integrations-offline', 'roles': [auth.ADMIN], 'fn': integrations_offline, 'title': 'Çevrimdışı entegrasyon'},
    {'key': 'ai-change-pending', 'roles': [auth.ADMIN], 'fn': ai_change_pending, 'title': 'Yapay zeka değişiklik talebi onay bekliyor'},
    {'key': 'kvkk-requests', 'roles': [auth.ADMIN], 'fn': kvkk_requests_pending, 'title': 'KVKK veri başvurusu bekliyor'},
    {'key': 'ai-change-decided', 'roles': None, 'fn': ai_change_decided, 'title': 'Yapay zeka değişiklik talebin sonuçlandı'},
    {'key': 'direct-part-pending', 'roles': [auth.ADMIN], 'fn': direct_part_pending, 'title': 'Doğrudan depo ekleme onayı bekliyor'},
    {'key': 'purchase-approval', 'roles': [auth.ADMIN], 'fn': purchase_approval, 'title': 'Onay bekleyen satın alma talebi'},
    {'key': 'purchase-decided', 'roles': [auth.PURCHASING, auth.ADMIN], 'fn': purchase_decided, 'title': 'Satın alma talebiniz sonuçlandı'},
    {'key': 'material-review', 'roles': [auth.FIELD_LEAD, auth.WAREHOUSE_MANAGER, auth.MRP_LEAD], 'fn': material_review,
     'title': 'Hurda uçağın malzemeleri değerlendirilmedi'},
    {'key': 'hr-leave-pending', 'roles': [auth.HR], 'fn': hr_leave_pending, 'title': 'Onay bekleyen izin talebi'},
    {'key': 'leave-decided', 'roles': None, 'fn': leave_decided, 'title': 'İzin talebiniz sonuçlandı'},
    {'key': 'interview-pending', 'roles': None, 'fn': interview_pending, 'title': 'Mülakat: katılım / değerlendirme bekliyor'},
    {'key': 'duty-pending', 'roles': None, 'fn': duty_pending, 'title': 'Onay bekleyen görev formu'},
    {'key': 'duty-decided', 'roles': None, 'fn': duty_decided, 'title': 'Görev formunuz sonuçlandı'},
    {'key': 'announcements', 'roles': None, 'fn': announcements_unread, 'title': 'Yeni duyuru'},
    {'key': 'guest-visit', 'roles': None, 'fn': guest_visit, 'title': 'Misafiriniz geldi'},
    {'key': 'cargo-waiting', 'roles': None, 'fn': cargo_waiting, 'title': 'Kargonuz var'},
    {'key': 'call-waiting', 'roles': None, 'fn': call_waiting, 'title': 'Sizi arayanlar var'},
    {'key': 'meeting-soon', 'roles': None, 'fn': meeting_soon, 'title': 'Toplantı yaklaşıyor'},
    {'key': 'meeting-invite', 'roles': None, 'fn': meeting_invites, 'title': 'Toplantı daveti'},
    {'key': 'mail-unread', 'roles': None, 'fn': mail_unread, 'title': 'Okunmamış e-posta'},
    {'key': 'calendar-due', 'roles': None, 'fn': calendar_due, 'title': 'Takvim: bugün ve zamanı gelen'},
    {'key': 'spares-low', 'roles': [auth.PRODUCTION_MANAGER, auth.WAREHOUSE_MANAGER, auth.MRP_LEAD], 'fn': spares_low,
     'title': 'Stoğu yetmeyen yedek parça'},
    {'key': 'signature-pending', 'roles': None, 'fn': signatures_pending, 'title': 'İmzanızı bekleyen evrak'},
    {'key': 'warehouse-pending', 'roles': [auth.WAREHOUSE_MANAGER], 'fn': warehouse_pending,
     'title': 'Depo onayı bekleyen parça'},
    {'key': 'production-error', 'roles': [auth.PRODUCTION_MANAGER, auth.PRODUCTION_LEAD], 'fn': production_errors,
     'title': 'Hata veren parça'},
    {'key': 'field-depot-pending', 'roles': [auth.WAREHOUSE_MANAGER], 'fn': field_depot_pending,
     'title': 'Saha deposu onayı bekleyen uçak'},
    {'key': 'assembly-waiting', 'roles': [auth.PRODUCTION_MANAGER, auth.PRODUCTION_LEAD, auth.ASSEMBLER],
     'fn': assembly_waiting, 'title': 'Montajı bekleyen uçak'},
    {'key': 'electronics-waiting', 'roles': [auth.ELECTRONICS], 'fn': electronics_waiting,
     'title': 'Elektronik montajı bekleyen kat'},
    {'key': 'calibration-waiting', 'roles': [auth.PRODUCTION_MANAGER, auth.PRODUCTION_LEAD, auth.ASSEMBLER],
     'fn': calibration_waiting, 'title': 'Kalibrasyonu bekleyen uçak'},
    {'key': 'orders-overdue', 'roles': [auth.PRODUCTION_MANAGER], 'fn': orders_overdue,
     'title': 'Bitiş tarihi geçmiş sipariş'},
    {'key': 'printers-down', 'roles': [auth.PRINTER_MAINTAINER], 'fn': printers_down,
     'title': 'Bakım gerektiren yazıcı'},
    {'key': 'field-report-lead', 'roles': [auth.FIELD_LEAD], 'fn': field_reports_lead,
     'title': 'Raporu eksik uçuş'},
    {'key': 'field-report-pilot', 'roles': [auth.PILOT], 'fn': field_reports_pilot,
     'title': 'Raporu eksik uçuş'},
    {'key': 'field-road', 'roles': [auth.DRIVER], 'fn': field_road_missing,
     'title': 'Yol bilgisi girilmemiş görev'},
    {'key': 'field-assigned', 'roles': None, 'fn': field_assigned,
     'title': 'Size atanan saha görevi'},
    # Uçuş Simülatörü §27: anlık push'u routers/flightsim_presets (atama anında) atar; tarama ikinci kez atmasın
    {'key': 'sim-assigned', 'roles': None, 'fn': sim_assigned, 'title': 'Size bir simülasyon atandı', 'push': False},
    # §33 karşılaşma daveti: anlık push'u flightsim_match._davet_bildir (oluşturma anında) atar
    {'key': 'sim-match-invite', 'roles': None, 'fn': sim_match_invite, 'title': 'Karşılaşma daveti', 'push': False},
    # Sonda: dakikalık push taramasında önemli bildirimlerin önüne geçmesin. push=False: telefon bildirimini paylaşım
    # anında routers/feed._announce atar; tarama aynı artış için ikinci kez atmasın (çift bildirim olmasın).
    {'key': 'feed-new', 'roles': None, 'fn': feed_new, 'title': 'Şirketten Haberler: yeni paylaşım', 'push': False},
    {'key': 'feed-removed', 'roles': None, 'fn': feed_removed, 'title': 'Paylaşımınız kaldırıldı', 'push': False},
    # Telefon bildirimini yayın başlarken routers/live atar (aynı etiketle bitince günceller); tarama ikinci kez atmasın
    {'key': 'live-now', 'roles': None, 'fn': live_now, 'title': 'Canlı yayın', 'push': False},
    {'key': 'certs-expiring', 'roles': None, 'fn': certs_expiring, 'title': 'Süresi yaklaşan / dolan sertifika'},
    {'key': 'audits-upcoming', 'roles': None, 'fn': audits_upcoming, 'title': 'Yaklaşan sertifika denetimi'},
    {'key': 'contracts-pending', 'roles': None, 'fn': contracts_pending, 'title': 'Onayınızı bekleyen üyelik sözleşmesi'},
    {'key': 'support-reply', 'roles': None, 'fn': support_replies, 'title': 'Destek ekibinden yanıt'},
    {'key': 'chat-waiting', 'roles': None, 'fn': chats_waiting, 'title': 'Canlı destekte bekleyen firma'},
    {'key': 'fleet-due', 'roles': None, 'fn': fleet_due, 'title': 'Araç: yaklaşan muayene / sigorta / bakım'},
    {'key': 'vehicle-assign-pending', 'roles': None, 'fn': vehicle_assign_pending, 'title': 'Onayınızı bekleyen araç zimmeti'},
    {'key': 'file-shared', 'roles': None, 'fn': file_shared, 'title': 'Sizinle paylaşılan dosya'},
    # Günlük görev: anlık push'u routers/usertasks.create_task atar; tarama aynı artış için ikinci kez atmasın
    {'key': 'task-assigned', 'roles': None, 'fn': task_assigned, 'title': 'Size yeni görev atandı', 'push': False},
    # Yapılacaklar (TODO): anlık push'u routers/todos atar
    {'key': 'todo-pending', 'roles': None, 'fn': todo_pending, 'title': 'Size verilen görev bekliyor', 'push': False},
    {'key': 'todo-done', 'roles': None, 'fn': todo_done, 'title': 'Verdiğiniz görev tamamlandı / reddedildi', 'push': False},
]


def _applies(n, user):
    return n['roles'] is None or bool(set(n['roles']) & set(user.get('real_roles', user['roles'])))


def _muted(user):
    """Kullanıcının kapattığı bildirim türleri (Ayarlar → Bildirimler → Bildirim türleri)."""
    try:
        p = json.loads(user['prefs']) if user.get('prefs') else {}
        return set(p.get('settings', {}).get('muteNotif') or [])
    except Exception:
        return set()


def docs_missing(conn, user):
    """Kendi eksik özlük evrakı (kapatılamaz, kırmızı): Evraklarım'a yönlendirir."""
    from .routers.hr import my_docs
    d = my_docs(conn, user['id'])
    if not d or not d['missing']:
        return None
    return {'key': 'docs-missing', 'title': f'{len(d["missing"])} adet eksik evrakınız var', 'href': '#/my-documents',
            'count': len(d['missing']), 'names': [x[1] for x in d['missing']][:5], 'critical': True,
            'detail': f'Son gün: {d["deadline"][8:10]}.{d["deadline"][5:7]}.{d["deadline"][:4]} {d["deadline"][11:16]} — yüklemek için dokunun'}


def for_user(conn, user):
    out = []
    dm = docs_missing(conn, user)
    if dm:
        out.append(dm)
    muted = _muted(user)
    for n in NOTIFICATIONS:
        if not _applies(n, user) or n['key'] in muted:
            continue
        r = n['fn'](conn, user)
        if r['rows']:
            out.append({'key': n['key'], 'title': n['title'], 'href': r['href'], 'count': len(r['rows']),
                        'names': r['names'][:6], 'detail': r['detail'], 'push': r.get('push'),
                        **({'mails': r['mails']} if r.get('mails') else {})})
    return out


# Bildirim türünün ayar ekranındaki modül grubu (kişisel ayarlarda modüle göre gruplanır)
_GROUP = {
    'tickets-waiting': 'Destek Merkezi', 'support-reply': 'Destek Merkezi',
    'radio-invite': 'Telsiz', 'integrations-offline': 'Sistem',
    'ai-change-pending': 'Yapay Zeka', 'ai-change-decided': 'Yapay Zeka',
    'kvkk-requests': 'KVKK / Veri Koruma',
    'direct-part-pending': 'Depo', 'spares-low': 'Depo', 'warehouse-pending': 'Depo', 'field-depot-pending': 'Depo',
    'purchase-approval': 'Satın Alma', 'purchase-decided': 'Satın Alma',
    'material-review': 'Üretim', 'production-error': 'Üretim', 'assembly-waiting': 'Üretim',
    'electronics-waiting': 'Üretim', 'calibration-waiting': 'Üretim', 'orders-overdue': 'Üretim',
    'hr-leave-pending': 'İnsan Kaynakları', 'leave-decided': 'İnsan Kaynakları',
    'duty-pending': 'İnsan Kaynakları', 'duty-decided': 'İnsan Kaynakları', 'interview-pending': 'İnsan Kaynakları',
    'announcements': 'Duyurular', 'feed-new': 'Şirketten Haberler', 'feed-removed': 'Şirketten Haberler',
    'guest-visit': 'Sekreterya', 'cargo-waiting': 'Sekreterya',
    'call-waiting': 'Aramalar', 'meeting-soon': 'Toplantılar', 'meeting-invite': 'Toplantılar',
    'mail-unread': 'Mail', 'calendar-due': 'Takvim', 'chat-waiting': 'Mesajlar',
    'signature-pending': 'Evrak / İmza', 'printers-down': 'Yazıcılar',
    'field-report-lead': 'Saha Yönetimi', 'field-report-pilot': 'Saha Yönetimi',
    'field-road': 'Saha Yönetimi', 'field-assigned': 'Saha Yönetimi', 'sim-assigned': 'Dron Yönetimi', 'sim-match-invite': 'Dron Yönetimi',
    'live-now': 'Canlı Yayın', 'certs-expiring': 'Sertifikalar', 'audits-upcoming': 'Sertifikalar',
    'contracts-pending': 'Sözleşmeler', 'todo-pending': 'Yapılacaklar', 'todo-done': 'Yapılacaklar',
}


def types_for(user):
    """Kullanıcının rollerine uyan bildirim türleri + o an kapalı olup olmadığı + modül grubu (ayar ekranı için)."""
    muted = _muted(user)
    return [{'key': n['key'], 'title': n['title'], 'on': n['key'] not in muted, 'group': _GROUP.get(n['key'], 'Diğer')}
            for n in NOTIFICATIONS if _applies(n, user)]
