"""Data dasbor (tahap G), dibaca client action stayloka_dasbor.

- Semua angka dihitung dengan hak akses pengguna yang membuka dasbor (tanpa sudo), jadi record rule
  yang sama dengan menu lain berlaku: mitra hanya melihat propertinya, pengelola semua properti.
- Bentuk data umum: bagian berisi kartu angka, lalu daftar (tabel). Setiap kartu/baris boleh membawa
  aksi window yang dibuka saat diklik.
"""
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError
from odoo.tools import format_date

JATUH_TEMPO_HARI = 30
GAGAL_SEJAK = timedelta(days=7)
BARIS_MAKS = 8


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
    def _aksi_status_kamar(self, filter_bawaan=None):
        aksi = self.env['ir.actions.act_window']._for_xml_id('stayloka.action_stayloka_status_kamar')
        if filter_bawaan:
            aksi['context'] = {'search_default_%s' % filter_bawaan: 1}
        return aksi

    @staticmethod
    def _kartu(label, nilai, nada='biasa', aksi=None, keterangan=None):
        return {'label': label, 'nilai': nilai, 'nada': nada, 'aksi': aksi, 'keterangan': keterangan}

    @api.model
    def ambil_data(self):
        user = self.env.user
        if self.env.su:
            raise AccessError('Dasbor dibuka lewat akun pengguna.')
        if user.has_group('stayloka.group_pengelola'):
            return self._data_pengelola()
        if user.stayloka_properti_id and (user.has_group('stayloka.group_admin_properti')
                                          or user.has_group('stayloka.group_staf')):
            return self._data_mitra()
        raise AccessError('Dasbor hanya untuk pengguna Stayloka.')

    # ── TV dan front desk (dipakai kedua dasbor) ──────────────────────────
    @api.model
    def _kartu_tv(self, domain_properti, kuota=None):
        Tv = self.env['stayloka.tv']
        terpasang = domain_properti + [('status_pasang', '=', 'terpasang')]
        jumlah = Tv.search_count(terpasang)
        online = Tv.search_count(terpasang + [('online', '=', True)])
        offline = jumlah - online
        return [
            self._kartu('TV Terpasang', jumlah, 'biasa',
                        self._aksi('TV Terpasang', 'stayloka.tv', terpasang),
                        keterangan='dari kuota %d' % kuota if kuota is not None else None),
            self._kartu('TV Online', online, 'baik' if online else 'biasa',
                        self._aksi('TV Online', 'stayloka.tv', terpasang + [('online', '=', True)])),
            self._kartu('TV Offline', offline, 'bahaya' if offline else 'baik',
                        self._aksi('TV Offline', 'stayloka.tv', terpasang + [('online', '=', False)]),
                        keterangan='tidak ada sinyal lebih dari 5 menit' if offline else None),
        ]

    @api.model
    def _kartu_perintah_gagal(self, domain_properti):
        domain = domain_properti + [('status', '=', 'gagal'),
                                    ('create_date', '>=', fields.Datetime.now() - GAGAL_SEJAK)]
        jumlah = self.env['stayloka.tv.perintah'].search_count(domain)
        return self._kartu('Perintah TV Gagal', jumlah, 'bahaya' if jumlah else 'baik',
                           self._aksi('Perintah TV Gagal (7 hari)', 'stayloka.tv.perintah', domain, ('list',)),
                           keterangan='7 hari terakhir')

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

    # ── Owner dan staf ────────────────────────────────────────────────────
    @api.model
    def _data_mitra(self):
        user = self.env.user
        properti = user.stayloka_properti_id
        owner = user.has_group('stayloka.group_admin_properti')
        dom = [('properti_id', '=', properti.id)]
        Kamar = self.env['stayloka.kamar']
        kamar = Kamar.search_count(dom)
        terisi = Kamar.search_count(dom + [('status_hunian', '=', 'terisi')])
        dicek = Kamar.search_count(dom + [('perlu_dicek', '=', True)])
        bagian = [
            {'judul': 'Front Desk', 'kartu': [
                self._kartu('Kamar Terisi', terisi, 'biasa', self._aksi_status_kamar('f_terisi'),
                            keterangan='dari %d kamar' % kamar),
                self._kartu('Kamar Kosong', kamar - terisi, 'baik' if kamar - terisi else 'biasa',
                            self._aksi_status_kamar('f_kosong')),
                self._kartu('Perlu Dicek', dicek, 'bahaya' if dicek else 'baik',
                            self._aksi_status_kamar('f_perlu_dicek'),
                            keterangan='data tamu belum pasti terhapus dari TV' if dicek else None),
            ]},
            {'judul': 'TV', 'kartu': self._kartu_tv(dom, properti.kuota_tv) + [self._kartu_perintah_gagal(dom)]},
        ]
        if owner:
            bagian.append({'judul': 'Langganan dan Tampilan TV', 'kartu': self._kartu_langganan(properti)})
        return {
            'judul': properti.name,
            'subjudul': 'Ringkasan hari ini',
            'bagian': bagian,
            'daftar': [self._daftar_tv_offline(dom, False)],
        }

    @api.model
    def _kartu_langganan(self, properti):
        status = dict(properti._fields['status']._description_selection(self.env))[properti.status]
        nada = {'aktif': 'baik', 'tenggang': 'waspada', 'ditangguhkan': 'bahaya', 'berhenti': 'bahaya'}
        buka = self._aksi('Properti', 'stayloka.properti', res_id=properti.id)
        kartu = [self._kartu('Status Langganan', status, nada.get(properti.status, 'biasa'), buka,
                             keterangan='berakhir %s' % format_date(self.env, properti.tanggal_berakhir)
                             if properti.tanggal_berakhir else None)]
        if properti.status in ('aktif', 'tenggang'):
            kartu.append(self._kartu(
                'Versi Terbit', properti.versi_terbit or '-', 'waspada' if properti.perlu_terbit else 'baik', buka,
                keterangan='ada perubahan belum diterbitkan' if properti.perlu_terbit else 'TV sudah terbaru'))
        return kartu

    # ── Pengelola ─────────────────────────────────────────────────────────
    @api.model
    def _data_pengelola(self):
        Properti = self.env['stayloka.properti']
        jumlah = dict(Properti._read_group([], ['status'], ['__count']))
        label = dict(Properti._fields['status']._description_selection(self.env))
        nada = {'draf': 'biasa', 'aktif': 'baik', 'tenggang': 'waspada', 'ditangguhkan': 'bahaya'}
        kartu_properti = [
            self._kartu(label[s], jumlah.get(s, 0), nada[s] if jumlah.get(s) else 'biasa',
                        self._aksi('Properti %s' % label[s], 'stayloka.properti', [('status', '=', s)]))
            for s in ('aktif', 'tenggang', 'ditangguhkan', 'draf')
        ]
        dicek = self.env['stayloka.inap'].search_count([('perlu_dicek', '=', True)])
        bagian = [
            {'judul': 'Properti', 'kartu': kartu_properti},
            {'judul': 'TV di Semua Properti', 'kartu': self._kartu_tv([]) + [
                self._kartu_perintah_gagal([]),
                self._kartu('Kamar Perlu Dicek', dicek, 'bahaya' if dicek else 'baik',
                            self._aksi('Tamu Perlu Dicek', 'stayloka.inap', [('perlu_dicek', '=', True)])),
            ]},
        ]
        return {
            'judul': 'Dasbor Pengelola',
            'subjudul': 'Semua properti mitra',
            'bagian': bagian,
            'daftar': [self._daftar_tagih(), self._daftar_offline_per_properti()],
        }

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
