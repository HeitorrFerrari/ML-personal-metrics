"""Servidor local do painel. Sem dependências: só a biblioteca padrão.

Uso:
    python app.py                 # http://127.0.0.1:8000
    python app.py --porta 8080
"""

import argparse
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from src.dashboard import renderizar_erro, renderizar_pagina
from src.db import init_db
from src.log import configurar_logging

logger = logging.getLogger(__name__)


class PainelHandler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if url.path != "/":
            self._responder(404, "<!doctype html><title>404</title><p>Página não encontrada.</p>")
            return
        try:
            html = renderizar_pagina(parse_qs(url.query))
        except Exception:
            logger.exception("falha ao renderizar o painel")
            self._responder(500, renderizar_erro())
            return
        self._responder(200, html)

    def _responder(self, status: int, html: str) -> None:
        corpo = html.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; form-action 'self'",
        )
        self.end_headers()
        self.wfile.write(corpo)

    def log_message(self, formato: str, *args) -> None:
        logger.info("%s %s", self.address_string(), formato % args)


def main() -> None:
    parser = argparse.ArgumentParser(description="Painel local de métricas do vendedor.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--porta", type=int, default=8000)
    args = parser.parse_args()

    configurar_logging()
    init_db()
    servidor = ThreadingHTTPServer((args.host, args.porta), PainelHandler)
    logger.info("painel em http://%s:%d", args.host, args.porta)
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        logger.info("encerrando o painel")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()
