"""Skyrex Yönetim paneli yöneticisi atama / kaldırma (users.role).

Kullanım (central/sshmaster_server içinde, servisin ortamıyla — SSHM_DATA_DIR / .env aynı olmalı):
    python -m tools.yonetici <e-posta>            hesabı yönetici yapar (hesap AKTIF olmalı)
    python -m tools.yonetici <e-posta> --kaldir   yönetici rolünü geri alır (son etkin yönetici kaldırılmaz)
    python -m tools.yonetici --liste              yöneticileri listeler
İşlem olay günlüğüne (events, kind='yonetim', detail.kaynak='komut') yazılır. Servisi yeniden başlatmak gerekmez."""
import sys

from sshm import db, olay


def main(argv):
    args = [a for a in argv if not a.startswith('--')]
    db.init()
    with db.connect() as conn:
        if '--liste' in argv:
            for r in conn.execute("SELECT id, email, name, status FROM users WHERE role = 'yonetici' ORDER BY id"):
                print(f"{r['id']}\t{r['email']}\t{r['status']}\t{r['name']}")
            return 0
        if len(args) != 1:
            print(__doc__)
            return 2
        u = conn.execute('SELECT * FROM users WHERE email = ?', (args[0].strip().lower(),)).fetchone()
        if not u:
            print('Hesap bulunamadı:', args[0])
            return 1
        kaldir = '--kaldir' in argv
        if kaldir:
            if u['role'] != 'yonetici':
                print('Bu hesap zaten yönetici değil.')
                return 0
            if not conn.execute("SELECT 1 FROM users WHERE role = 'yonetici' AND status = 'AKTIF' AND id != ?", (u['id'],)).fetchone():
                print('Son etkin yönetici kaldırılamaz; önce başka bir yönetici atayın.')
                return 1
        else:
            if u['role'] == 'yonetici':
                print('Bu hesap zaten yönetici.')
                return 0
            if u['status'] != 'AKTIF':
                print(f"Hesap etkin değil ({u['status']}); yönetici rolü yalnız doğrulanmış, etkin hesaba verilir.")
                return 1
        rol = 'uye' if kaldir else 'yonetici'
        conn.execute('UPDATE users SET role = ? WHERE id = ?', (rol, u['id']))
        olay.yaz(conn, 'yonetim', user=u, detail={'islem': 'rol', 'hedef': u['id'], 'degisen': {'role': rol}, 'kaynak': 'komut'})
        conn.commit()
        print(f"{u['email']}: rol = {rol}")
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
