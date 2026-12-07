"""Data dasbor (tahap G), dibaca client action stayloka_dasbor.

- Semua angka dihitung dengan hak akses pengguna yang membuka dasbor (tanpa sudo), jadi record rule
  yang sama dengan menu lain berlaku: mitra hanya melihat propertinya, pengelola semua properti.
- Bentuk data umum: kartu angka (keadaan sekarang), grafik (mengikuti rentang tanggal), dan tabel.
  Setiap kartu/baris boleh membawa aksi window yang dibuka saat diklik.
- Grafik dikirim sebagai data netral (kategori + seri); bentuk ECharts disusun di dasbor.js, dan setiap
  grafik punya tampilan tabel dari data yang sama.
- Tanggal mengikuti zona waktu pengguna (bawaan Asia/Jakarta).
"""
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta

import pytz

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError
from odoo.tools import format_date

JATUH_TEMPO_HARI = 30
GAGAL_SEJAK = timedelta(days=7)
BARIS_MAKS = 8
KARTU_MAKS = 8  # kartu KPI: 4 per baris di layar lebar, 2 per baris di ponsel
RENTANG_BAWAAN = 30   # hari, termasuk hari ini
RENTANG_MAKS = 366
TV_PROPERTI_MAKS = 10
BULAN = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des']
WARNA_HAPUS = {'berhasil': 'baik', 'dicek': 'netral', 'menunggu': 'waspada', 'gagal': 'bahaya',
               'tanpa_tv': 'netral'}
WARNA_STATUS = {'aktif': 'baik', 'tenggang': 'waspada', 'ditangguhkan': 'bahaya', 'draf': 'netral',
                'berhenti': 'berhenti'}


def sejak(nilai, sekarang):
    """'5 menit lalu', '3 jam lalu', '2 hari lalu', atau 'belum pernah'."""
    if not nilai:
        return 'belum pernah'
    detik = max(int((sekarang - nilai).total_seconds()), 0)
    if detik < 3600:
        return '%d menit lalu' % max(detik // 60, 1)
    if detik < 86400:
        return '%d jam lalu' % (detik // 3600)
    return '%d hari lalu' % (detik // 86400)


def label_tanggal(hari):
    return '%d %s' % (hari.day, BULAN[hari.month - 1])


class Dasbor(models.AbstractModel):
    _name = 'stayloka.dasbor'
    _description = 'Dasbor Stayloka'

    # ── Bantu ─────────────────────────────────────────────────────────────
    @api.model
    def _aksi(self, nama, model, domain=None, tampilan=('list', 'form'), context=None, res_id=None):
        aksi = {
            'type': 'ir.actions.act_window', 'name': nama, 'res_model': model,
            'views': [[False, t] for t in tampilan], 'domain': domain or [], 'context': context or {},
            'target': 'current',
        }
        if res_id:
            aksi.update(res_id=res_id, views=[[False, 'form']])
        return aksi

    @api.model
    def _aksi_status_kamar(self, filter_bawaan=None, properti=None):
        aksi = self.env['ir.actions.act_window']._for_xml_id('stayloka.action_stayloka_status_kamar')
        if properti:
            aksi['domain'] = [('properti_id', '=', properti.id)]
        if filter_bawaan:
            aksi['context'] = {'search_default_%s' % filter_bawaan: 1}
        return aksi

    @staticmethod
    def _kartu(label, nilai, nada='biasa', aksi=None, keterangan=None, ikon='fa-circle'):
        return {'label': label, 'nilai': nilai, 'nada': nada, 'aksi': aksi, 'keterangan': keterangan,
                'ikon': ikon}

    @staticmethod
    def _grafik(kode, judul, jenis, kategori, seri, satuan='jumlah', subjudul=None, tumpuk=False,
                warna_item=None, kosong='Belum ada data pada periode ini.'):
        ada = any(v for s in seri for v in s['data'] if v)
        return {'id': kode, 'judul': judul, 'subjudul': subjudul, 'jenis': jenis, 'kategori': kategori,
                'seri': seri, 'satuan': satuan, 'tumpuk': tumpuk, 'warna_item': warna_item,
                'kosong': None if ada else kosong}

    @api.model
    def _tz(self):
        return pytz.timezone(self.env.user.tz or self.env.context.get('tz') or 'Asia/Jakarta')

    @api.model
    def _periode(self, mulai, akhir):
        """Rentang tanggal lokal (termasuk kedua ujung) + batas UTC untuk kolom datetime."""
        tz = self._tz()
        hari_ini = datetime.now(tz).date()
        try:
            akhir = fields.Date.to_date(akhir) if akhir else hari_ini
            mulai = fields.Date.to_date(mulai) if mulai else akhir - timedelta(days=RENTANG_BAWAAN - 1)
        except ValueError:
            raise UserError('Tanggal tidak terbaca.') from None
        if mulai > akhir:
            raise UserError('Tanggal mulai harus sebelum tanggal akhir.')
        if (akhir - mulai).days + 1 > RENTANG_MAKS:
            raise UserError('Rentang tanggal paling panjang 1 tahun.')

        def ke_utc(hari):
            return tz.localize(datetime.combine(hari, time.min)).astimezone(pytz.utc).replace(tzinfo=None)

        hari = [mulai + timedelta(days=i) for i in range((akhir - mulai).days + 1)]
        return {'mulai': mulai, 'akhir': akhir, 'hari_ini': hari_ini, 'hari': hari, 'tz': tz,
                'utc_mulai': ke_utc(mulai), 'utc_akhir': ke_utc(akhir + timedelta(days=1))}

    @staticmethod
    def _tanggal_lokal(nilai, tz):
        return pytz.utc.localize(nilai).astimezone(tz).date()

    @api.model
    def ambil_data(self, mulai=None, akhir=None, properti_id=None):
        """Data dasbor. `properti_id` (filter mitra): pengelola kosong = semua mitra; mitra selalu
        propertinya sendiri (id lain ditolak)."""
        user = self.env.user
        if self.env.su:
            raise AccessError('Dasbor dibuka lewat akun pengguna.')
        Properti = self.env['stayloka.properti']
        if user.has_group('stayloka.group_pengelola'):
            peran = 'pengelola'
            terpilih = Properti.browse(properti_id).exists() if properti_id else Properti
            if properti_id and not terpilih:
                raise UserError('Mitra tidak ditemukan.')
            opsi = Properti.search([], order='name')
        elif user.stayloka_properti_id and (user.has_group('stayloka.group_admin_properti')
                                            or user.has_group('stayloka.group_staf')):
            peran = 'mitra'
            terpilih = user.stayloka_properti_id
            if properti_id and properti_id != terpilih.id:
                raise AccessError('Anda hanya bisa melihat dasbor mitra sendiri.')
            opsi = terpilih
        else:
            raise AccessError('Dasbor hanya untuk pengguna Stayloka.')
        periode = self._periode(mulai, akhir)
        if terpilih:
            data = self._data_mitra(periode, terpilih, pengelola=peran == 'pengelola')
        else:
            data = self._data_pengelola(periode)
        data['periode'] = {'mulai': fields.Date.to_string(periode['mulai']),
                           'akhir': fields.Date.to_string(periode['akhir'])}
        data['mitra'] = {'opsi': [{'id': p.id, 'nama': p.name} for p in opsi], 'terpilih': terpilih.id or False,
                         'terkunci': peran == 'mitra'}
        return data

    # ── TV dan front desk (dipakai kedua dasbor) ──────────────────────────
    @api.model
    def _kartu_tv(self, domain_properti, kuota=None):
        Tv = self.env['stayloka.tv']
        terpasang = domain_properti + [('status_pasang', '=', 'terpasang')]
        jumlah = Tv.search_count(terpasang)
        online = Tv.search_count(terpasang + [('online', '=', True)])
        offline = jumlah - online
        # Jumlah online cukup di keterangan (online = terpasang - offline), supaya kartu maksimal 8.
        keterangan = '%d online' % online + (', kuota %d' % kuota if kuota is not None else '')
        return [
            self._kartu('TV Terpasang', jumlah, 'biasa',
                        self._aksi('TV Terpasang', 'stayloka.tv', terpasang),
                        keterangan=keterangan, ikon='fa-television'),
            self._kartu('TV Offline', offline, 'bahaya' if offline else 'baik',
                        self._aksi('TV Offline', 'stayloka.tv', terpasang + [('online', '=', False)]),
                        keterangan='tanpa sinyal lebih dari 5 menit' if offline else None, ikon='fa-plug'),
        ]

    @api.model
    def _kartu_perintah_gagal(self, domain_properti):
        domain = domain_properti + [('status', '=', 'gagal'),
                                    ('create_date', '>=', fields.Datetime.now() - GAGAL_SEJAK)]
        jumlah = self.env['stayloka.tv.perintah'].search_count(domain)
        return self._kartu('Perintah TV Gagal', jumlah, 'bahaya' if jumlah else 'baik',
                           self._aksi('Perintah TV Gagal (7 hari)', 'stayloka.tv.perintah', domain, ('list',)),
                           keterangan='7 hari terakhir', ikon='fa-exclamation-triangle')

    @api.model
    def _daftar_tv_offline(self, domain_properti, dengan_properti):
        sekarang = fields.Datetime.now()
        tv = self.env['stayloka.tv'].search(
            domain_properti + [('status_pasang', '=', 'terpasang'), ('online', '=', False)],
            order='terakhir_terlihat asc', limit=BARIS_MAKS)
        kolom = (['Properti'] if dengan_properti else []) + ['Kamar', 'Terakhir terlihat']
        return {
            'judul': 'TV offline paling lama',
            'kolom': kolom,
            'kosong': 'Semua TV online.',
            'baris': [{
                'sel': ([t.properti_id.name] if dengan_properti else [])
                       + [t.kamar_id.nomor, sejak(t.terakhir_terlihat, sekarang)],
                'aksi': self._aksi('TV', 'stayloka.tv', res_id=t.id),
            } for t in tv],
        }

    @api.model
    def _per_hari(self, model, domain, kolom, periode):
        """Jumlah record per tanggal lokal untuk kolom datetime, urut sesuai periode['hari']."""
        hitung = Counter()
        for baris in self.env[model].search_read(
                domain + [(kolom, '>=', periode['utc_mulai']), (kolom, '<', periode['utc_akhir'])], [kolom]):
            hitung[self._tanggal_lokal(baris[kolom], periode['tz'])] += 1
        return [hitung.get(h, 0) for h in periode['hari']]

    # ── Owner dan staf ────────────────────────────────────────────────────
    @api.model
    def _data_mitra(self, periode, properti, pengelola=False):
        """Dasbor satu mitra, untuk owner/staf mitra itu atau pengelola yang memilihnya di filter."""
        user = self.env.user
        owner = pengelola or user.has_group('stayloka.group_admin_properti')
        dom = [('properti_id', '=', properti.id)]
        Kamar = self.env['stayloka.kamar']
        kamar = Kamar.search_count(dom)
        terisi = Kamar.search_count(dom + [('status_hunian', '=', 'terisi')])
        dicek = Kamar.search_count(dom + [('perlu_dicek', '=', True)])
        bagian = [
            {'judul': 'Front Desk', 'kartu': [
                self._kartu('Kamar Terisi', terisi, 'biasa', self._aksi_status_kamar('f_terisi', properti),
                            keterangan='dari %d kamar' % kamar, ikon='fa-bed'),
                self._kartu('Kamar Kosong', kamar - terisi, 'baik' if kamar - terisi else 'biasa',
                            self._aksi_status_kamar('f_kosong', properti), ikon='fa-key'),
                self._kartu('Perlu Dicek', dicek, 'bahaya' if dicek else 'baik',
                            self._aksi_status_kamar('f_perlu_dicek', properti),
                            keterangan='data tamu belum pasti terhapus dari TV' if dicek else None,
                            ikon='fa-search'),
            ]},
            {'judul': 'TV', 'kartu': self._kartu_tv(dom, properti.kuota_tv) + [self._kartu_perintah_gagal(dom)]},
        ]
        if owner:
            bagian.append({'judul': 'Langganan dan Tampilan TV', 'kartu': self._kartu_langganan(properti)})
        kategori = [label_tanggal(h) for h in periode['hari']]
        grafik = [
            self._grafik_hunian(dom, kamar, periode, kategori),
            self._grafik('checkin', 'Check-in dan check-out per hari', 'kolom', kategori, [
                {'nama': 'Check-in', 'warna': 'seri1',
                 'data': self._per_hari('stayloka.inap', dom, 'waktu_checkin', periode)},
                {'nama': 'Check-out', 'warna': 'seri2',
                 'data': self._per_hari('stayloka.inap', dom, 'waktu_checkout', periode)},
            ]),
            self._grafik_hapus_tv(dom, periode),
        ]
        return {
            'judul': properti.name,
            'subjudul': 'Pengelola' if pengelola else ('Owner' if owner else 'Front Desk'),
            'bagian': bagian,
            'grafik': grafik,
            'daftar': [self._daftar_tv_offline(dom, False)],
        }

    @api.model
    def _grafik_hunian(self, dom, jumlah_kamar, periode, kategori):
        """Persen kamar terisi per malam: tamu dihitung pada tanggal check-in sampai sebelum tanggal
        check-out (tamu yang masih menginap sampai hari ini). Hari yang belum lewat dibiarkan kosong."""
        tz = periode['tz']
        malam = Counter()
        inap = self.env['stayloka.inap'].search_read(
            dom + [('waktu_checkin', '<', periode['utc_akhir']), '|', ('waktu_checkout', '=', False),
                   ('waktu_checkout', '>=', periode['utc_mulai'])],
            ['waktu_checkin', 'waktu_checkout'])
        for baris in inap:
            masuk = self._tanggal_lokal(baris['waktu_checkin'], tz)
            if baris['waktu_checkout']:
                keluar = self._tanggal_lokal(baris['waktu_checkout'], tz)
                terakhir = max(keluar - timedelta(days=1), masuk)  # pulang di hari yang sama tetap satu malam
            else:
                terakhir = periode['hari_ini']
            hari = max(masuk, periode['mulai'])
            while hari <= min(terakhir, periode['akhir']):
                malam[hari] += 1
                hari += timedelta(days=1)
        data = [None if h > periode['hari_ini'] else
                (round(min(malam[h] * 100.0 / jumlah_kamar, 100.0), 1) if jumlah_kamar else 0)
                for h in periode['hari']]
        return self._grafik('hunian', 'Tingkat hunian per malam', 'garis', kategori,
                            [{'nama': 'Hunian', 'warna': 'seri1', 'data': data}], satuan='persen',
                            subjudul='dibandingkan %d kamar aktif saat ini' % jumlah_kamar)

    @api.model
    def _grafik_hapus_tv(self, dom, periode):
        Inap = self.env['stayloka.inap']
        hasil = dict(Inap._read_group(
            dom + [('status', '=', 'selesai'), ('waktu_checkout', '>=', periode['utc_mulai']),
                   ('waktu_checkout', '<', periode['utc_akhir'])], ['status_hapus_tv'], ['__count']))
        label = dict(Inap._fields['status_hapus_tv']._description_selection(self.env))
        urutan = ['berhasil', 'dicek', 'menunggu', 'gagal', 'tanpa_tv']
        return self._grafik('hapus_tv', 'Data tamu di TV sesudah check-out', 'batang',
                            [label[k] for k in urutan],
                            [{'nama': 'Tamu', 'warna': 'seri1', 'data': [hasil.get(k, 0) for k in urutan]}],
                            warna_item=[WARNA_HAPUS[k] for k in urutan],
                            subjudul='tamu yang check-out pada periode ini',
                            kosong='Belum ada tamu check-out pada periode ini.')

    @api.model
    def _kartu_langganan(self, properti):
        status = dict(properti._fields['status']._description_selection(self.env))[properti.status]
        nada = {'aktif': 'baik', 'tenggang': 'waspada', 'ditangguhkan': 'bahaya', 'berhenti': 'bahaya'}
        buka = self._aksi('Properti', 'stayloka.properti', res_id=properti.id)
        kartu = [self._kartu('Status Langganan', status, nada.get(properti.status, 'biasa'), buka,
                             keterangan='berakhir %s' % format_date(self.env, properti.tanggal_berakhir)
                             if properti.tanggal_berakhir else None, ikon='fa-calendar-check-o')]
        if properti.status in ('aktif', 'tenggang'):
            kartu.append(self._kartu(
                'Versi Terbit', properti.versi_terbit or '-', 'waspada' if properti.perlu_terbit else 'baik', buka,
                keterangan='ada perubahan belum diterbitkan' if properti.perlu_terbit else 'TV sudah terbaru',
                ikon='fa-paper-plane'))
        return kartu

    # ── Pengelola ─────────────────────────────────────────────────────────
    @api.model
    def _data_pengelola(self, periode):
        Properti = self.env['stayloka.properti']
        jumlah = dict(Properti._read_group([], ['status'], ['__count']))
        label = dict(Properti._fields['status']._description_selection(self.env))
        nada = {'draf': 'biasa', 'aktif': 'baik', 'tenggang': 'waspada', 'ditangguhkan': 'bahaya'}
        ikon = {'draf': 'fa-pencil', 'aktif': 'fa-check-circle', 'tenggang': 'fa-hourglass-half',
                'ditangguhkan': 'fa-pause-circle'}
        kartu_properti = [
            self._kartu(label[s], jumlah.get(s, 0), nada[s] if jumlah.get(s) else 'biasa',
                        self._aksi('Properti %s' % label[s], 'stayloka.properti', [('status', '=', s)]),
                        ikon=ikon[s])
            for s in ('aktif', 'tenggang', 'ditangguhkan', 'draf')
        ]
        dicek = self.env['stayloka.inap'].search_count([('perlu_dicek', '=', True)])
        bagian = [
            {'judul': 'Properti', 'kartu': kartu_properti},
            {'judul': 'TV di Semua Properti', 'kartu': self._kartu_tv([]) + [
                self._kartu_perintah_gagal([]),
                self._kartu('Kamar Perlu Dicek', dicek, 'bahaya' if dicek else 'baik',
                            self._aksi('Tamu Perlu Dicek', 'stayloka.inap', [('perlu_dicek', '=', True)]),
                            ikon='fa-search'),
            ]},
        ]
        urutan = ['aktif', 'tenggang', 'ditangguhkan', 'draf', 'berhenti']
        grafik = [
            self._grafik('checkin', 'Check-in per hari, semua properti', 'kolom',
                         [label_tanggal(h) for h in periode['hari']],
                         [{'nama': 'Check-in', 'warna': 'seri1',
                           'data': self._per_hari('stayloka.inap', [], 'waktu_checkin', periode)}],
                         subjudul='pemakaian front desk oleh mitra'),
            self._grafik_pendapatan(periode),
            self._grafik('status', 'Properti per status', 'donat', [label[s] for s in urutan],
                         [{'nama': 'Properti', 'warna': 'seri1', 'data': [jumlah.get(s, 0) for s in urutan]}],
                         warna_item=[WARNA_STATUS[s] for s in urutan], subjudul='keadaan saat ini',
                         kosong='Belum ada properti.'),
            self._grafik_tv_properti(),
        ]
        return {
            'judul': 'Dasbor Pengelola',
            'subjudul': 'Semua properti mitra',
            'bagian': bagian,
            'grafik': grafik,
            'daftar': [self._daftar_tagih(), self._daftar_offline_per_properti()],
        }

    @api.model
    def _grafik_pendapatan(self, periode):
        bulan = []
        b = periode['mulai'].replace(day=1)
        while b <= periode['akhir']:
            bulan.append(b)
            b = (b + timedelta(days=32)).replace(day=1)
        total = defaultdict(float)
        for baris in self.env['stayloka.langganan'].search_read(
                [('status', '=', 'lunas'), ('tanggal_lunas', '>=', periode['mulai']),
                 ('tanggal_lunas', '<=', periode['akhir'])], ['tanggal_lunas', 'nominal']):
            total[baris['tanggal_lunas'].replace(day=1)] += baris['nominal']
        return self._grafik('pendapatan', 'Pembayaran langganan lunas per bulan', 'kolom',
                            ['%s %d' % (BULAN[m.month - 1], m.year) for m in bulan],
                            [{'nama': 'Lunas', 'warna': 'seri1', 'data': [total.get(m, 0) for m in bulan]}],
                            satuan='rupiah', subjudul='menurut tanggal lunas',
                            kosong='Belum ada pembayaran lunas pada periode ini.')

    @api.model
    def _grafik_tv_properti(self):
        Tv = self.env['stayloka.tv']
        dasar = [('status_pasang', '=', 'terpasang')]
        semua = dict(Tv._read_group(dasar, ['properti_id'], ['__count']))
        online = dict(Tv._read_group(dasar + [('online', '=', True)], ['properti_id'], ['__count']))
        teratas = sorted(semua, key=lambda p: (-semua[p], p.name))[:TV_PROPERTI_MAKS]
        return self._grafik('tv_properti', 'TV per properti', 'batang', [p.name for p in teratas], [
            {'nama': 'Online', 'warna': 'baik', 'data': [online.get(p, 0) for p in teratas]},
            {'nama': 'Offline', 'warna': 'bahaya', 'data': [semua[p] - online.get(p, 0) for p in teratas]},
        ], tumpuk=True, subjudul='keadaan saat ini, %d properti dengan TV terbanyak' % TV_PROPERTI_MAKS,
            kosong='Belum ada TV terpasang.')

    @api.model
    def _daftar_tagih(self):
        batas = fields.Date.context_today(self) + timedelta(days=JATUH_TEMPO_HARI)
        properti = self.env['stayloka.properti'].search(
            ['|', ('status', 'in', ('tenggang', 'ditangguhkan')),
             '&', ('status', '=', 'aktif'), ('tanggal_berakhir', '<=', batas)],
            order='tanggal_berakhir asc', limit=BARIS_MAKS)
        label = dict(properti._fields['status']._description_selection(self.env))
        return {
            'judul': 'Perlu ditagih',
            'kolom': ['Properti', 'Status', 'Berakhir', 'Sisa hari'],
            'kosong': 'Tidak ada langganan yang berakhir dalam %d hari.' % JATUH_TEMPO_HARI,
            'baris': [{
                'sel': [p.name, label[p.status], format_date(self.env, p.tanggal_berakhir), p.sisa_hari],
                'aksi': self._aksi('Properti', 'stayloka.properti', res_id=p.id),
            } for p in properti],
        }

    @api.model
    def _daftar_offline_per_properti(self):
        domain = [('status_pasang', '=', 'terpasang'), ('online', '=', False)]
        hasil = self.env['stayloka.tv']._read_group(domain, ['properti_id'], ['__count'],
                                                    order='__count desc', limit=BARIS_MAKS)
        return {
            'judul': 'Properti dengan TV offline',
            'kolom': ['Properti', 'TV offline'],
            'kosong': 'Semua TV online.',
            'baris': [{
                'sel': [properti.name, jumlah],
                'aksi': self._aksi('TV Offline %s' % properti.name, 'stayloka.tv',
                                   domain + [('properti_id', '=', properti.id)]),
            } for properti, jumlah in hasil],
        }
