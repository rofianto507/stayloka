"""Validasi gambar unggahan (branding, logo kanal, gambar konten).

fields.Image meloloskan SVG apa adanya, jadi jenis berkas diperiksa lewat magic byte
sebelum disimpan. Hanya PNG, JPEG, dan WebP; paling besar 5 MB.
"""
import base64

from odoo.exceptions import UserError

BATAS_GAMBAR = 5 * 1024 * 1024  # 5 MB


def jenis_gambar(data_b64):
    """'png' / 'jpeg' / 'webp' dari magic byte, atau False. SVG dan berkas lain ditolak."""
    if isinstance(data_b64, str):
        data_b64 = data_b64.encode()
    try:
        kepala = base64.b64decode(data_b64[:44])
    except ValueError:
        return False
    if kepala.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png'
    if kepala.startswith(b'\xff\xd8\xff'):
        return 'jpeg'
    if kepala[:4] == b'RIFF' and kepala[8:12] == b'WEBP':
        return 'webp'
    return False


def validasi_gambar(vals, nama_field):
    """Periksa field gambar di vals (create/write) sebelum diproses Odoo."""
    for nama in nama_field:
        data = vals.get(nama)
        if not data:
            continue
        if len(data) * 3 // 4 > BATAS_GAMBAR:
            raise UserError('Ukuran gambar paling besar 5 MB.')
        if not jenis_gambar(data):
            raise UserError('Gunakan gambar PNG, JPEG, atau WebP.')
