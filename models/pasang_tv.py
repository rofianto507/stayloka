"""Wizard Pasang TV: kode dari layar TV + kamar.

Hanya owner properti itu atau pengelola, hanya saat properti Aktif atau Masa Tenggang, dan jumlah TV
terpasang tidak boleh melebihi kuota. Kamar yang sudah punya TV hanya bisa diisi dengan mencentang
Ganti TV lama (TV lama dilepas dan tokennya tidak berlaku lagi).
"""
from odoo import api, fields, models
from odoo.exceptions import UserError

from .properti import STATUS_BOLEH_TERBIT
from .tv import KODE_PANJANG

PESAN_TIDAK_PASANG = {
    'draf': 'Properti belum aktif. TV bisa dipasang setelah Stayloka mengaktifkan layanan.',
    'ditangguhkan': 'Layanan properti ini sedang ditangguhkan, jadi TV baru belum bisa dipasang. '
                    'Hubungi Stayloka untuk memperpanjang langganan.',
    'berhenti': 'Properti ini sudah berhenti berlangganan, jadi tidak bisa memasang TV.',
}


class PasangTv(models.TransientModel):
    _name = 'stayloka.pasang.tv'
    _description = 'Pasang TV'

    properti_id = fields.Many2one('stayloka.properti', string='Properti', required=True, ondelete='cascade',
                                  default=lambda self: self.env.user.stayloka_properti_id,
                                  domain="[('status', 'in', ('aktif', 'tenggang'))]")
    pemanggil_pengelola = fields.Boolean(compute='_compute_pemanggil_pengelola')
    kode = fields.Char('Kode di Layar TV', size=KODE_PANJANG + 4,
                       help='6 karakter yang tampil di layar TV, misalnya K7M2QX.')
    kamar_id = fields.Many2one('stayloka.kamar', string='Kamar', ondelete='cascade',
                               domain="[('properti_id', '=', properti_id)]")
    tv_lama_id = fields.Many2one('stayloka.tv', string='TV di Kamar Ini', compute='_compute_tv_lama')
    ganti = fields.Boolean('Ganti TV lama', help='TV lama di kamar ini dilepas dan tidak bisa tayang lagi.')
    kuota_info = fields.Char('TV Terpasang', compute='_compute_kuota_info')

    def _compute_pemanggil_pengelola(self):
        pengelola = self.env.user.has_group('stayloka.group_pengelola')
        for rec in self:
            rec.pemanggil_pengelola = pengelola

    @api.depends('kamar_id')
    def _compute_tv_lama(self):
        for rec in self:
            rec.tv_lama_id = rec.kamar_id.sudo().tv_id

    @api.depends('properti_id')
    def _compute_kuota_info(self):
        for rec in self:
            p = rec.properti_id.sudo()
            rec.kuota_info = '%d dari kuota %d' % (p.jumlah_tv, p.kuota_tv) if p else ''

    def action_pasang(self):
        self.ensure_one()
        properti = self.properti_id
        properti._cek_kelola_tv()
        # Kunci baris properti: dua pemasangan bersamaan tidak boleh sama-sama lolos cek kuota
        self.env.cr.execute('SELECT id FROM stayloka_properti WHERE id = %s FOR UPDATE', [properti.id])
        p = properti.sudo()
        if p.status not in STATUS_BOLEH_TERBIT:
            raise UserError(PESAN_TIDAK_PASANG[p.status])
        kamar = self.kamar_id.sudo()
        if not kamar:
            raise UserError('Pilih kamar untuk TV ini.')
        if kamar.properti_id != p or not kamar.active:
            raise UserError('Kamar tidak ditemukan di properti ini.')
        tv = self.env['stayloka.tv']._cari_kode(self.kode)
        if not tv:
            raise UserError('Kode tidak ditemukan atau sudah kedaluwarsa. Periksa kode yang tampil di layar TV.')
        lama = kamar.tv_id
        if lama:
            if not self.ganti:
                raise UserError('Kamar %s sudah punya TV. Centang "Ganti TV lama" bila TV ini menggantikannya.'
                                % kamar.nomor)
            lama._lepas()
        if p._hitung_tv_terpasang() >= p.kuota_tv:
            raise UserError('Kuota TV %s sudah penuh (%d TV). Lepas TV yang tidak dipakai, atau hubungi Stayloka '
                            'untuk menambah kuota.' % (p.name, p.kuota_tv))
        tv._pasang(p, kamar)
        # Kamar yang sedang ditempati: TV pengganti langsung menyambut tamunya
        tamu = kamar.inap_aktif_id
        if tamu:
            tamu._kirim_sambut(tv)
        p.message_post(body='TV kamar %s dipasang oleh %s.' % (kamar.nomor, self.env.user.name))
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': 'TV dipasang',
                'message': 'TV kamar %s tersambung ke %s. Layar TV akan berganti dalam beberapa detik.'
                           % (kamar.nomor, p.name),
                'type': 'success',
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }
