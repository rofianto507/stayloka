"""Publikasi: snapshot konfigurasi TV satu properti. TV hanya membaca versi terbit, bukan draf.

- Dibuat hanya lewat stayloka.properti.action_terbitkan (owner propertinya atau pengelola),
  saat properti Aktif atau Masa Tenggang.
- Tidak bisa diubah atau dihapus siapa pun; versi naik setiap terbit.
- Gambar tidak disalin ke snapshot: dicatat rujukan + sha1 attachment, supaya TV tahu kapan
  harus mengunduh ulang (rute media ber-token di tahap F).
"""
from odoo import fields, models

SKEMA = 1  # naikkan bila bentuk snapshot berubah, supaya aplikasi TV bisa menyesuaikan


class Publikasi(models.Model):
    _name = 'stayloka.publikasi'
    _description = 'Publikasi ke TV'
    _order = 'properti_id, versi desc'
    _rec_name = 'versi'

    properti_id = fields.Many2one('stayloka.properti', string='Properti', required=True, index=True,
                                  ondelete='restrict', readonly=True)
    versi = fields.Integer('Versi', required=True, readonly=True)
    data = fields.Json('Snapshot', readonly=True)
    ringkasan = fields.Char('Ringkasan', readonly=True)
    diterbitkan_oleh = fields.Many2one('res.users', string='Diterbitkan Oleh', readonly=True)

    _versi_unik = models.Constraint('unique(properti_id, versi)', 'Versi publikasi sudah ada.')
