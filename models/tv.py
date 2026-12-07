"""Perangkat TV kamar (tahap D).

- TV bukan pengguna Odoo. Aplikasi TV mendaftar lewat API, menerima token rahasia, lalu menampilkan
  kode pasangan 6 karakter. Owner atau pengelola memasukkan kode itu di wizard Pasang TV dan memilih kamar.
- Token hanya disimpan sebagai hash sha256. Kode pasangan berlaku singkat dan diganti otomatis
  selama TV masih menunggu.
- Tidak ada peran yang punya hak tulis langsung: record dibuat dan diubah lewat API (sudo, sesudah
  token diperiksa), wizard Pasang TV, dan tombol Lepas.
"""
import hashlib
import secrets
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .perintah import STATUS_TERBUKA

# Tanpa I, O, 0, 1 supaya tidak tertukar saat dibaca dari layar TV
KODE_HURUF = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'
KODE_PANJANG = 6
KODE_BERLAKU = timedelta(minutes=15)
ONLINE_DALAM = timedelta(minutes=5)
# TV menunggu yang tidak terlihat lagi selama ini dihapus cron (pendaftaran yang ditinggalkan)
HAPUS_MENUNGGU_SESUDAH = timedelta(days=1)
STATUS_PASANG = [
    ('menunggu', 'Menunggu Dipasang'),
    ('terpasang', 'Terpasang'),
    ('dilepas', 'Dilepas'),
]


def hash_token(token):
    return hashlib.sha256(token.encode()).hexdigest()


def rapikan_kode(kode):
    """Kode dari isian pengguna: huruf besar, tanpa spasi dan tanda hubung."""
    return ''.join(c for c in (kode or '').upper() if c.isalnum())


class Tv(models.Model):
    _name = 'stayloka.tv'
    _description = 'TV Kamar'
    _order = 'properti_id, kamar_id, id desc'

    properti_id = fields.Many2one('stayloka.properti', string='Properti', index=True, readonly=True,
                                  ondelete='restrict')
    kamar_id = fields.Many2one('stayloka.kamar', string='Kamar', index=True, readonly=True,
                               ondelete='restrict')
    status_pasang = fields.Selection(STATUS_PASANG, string='Status', required=True, default='menunggu',
                                     readonly=True, index=True)
    kode_pasangan = fields.Char('Kode Pasangan', readonly=True, copy=False, index=True)
    kode_berlaku = fields.Datetime('Kode Berlaku Sampai', readonly=True, copy=False)
    token_hash = fields.Char(readonly=True, copy=False, index=True, groups='base.group_system')
    device_id = fields.Char('ID Perangkat', readonly=True)
    model_perangkat = fields.Char('Model', readonly=True)
    versi_app = fields.Char('Versi Aplikasi', readonly=True)
    ip_daftar = fields.Char('IP Saat Daftar', readonly=True)
    ip_terakhir = fields.Char('IP Terakhir', readonly=True)
    terakhir_terlihat = fields.Datetime('Terakhir Terlihat', readonly=True)
    versi_terpasang = fields.Integer('Versi Konten di TV', readonly=True,
                                     help='Versi terbit yang sedang ditampilkan TV, dilaporkan lewat detak.')
    perintah_ids = fields.One2many('stayloka.tv.perintah', 'tv_id', string='Perintah')
    online = fields.Boolean('Online', compute='_compute_online', search='_search_online')
    dipasang_pada = fields.Datetime('Dipasang', readonly=True)
    dipasang_oleh = fields.Many2one('res.users', string='Dipasang Oleh', readonly=True, ondelete='set null')
    dilepas_pada = fields.Datetime('Dilepas', readonly=True)
    dilepas_oleh = fields.Many2one('res.users', string='Dilepas Oleh', readonly=True, ondelete='set null')

    _token_unik = models.Constraint('unique(token_hash)', 'Token perangkat bentrok. Daftarkan ulang TV.')
    _kode_unik = models.UniqueIndex("(kode_pasangan) WHERE status_pasang = 'menunggu'",
                                    'Kode pasangan bentrok. Minta kode baru di TV.')
    _satu_tv_per_kamar = models.UniqueIndex("(kamar_id) WHERE status_pasang = 'terpasang'",
                                            'Kamar ini sudah punya TV terpasang.')
    _terpasang_lengkap = models.Constraint(
        "CHECK(status_pasang != 'terpasang' OR (properti_id IS NOT NULL AND kamar_id IS NOT NULL))",
        'TV terpasang harus punya properti dan kamar.')

    @api.depends('status_pasang', 'kamar_id', 'kode_pasangan')
    def _compute_display_name(self):
        for rec in self:
            if rec.status_pasang == 'menunggu':
                rec.display_name = 'TV menunggu (%s)' % (rec.kode_pasangan or '-')
            elif rec.status_pasang == 'dilepas':
                rec.display_name = 'TV dilepas (kamar %s)' % (rec.kamar_id.nomor or '-')
            else:
                rec.display_name = 'TV kamar %s' % rec.kamar_id.nomor

    @api.depends('terakhir_terlihat')
    def _compute_online(self):
        batas = fields.Datetime.now() - ONLINE_DALAM
        for rec in self:
            rec.online = bool(rec.terakhir_terlihat and rec.terakhir_terlihat >= batas)

    def _search_online(self, operator, value):
        if operator != 'in':
            return NotImplemented
        return [('terakhir_terlihat', '>=', fields.Datetime.now() - ONLINE_DALAM)]

    @api.constrains('kamar_id', 'properti_id')
    def _check_kamar_properti(self):
        for rec in self.sudo():
            if rec.kamar_id and rec.kamar_id.properti_id != rec.properti_id:
                raise ValidationError('Kamar %s milik properti lain.' % rec.kamar_id.nomor)

    # ── Kode pasangan dan token ───────────────────────────────────────────
    @api.model
    def _kode_baru(self):
        Tv = self.sudo()
        while True:
            kode = ''.join(secrets.choice(KODE_HURUF) for _ in range(KODE_PANJANG))
            if not Tv.search_count([('kode_pasangan', '=', kode), ('status_pasang', '=', 'menunggu')]):
                return kode

    def _perbarui_kode(self):
        """Kode baru bila kode lama sudah kedaluwarsa (TV masih menunggu)."""
        sekarang = fields.Datetime.now()
        for rec in self.sudo():
            if rec.status_pasang == 'menunggu' and (not rec.kode_berlaku or rec.kode_berlaku <= sekarang):
                rec.write({'kode_pasangan': self._kode_baru(), 'kode_berlaku': sekarang + KODE_BERLAKU})

    @api.model
    def _dari_token(self, token):
        if not isinstance(token, str) or not 20 <= len(token) <= 128:
            return self.browse()
        return self.sudo().search([('token_hash', '=', hash_token(token))], limit=1)

    @api.model
    def _cari_kode(self, kode):
        """TV menunggu dengan kode yang masih berlaku, atau record kosong."""
        kode = rapikan_kode(kode)
        if len(kode) != KODE_PANJANG:
            return self.browse()
        return self.sudo().search([('kode_pasangan', '=', kode), ('status_pasang', '=', 'menunggu'),
                                   ('kode_berlaku', '>', fields.Datetime.now())], limit=1)

    # ── Pasang dan lepas ──────────────────────────────────────────────────
    def _pasang(self, properti, kamar):
        self.ensure_one()
        self.sudo().write({
            'status_pasang': 'terpasang', 'properti_id': properti.id, 'kamar_id': kamar.id,
            'kode_pasangan': False, 'kode_berlaku': False,
            'dipasang_pada': fields.Datetime.now(), 'dipasang_oleh': self.env.user.id,
            'dilepas_pada': False, 'dilepas_oleh': False,
        })

    def _lepas(self):
        # Perintah yang belum diambil TV ini tidak akan pernah sampai
        self.env['stayloka.tv.perintah'].sudo().search(
            [('tv_id', 'in', self.ids), ('status', 'in', STATUS_TERBUKA)])._batalkan()
        for rec in self.sudo():
            kamar = rec.kamar_id.nomor
            rec.write({'status_pasang': 'dilepas', 'kode_pasangan': False, 'kode_berlaku': False,
                       'dilepas_pada': fields.Datetime.now(), 'dilepas_oleh': self.env.user.id})
            rec.properti_id.message_post(body='TV kamar %s dilepas.' % kamar)
        # Tulis ke database sekarang: TV pengganti di kamar yang sama tidak boleh bentrok dengan
        # indeks unik "satu TV terpasang per kamar" karena urutan flush
        self.flush_recordset()

    @api.model
    def action_pasang_baru(self):
        """Tombol Pasang TV di daftar TV. Wewenang diperiksa lagi saat wizard dijalankan."""
        return {
            'type': 'ir.actions.act_window',
            'name': 'Pasang TV',
            'res_model': 'stayloka.pasang.tv',
            'view_mode': 'form',
            'target': 'new',
        }

    def action_lepas(self):
        if self.env.su:
            raise AccessError('Lepas TV dilakukan lewat akun pengguna, bukan sudo.')
        for rec in self:
            if rec.status_pasang != 'terpasang':
                raise UserError('Hanya TV yang terpasang yang bisa dilepas.')
            rec.properti_id._cek_kelola_tv()
        self._lepas()
        return {'type': 'ir.actions.client', 'tag': 'soft_reload'}

    def action_muat_ulang(self):
        """Minta TV memuat ulang konfigurasi dan tampilannya (bantuan bila layar TV macet)."""
        if self.env.su:
            raise AccessError('Muat ulang dilakukan lewat akun pengguna, bukan sudo.')
        Perintah = self.env['stayloka.tv.perintah']
        for rec in self:
            if rec.status_pasang != 'terpasang':
                raise UserError('Hanya TV yang terpasang yang bisa dimuat ulang.')
            rec.properti_id._cek_kelola_tv()
            # Satu permintaan terbuka sudah cukup
            if not Perintah.sudo().search_count([('tv_id', '=', rec.id), ('jenis', '=', 'muat_ulang'),
                                                 ('status', 'in', STATUS_TERBUKA)]):
                Perintah._buat(rec, 'muat_ulang', Perintah.browse(), {})
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {'title': 'Perintah dikirim',
                       'message': 'TV akan memuat ulang saat mengirim sinyal berikutnya (paling lama sekitar 1 menit).',
                       'type': 'success',
                       'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'}},
        }

    # ── Berkala ───────────────────────────────────────────────────────────
    @api.model
    def _cron_bersihkan(self):
        """Hapus pendaftaran TV yang tidak pernah dipasang dan sudah ditinggalkan."""
        batas = fields.Datetime.now() - HAPUS_MENUNGGU_SESUDAH
        self.sudo().search([('status_pasang', '=', 'menunggu'), ('terakhir_terlihat', '<', batas)]).unlink()
