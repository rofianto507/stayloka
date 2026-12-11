"""Halaman depan (landing page) di alamat utama.

- Pengunjung yang belum masuk melihat static/landing/index.html; yang sudah masuk langsung ke aplikasi.
- /privasi dan /ketentuan: kebijakan privasi serta syarat & ketentuan (juga dibutuhkan untuk Play Store).
- Halamannya HTML biasa: dua bahasa dan pilihan bayar bulanan/tahunan diatur skrip di dalamnya.
  Harga dan nomor WhatsApp tertulis di berkas itu, tidak diambil dari menu Paket.
"""
from odoo import http
from odoo.addons.web.controllers.home import Home
from odoo.http import request
from werkzeug.exceptions import NotFound
from odoo.tools.misc import file_open


class Depan(Home):

    @http.route()
    def index(self, s_action=None, db=None, **kw):
        if not request.db or request.session.uid:
            return super().index(s_action=s_action, db=db, **kw)
        with file_open('stayloka/static/landing/index.html') as berkas:
            return request.make_response(berkas.read(), headers=[('Content-Type', 'text/html; charset=utf-8')])

    def _halaman(self, nama):
        if not request.db:
            raise NotFound()
        with file_open('stayloka/static/landing/%s.html' % nama) as berkas:
            return request.make_response(berkas.read(), headers=[('Content-Type', 'text/html; charset=utf-8')])

    @http.route(['/privasi', '/privacy'], type='http', auth='public')
    def privasi(self, **kw):
        return self._halaman('privasi')

    @http.route(['/ketentuan', '/terms'], type='http', auth='public')
    def ketentuan(self, **kw):
        return self._halaman('ketentuan')
