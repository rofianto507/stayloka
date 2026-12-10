"""Jalur API TV (/stayloka/api/tv). Aturan bisnis ada di models/api.py.

- Kontrak lengkap untuk pengembang aplikasi TV: docs/API_TV.md.
- TV tidak punya sesi Odoo: auth='public', tanpa CSRF, database lewat header X-Odoo-Database,
  token lewat header Authorization: Bearer <token>.
- Kegagalan di tengah penyimpanan dibatalkan seluruhnya lewat savepoint.
- Pesan galat teknis Odoo tidak diteruskan ke TV.
"""
import json

from psycopg2 import IntegrityError

from odoo import http
from odoo.exceptions import AccessError, MissingError, UserError
from odoo.http import request
from odoo.tools import mute_logger

from odoo.addons.stayloka.models.api import TerlaluSering, TokenTidakSah

ISIAN_MAKS = 4 * 1024


def jawab(data=None, status=200, galat=None):
    isi = {'ok': True, 'data': data} if galat is None else {'ok': False, 'galat': galat}
    return request.make_json_response(isi, status=status, headers=[('Cache-Control', 'no-store')])


def baca_isian():
    """Badan permintaan JSON (objek); kosong = {}."""
    data = request.httprequest.get_data(cache=False)
    if not data:
        return {}
    if len(data) > ISIAN_MAKS:
        raise UserError('Isian terlalu besar.')
    try:
        nilai = json.loads(data)
    except ValueError:
        raise UserError('Isian tidak terbaca.') from None
    if not isinstance(nilai, dict):
        raise UserError('Isian tidak terbaca.')
    return nilai


def token():
    kepala = request.httprequest.headers.get('Authorization', '')
    jenis, _, nilai = kepala.partition(' ')
    return nilai.strip() if jenis.lower() == 'bearer' else ''


def jalankan(fungsi, berkas=False):
    """berkas=True: fungsi mengembalikan (isi, mimetype) dan dijawab sebagai berkas, bukan JSON."""
    ip = request.httprequest.remote_addr
    try:
        with mute_logger('odoo.sql_db'), request.env.cr.savepoint():
            hasil = fungsi(request.env['stayloka.api'], ip)
            request.env.flush_all()
        if berkas:
            isi, mimetype = hasil
            # Alamat berkas memuat sha1 isinya, jadi aman disimpan lama oleh TV
            return request.make_response(isi, headers=[
                ('Content-Type', mimetype), ('Content-Length', str(len(isi))),
                ('Cache-Control', 'private, max-age=31536000, immutable'),
                ('X-Content-Type-Options', 'nosniff')])
        return jawab(hasil)
    except TokenTidakSah:
        return jawab(status=401, galat='Token TV tidak dikenal. Daftarkan ulang TV.')
    except TerlaluSering as galat:
        return jawab(status=429, galat=str(galat))
    except AccessError:
        return jawab(status=403, galat='Tidak berwenang.')
    except MissingError:
        return jawab(status=404, galat='Data tidak ditemukan.')
    except IntegrityError:
        return jawab(status=409, galat='Permintaan bentrok dengan data lain. Coba lagi.')
    except UserError as galat:
        return jawab(status=400, galat=str(galat))


class TvApi(http.Controller):

    @http.route('/stayloka/api/tv/daftar', type='http', auth='public', methods=['POST'], csrf=False,
                save_session=False)
    def daftar(self):
        return jalankan(lambda api, ip: api.daftar(baca_isian(), ip))

    @http.route('/stayloka/api/tv/status', type='http', auth='public', methods=['GET'], csrf=False,
                save_session=False)
    def status(self, versi_app=None, **_lain):
        return jalankan(lambda api, ip: api.status(token(), ip, versi_app))

    @http.route('/stayloka/api/tv/konfigurasi', type='http', auth='public', methods=['GET'], csrf=False,
                save_session=False)
    def konfigurasi(self, versi=None, **_lain):
        return jalankan(lambda api, ip: api.konfigurasi(token(), versi))

    @http.route('/stayloka/api/tv/media/<string:sha1>', type='http', auth='public', methods=['GET'],
                csrf=False, save_session=False)
    def media(self, sha1):
        return jalankan(lambda api, ip: api.media(token(), sha1), berkas=True)

    @http.route('/stayloka/api/tv/detak', type='http', auth='public', methods=['POST'], csrf=False,
                save_session=False)
    def detak(self):
        return jalankan(lambda api, ip: api.detak(token(), ip, baca_isian()))

    @http.route('/stayloka/api/tv/permintaan', type='http', auth='public', methods=['POST'], csrf=False,
                save_session=False)
    def permintaan(self):
        return jalankan(lambda api, ip: api.minta_layanan(token(), baca_isian()))

    @http.route('/stayloka/api/tv/perintah/<int:perintah_id>/selesai', type='http', auth='public',
                methods=['POST'], csrf=False, save_session=False)
    def perintah_selesai(self, perintah_id):
        return jalankan(lambda api, ip: api.lapor_perintah(token(), perintah_id, baca_isian()))
