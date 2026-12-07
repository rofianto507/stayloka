"""Aturan bisnis API TV (/stayloka/api/tv/*), dipanggil controller.

- TV tidak login Odoo. Rute berjalan sebagai pengguna publik; semua akses data di sini memakai sudo,
  jadi setiap metode memeriksa token sendiri dan hanya mengembalikan data milik TV itu.
- Token dikirim TV lewat header Authorization: Bearer <token>. Yang disimpan hanya hash-nya.
- Database dipilih TV lewat header X-Odoo-Database (server berisi beberapa database).
"""
import secrets
from datetime import timedelta

from odoo import api, fields, models
from odoo.exceptions import MissingError, UserError

from .perintah import HASIL_MAKS, STATUS_TERBUKA
from .tv import KODE_BERLAKU, hash_token

# Pendaftaran baru per alamat IP dalam jendela waktu (satu hotel bisa memasang banyak TV sekaligus)
BATAS_DAFTAR_IP = 30
JENDELA_DAFTAR = timedelta(minutes=15)
PANJANG_ISIAN = {'device_id': 128, 'model': 64, 'versi_app': 32}
LAYANAN = {'aktif': 'aktif', 'tenggang': 'aktif', 'ditangguhkan': 'ditangguhkan', 'berhenti': 'berhenti',
           'draf': 'ditangguhkan'}


class TokenTidakSah(Exception):
    """Token kosong, salah, atau milik TV yang sudah dihapus. Controller menjawab 401."""


class TerlaluSering(UserError):
    """Batas permintaan terlampaui. Controller menjawab 429."""


def waktu(nilai):
    return nilai.strftime('%Y-%m-%dT%H:%M:%SZ') if nilai else None


def teks(nilai, nama):
    if nilai is None:
        return False
    if not isinstance(nilai, str):
        raise UserError('Isian %s harus berupa teks.' % nama)
    nilai = nilai.strip()
    if len(nilai) > PANJANG_ISIAN[nama]:
        raise UserError('Isian %s terlalu panjang.' % nama)
    return nilai or False


class Api(models.AbstractModel):
    _name = 'stayloka.api'
    _description = 'API TV Stayloka'

    @api.model
    def _tv(self, token):
        tv = self.env['stayloka.tv']._dari_token(token)
        if not tv:
            raise TokenTidakSah()
        return tv

    @api.model
    def daftar(self, isian, ip):
        """TV baru (atau TV yang dilepas) meminta token dan kode pasangan."""
        isian = isian if isinstance(isian, dict) else {}
        Tv = self.env['stayloka.tv'].sudo()
        sekarang = fields.Datetime.now()
        if ip and Tv.search_count([('ip_daftar', '=', ip),
                                   ('create_date', '>=', sekarang - JENDELA_DAFTAR)]) >= BATAS_DAFTAR_IP:
            raise TerlaluSering('Terlalu banyak pendaftaran TV dari jaringan ini. Coba lagi beberapa menit lagi.')
        token = secrets.token_urlsafe(32)
        tv = Tv.create({
            'token_hash': hash_token(token),
            'kode_pasangan': Tv._kode_baru(),
            'kode_berlaku': sekarang + KODE_BERLAKU,
            'device_id': teks(isian.get('device_id'), 'device_id'),
            'model_perangkat': teks(isian.get('model'), 'model'),
            'versi_app': teks(isian.get('versi_app'), 'versi_app'),
            'ip_daftar': ip or False,
            'ip_terakhir': ip or False,
            'terakhir_terlihat': sekarang,
        })
        # Token hanya dikirim sekali, di jawaban ini. Server tidak bisa menampilkannya lagi.
        return {'token': token, 'kode_pasangan': tv.kode_pasangan, 'kode_berlaku': waktu(tv.kode_berlaku)}

    @api.model
    def status(self, token, ip, versi_app=None):
        """Keadaan TV. Dipanggil berkala; sekaligus mencatat TV terlihat (online)."""
        tv = self._tv(token)
        if tv.status_pasang == 'dilepas':
            # Token lama tidak berlaku lagi untuk tayang; TV harus mendaftar ulang
            return {'status_pasang': 'dilepas'}
        nilai = {'terakhir_terlihat': fields.Datetime.now(), 'ip_terakhir': ip or False}
        versi = teks(versi_app, 'versi_app')
        if versi:
            nilai['versi_app'] = versi
        tv.write(nilai)
        if tv.status_pasang == 'menunggu':
            tv._perbarui_kode()
            return {'status_pasang': 'menunggu', 'kode_pasangan': tv.kode_pasangan,
                    'kode_berlaku': waktu(tv.kode_berlaku)}
        return self._data_terpasang(tv)

    @api.model
    def _data_terpasang(self, tv):
        properti = tv.properti_id
        return {
            'status_pasang': 'terpasang',
            'properti': {'kode': properti.kode, 'nama': properti.name},
            'kamar': {'nomor': tv.kamar_id.nomor},
            'layanan': LAYANAN[properti.status],
            'versi_terbit': properti._publikasi_terakhir().versi or 0,
        }

    @api.model
    def detak(self, token, ip, isian):
        """Sinyal berkala TV (mis. tiap 60 detik). Sama dengan status, ditambah perintah yang belum selesai."""
        isian = isian if isinstance(isian, dict) else {}
        hasil = self.status(token, ip, isian.get('versi_app'))
        if hasil['status_pasang'] != 'terpasang':
            return hasil
        perintah = self.env['stayloka.tv.perintah'].sudo().search(
            [('tv_id', '=', self._tv(token).id), ('status', 'in', STATUS_TERBUKA)], order='id')
        perintah.filtered(lambda p: p.status == 'antre').write(
            {'status': 'terkirim', 'waktu_kirim': fields.Datetime.now()})
        return dict(hasil, perintah=perintah._data_api())

    @api.model
    def lapor_perintah(self, token, perintah_id, isian):
        """Hasil perintah dari TV. Laporan ulang atas perintah yang sudah ditutup diabaikan."""
        tv = self._tv(token)
        isian = isian if isinstance(isian, dict) else {}
        berhasil = isian.get('berhasil')
        if not isinstance(berhasil, bool):
            raise UserError('Isian berhasil harus true atau false.')
        pesan = isian.get('pesan')
        if pesan is not None and not isinstance(pesan, str):
            raise UserError('Isian pesan harus berupa teks.')
        perintah = self.env['stayloka.tv.perintah'].sudo().search(
            [('id', '=', perintah_id), ('tv_id', '=', tv.id)])
        if not perintah or tv.status_pasang != 'terpasang':
            raise MissingError('Perintah tidak ditemukan.')
        if perintah.status in STATUS_TERBUKA:
            perintah.write({'status': 'selesai' if berhasil else 'gagal',
                            'waktu_selesai': fields.Datetime.now(),
                            'hasil': (pesan or '').strip()[:HASIL_MAKS] or False})
            if perintah.inap_id:
                perintah.inap_id._terima_laporan(perintah, berhasil)
        return {'id': perintah.id, 'status': perintah.status}
