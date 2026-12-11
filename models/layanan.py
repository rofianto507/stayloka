"""Layanan kamar dan permintaan tamu dari TV.

- Tiap properti punya daftar layanannya sendiri (diisi LAYANAN_BAWAAN, bisa diubah owner). Layanan yang
  aktif ikut terbit ke TV.
- Permintaan dibuat TV lewat API, hanya saat kamarnya terisi. Satu kamar hanya punya satu permintaan
  terbuka per layanan; menekan ulang tidak membuat permintaan baru.
- Staf atau owner menandai Diproses lalu Selesai. Pengelola Stayloka hanya membaca.
- Check-out membatalkan permintaan yang belum selesai.
- Chatter mencatat kapan diminta dan setiap perubahan status.
"""
from odoo import api, fields, models
from odoo.exceptions import MissingError, UserError

# (nama, nama bahasa Inggris)
LAYANAN_BAWAAN = [
    ('Handuk tambahan', 'Extra towels'),
    ('Bersihkan kamar', 'Clean my room'),
    ('Air minum', 'Drinking water'),
    ('Minta dihubungi', 'Please call me'),
]
NAMA_MAKS = 40  # harus muat di tombol pada layar TV
# Ikon di kartu layanan pada TV. Kuncinya dikenal aplikasi TV (docs/API_TV.md).
IKON = [
    ('handuk', 'Handuk'),
    ('bersih', 'Bersih-bersih'),
    ('minum', 'Minuman'),
    ('telepon', 'Telepon'),
    ('bantal', 'Bantal / Selimut'),
    ('mandi', 'Perlengkapan Mandi'),
    ('laundry', 'Laundry'),
    ('makan', 'Makanan'),
    ('kopi', 'Kopi / Teh'),
    ('perbaikan', 'Perbaikan'),
    ('taksi', 'Taksi / Antar Jemput'),
    ('lainnya', 'Lainnya (lonceng)'),
]
# Tebakan ikon dari nama layanan; yang pertama cocok dipakai
KATA_IKON = [
    ('handuk', ('handuk', 'towel')),
    ('mandi', ('mandi', 'sabun', 'sampo', 'sikat', 'toiletr')),
    ('bersih', ('bersih', 'clean')),
    ('kopi', ('kopi', 'teh ', 'coffee')),
    ('minum', ('minum', 'air ', 'water', 'drink')),
    ('telepon', ('hubungi', 'telepon', 'call', 'phone')),
    ('bantal', ('bantal', 'selimut', 'sprei', 'seprai', 'pillow', 'blanket')),
    ('laundry', ('laundry', 'cuci', 'setrika')),
    ('makan', ('makan', 'sarapan', 'food', 'breakfast')),
    ('perbaikan', ('perbaik', 'rusak', 'teknisi', 'ac ', 'repair')),
    ('taksi', ('taksi', 'taxi', 'jemput', 'antar')),
]
STATUS_PERMINTAAN = [
    ('baru', 'Baru'),
    ('diproses', 'Diproses'),
    ('selesai', 'Selesai'),
    ('batal', 'Dibatalkan'),
]
STATUS_BELUM_SELESAI = ('baru', 'diproses')
KONTEKS_UBAH = 'stayloka_ubah_permintaan'


class Layanan(models.Model):
    _name = 'stayloka.layanan'
    _description = 'Layanan Kamar'
    _inherit = ['stayloka.data.properti']
    _order = 'properti_id, sequence, id'

    name = fields.Char('Nama Layanan', required=True)
    nama_en = fields.Char('Nama (Inggris)', help='Dipakai TV bila bahasa di Branding adalah Inggris. '
                                                 'Bila kosong, nama biasa yang tampil.')
    ikon = fields.Selection(IKON, string='Ikon di TV', compute='_compute_ikon', store=True, readonly=False,
                            precompute=True, help='Terisi sendiri dari nama layanan; boleh diganti.')
    sequence = fields.Integer('Urutan', default=10)
    active = fields.Boolean('Aktif', default=True)

    _nama_unik = models.Constraint('unique(properti_id, name)', 'Nama layanan sudah dipakai di properti ini.')

    @api.depends('name')
    def _compute_ikon(self):
        for rec in self:
            if rec.ikon and rec.ikon != 'lainnya':
                continue  # pilihan owner tidak ditimpa saat nama diubah
            nama = '%s ' % (rec.name or '').lower()
            kata_nama = ' ' + nama
            rec.ikon = next((ikon for ikon, daftar in KATA_IKON
                             if any((' ' + k if k.endswith(' ') else k) in kata_nama for k in daftar)), 'lainnya')

    @api.constrains('name', 'nama_en')
    def _check_nama(self):
        for rec in self:
            if len(rec.name or '') > NAMA_MAKS or len(rec.nama_en or '') > NAMA_MAKS:
                raise UserError('Nama layanan paling panjang %d karakter, supaya muat di layar TV.' % NAMA_MAKS)

    @api.model
    def _rapikan(self, vals):
        for kunci in ('name', 'nama_en'):
            if isinstance(vals.get(kunci), str):
                vals[kunci] = vals[kunci].strip()
        return vals

    @api.model_create_multi
    def create(self, vals_list):
        return super().create([self._rapikan(dict(vals)) for vals in vals_list])

    def write(self, vals):
        return super().write(self._rapikan(dict(vals)))


class Permintaan(models.Model):
    _name = 'stayloka.permintaan'
    _description = 'Permintaan Tamu'
    _inherit = ['stayloka.data.properti', 'mail.thread']
    _order = 'id desc'

    # Nama layanan disalin saat diminta: mengubah daftar layanan tidak mengubah riwayat
    name = fields.Char('Permintaan', required=True, readonly=True)
    layanan_id = fields.Many2one('stayloka.layanan', string='Layanan', required=True, readonly=True,
                                 ondelete='restrict')
    kamar_id = fields.Many2one('stayloka.kamar', string='Kamar', required=True, readonly=True, index=True,
                               ondelete='restrict')
    inap_id = fields.Many2one('stayloka.inap', string='Tamu Menginap', required=True, readonly=True, index=True,
                              ondelete='restrict')
    nama_tamu = fields.Char('Nama Tamu', related='inap_id.nama_tamu')
    status = fields.Selection(STATUS_PERMINTAAN, string='Status', required=True, default='baru', readonly=True,
                              index=True, tracking=True)
    diproses_oleh = fields.Many2one('res.users', string='Diproses Oleh', readonly=True, ondelete='set null')
    waktu_diproses = fields.Datetime('Mulai Diproses', readonly=True)
    selesai_oleh = fields.Many2one('res.users', string='Diselesaikan Oleh', readonly=True, ondelete='set null')
    waktu_selesai = fields.Datetime('Selesai', readonly=True)

    _satu_terbuka_per_layanan = models.UniqueIndex(
        "(kamar_id, layanan_id) WHERE status IN ('baru', 'diproses')",
        'Permintaan ini sudah tercatat dan belum selesai.')

    @api.depends('name', 'kamar_id')
    def _compute_display_name(self):
        for rec in self:
            rec.display_name = '%s (kamar %s)' % (rec.name or '', rec.kamar_id.nomor or '-')

    def write(self, vals):
        # message_main_attachment_id: tulisan teknis chatter
        if not self.env.context.get(KONTEKS_UBAH) and not set(vals) <= {'message_main_attachment_id'}:
            raise UserError('Permintaan tamu hanya bisa diubah lewat tombol Proses dan Selesai.')
        return super().write(vals)

    def _ubah(self, vals):
        # Hak tulis diperiksa dengan akun pemanggil (staf/owner propertinya); lalu ditulis lewat konteks
        self.check_access('write')
        self.with_context(**{KONTEKS_UBAH: True}).write(vals)

    def action_proses(self):
        if self.filtered(lambda r: r.status != 'baru'):
            raise UserError('Hanya permintaan Baru yang bisa diproses.')
        self._ubah({'status': 'diproses', 'diproses_oleh': self.env.uid, 'waktu_diproses': fields.Datetime.now()})

    def action_selesai(self):
        if self.filtered(lambda r: r.status not in STATUS_BELUM_SELESAI):
            raise UserError('Permintaan ini sudah ditutup.')
        self._ubah({'status': 'selesai', 'selesai_oleh': self.env.uid, 'waktu_selesai': fields.Datetime.now()})

    @api.model
    def _batalkan_untuk(self, inap):
        """Tutup permintaan yang belum selesai milik tamu yang check-out."""
        terbuka = self.sudo().search([('inap_id', 'in', inap.ids), ('status', 'in', STATUS_BELUM_SELESAI)])
        terbuka.with_context(**{KONTEKS_UBAH: True}).write({'status': 'batal'})
        for permintaan in terbuka:
            permintaan._message_log(body='Dibatalkan karena tamu check-out.')

    # ── Dari TV (dipanggil API sesudah token diperiksa) ────────────────────
    @api.model
    def _dari_tv(self, tv, layanan_id):
        kamar = tv.sudo().kamar_id
        inap = kamar.inap_aktif_id
        if not inap:
            raise UserError('Kamar ini belum check-in. Silakan hubungi resepsionis.')
        layanan = self.env['stayloka.layanan'].sudo().search(
            [('id', '=', layanan_id), ('properti_id', '=', kamar.properti_id.id), ('active', '=', True)])
        if not layanan:
            raise MissingError('Layanan tidak tersedia.')
        ada = self.sudo().search([('kamar_id', '=', kamar.id), ('layanan_id', '=', layanan.id),
                                  ('status', 'in', STATUS_BELUM_SELESAI)], limit=1)
        if ada:
            return ada
        # Dibuat atas nama sistem: catatan bawaan akan menyebut pengguna publik
        permintaan = self.sudo().with_context(mail_create_nolog=True, mail_create_nosubscribe=True).create({
            'properti_id': kamar.properti_id.id, 'kamar_id': kamar.id, 'inap_id': inap.id,
            'layanan_id': layanan.id, 'name': layanan.name,
        })
        permintaan._message_log(body='Diminta tamu dari TV kamar %s.' % kamar.nomor,
                                author_id=self.env.ref('base.partner_root').id)
        permintaan._beri_tahu_staf()
        return permintaan

    def _beri_tahu_staf(self):
        """Pemberitahuan di layar Odoo untuk staf dan owner properti yang sedang membuka Odoo."""
        self.ensure_one()
        akun = self.env['res.users'].sudo().search([('stayloka_properti_id', '=', self.properti_id.id)]).filtered(
            lambda u: u.has_group('stayloka.group_staf') or u.has_group('stayloka.group_admin_properti'))
        for partner in akun.partner_id:
            partner._bus_send('simple_notification', {
                'title': 'Permintaan Tamu',
                'message': 'Kamar %s: %s' % (self.kamar_id.nomor, self.name),
                'type': 'warning',
                'sticky': True,
            })

    def _data_api(self):
        return [{'id': p.id, 'layanan_id': p.layanan_id.id, 'status': p.status} for p in self]

    @api.model
    def _data_tv(self, tv):
        """Permintaan tamu yang sedang menginap (yang terakhir per layanan); None bila kamar kosong."""
        inap = tv.sudo().kamar_id.inap_aktif_id
        if not inap:
            return None
        terakhir = {}
        for p in self.sudo().search([('inap_id', '=', inap.id), ('status', '!=', 'batal')], order='id desc'):
            terakhir.setdefault(p.layanan_id.id, p)
        return self.sudo().browse([p.id for p in terakhir.values()])._data_api()
