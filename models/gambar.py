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


BATAS_VIDEO = 25 * 1024 * 1024  # 25 MB
MERK_MP4 = {b'isom', b'iso2', b'iso4', b'iso5', b'iso6', b'mp41', b'mp42', b'avc1', b'M4V ', b'dash'}
KODEK_H264 = (b'avc1', b'avc3')


def adalah_mp4_h264(data_b64):
    """True bila berkas berupa MP4 (magic byte 'ftyp' + merek MP4) yang memuat kodek H.264 (avc1/avc3).
    QuickTime, 3GP, WebM, HEVC, VP9, dan AV1 ditolak karena tidak semua TV bisa memutarnya."""
    if isinstance(data_b64, str):
        data_b64 = data_b64.encode()
    try:
        raw = base64.b64decode(data_b64)
    except ValueError:
        return False
    if raw[4:8] != b'ftyp' or raw[8:12] not in MERK_MP4:
        return False
    return any(kodek in raw for kodek in KODEK_H264)


def validasi_video(vals, nama_field):
    """Periksa field video di vals (create/write): MP4/H.264, paling besar 25 MB."""
    for nama in nama_field:
        data = vals.get(nama)
        if not data:
            continue
        if len(data) * 3 // 4 > BATAS_VIDEO:
            raise UserError('Ukuran video paling besar 25 MB.')
        if not adalah_mp4_h264(data):
            raise UserError('Gunakan video MP4 dengan kodek H.264.')
