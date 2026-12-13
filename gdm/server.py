"""Avvio del server: due porte, la stessa applicazione.

- HTTP_PORT (8000): per il computer server (127.0.0.1, il traffico non esce dal computer).
  Gli altri dispositivi che la usano vengono solo rimandati all'indirizzo HTTPS.
- HTTPS_PORT (8443): cifrata, per tablet e display della rete locale.

Uso da riga di comando, dalla radice del progetto (sviluppo e test):
    py -m gdm.server [--http-port 8000] [--https-port 8443]
"""
import argparse
import asyncio
import re
import ssl
from asyncio import sslproto

import uvicorn
from uvicorn.protocols.http.auto import AutoHTTPProtocol

from gdm import tls

HTTP_PORT = 8000
# Cifrari per TLS 1.2 (TLS 1.3 ha i suoi, sempre attivi). Il predefinito di uvicorn ("TLSv1") accetta solo
# i vecchi cifrari CBC-SHA1: i browser che con TLS 1.2 propongono solo cifrari moderni (molti telefoni e
# tablet) si vedevano chiudere la connessione durante la negoziazione.
CIFRARI_TLS12 = "ECDHE+AESGCM:ECDHE+CHACHA20:ECDHE+AES:!aNULL:!eNULL:!MD5:!DSS"
HTTPS_PORT = 8443


PERCORSO_SICURO = re.compile(rb"/[!-~]{0,2000}")  # solo caratteri ASCII stampabili, niente spazi né a capo


class PortaHttps(asyncio.Protocol):
    """Protocollo della porta HTTPS che accetta anche richieste in chiaro, per rimandarle a HTTPS.

    Scrivendo nel browser «192.168.1.10:8443» senza «https://», il browser prova «http://» (con un indirizzo IP
    non passa da solo a HTTPS): prima il server chiudeva la connessione e la pagina risultava vuota o
    irraggiungibile, mentre la porta 8000 funzionava sempre. Ora il primo byte decide:
    - 0x16 (inizio di una negoziazione TLS): la connessione passa a TLS e poi al protocollo HTTP di uvicorn,
      come faceva prima create_server(ssl=...). I byte già letti vanno nel buffer d'ingresso di SSLProtocol,
      come fa asyncio stesso in loop.start_tls (gh-142352);
    - altrimenti: richiesta in chiaro, a cui si risponde solo con un rimando a https:// sullo stesso indirizzo
      (preso dalla connessione, non dall'intestazione Host) e lo stesso percorso, poi si chiude. Nessun dato
      dell'applicazione passa mai in chiaro.
    Il contesto TLS è nell'attributo di classe `contesto` (sottoclasse creata in create_servers)."""
    contesto: ssl.SSLContext
    ATTESA = 15.0        # secondi per ricevere il primo byte (o la prima riga in chiaro)
    PRIMA_RIGA = 8192    # byte al massimo per la prima riga di una richiesta in chiaro

    def __init__(self, config, server_state, app_state, _loop=None):
        self._config, self._server_state, self._app_state = config, server_state, app_state
        self._loop = _loop or asyncio.get_event_loop()
        self._transport = None
        self._timer = None
        self._dati = b""

    def connection_made(self, transport):
        self._transport = transport
        self._timer = self._loop.call_later(self.ATTESA, transport.close)

    def connection_lost(self, exc):
        if self._timer:
            self._timer.cancel()

    def eof_received(self):
        return False  # il dispositivo ha chiuso prima di dire qualcosa: si chiude

    def data_received(self, data):
        self._dati += data
        if self._dati[:1] == b"\x16":
            self._passa_a_tls()
        elif b"\r\n" in self._dati or len(self._dati) > self.PRIMA_RIGA:
            self._rimanda_a_https()

    def _passa_a_tls(self):
        self._timer.cancel()
        app_protocol = AutoHTTPProtocol(config=self._config, server_state=self._server_state,
                                        app_state=self._app_state, _loop=self._loop)
        ssl_protocol = sslproto.SSLProtocol(self._loop, app_protocol, self.contesto, None, server_side=True,
                                            ssl_handshake_timeout=60.0, ssl_shutdown_timeout=30.0)
        ssl_protocol._incoming.write(self._dati)  # il ClientHello già letto
        transport = self._transport
        transport.pause_reading()  # come loop.start_tls: niente dati prima di connection_made
        transport.set_protocol(ssl_protocol)
        self._loop.call_soon(ssl_protocol.connection_made, transport)
        self._loop.call_soon(transport.resume_reading)

    def _rimanda_a_https(self):
        self._timer.cancel()
        prima_riga = self._dati.split(b"\r\n", 1)[0].split(b" ")
        percorso = b"/"
        if len(prima_riga) == 3 and PERCORSO_SICURO.fullmatch(prima_riga[1]):
            percorso = prima_riga[1]
        ip, porta = self._transport.get_extra_info("sockname")[:2]
        host = f"[{ip}]" if ":" in ip else ip
        self._transport.write(b"HTTP/1.1 301 Moved Permanently\r\n"
                              b"Location: https://" + f"{host}:{porta}".encode() + percorso + b"\r\n"
                              b"Content-Length: 0\r\nConnection: close\r\nCache-Control: no-store\r\n\r\n")
        self._transport.close()


def create_servers(app, http_port: int = HTTP_PORT, https_port: int = HTTPS_PORT,
                   log_config=uvicorn.config.LOGGING_CONFIG) -> list[uvicorn.Server]:
    """I due server uvicorn. Il ciclo di vita dell'app (avvio, battito) gira una volta sola: sul primo."""
    cert, key = tls.ensure_certificate()
    app.state.https_port = https_port
    contesto = uvicorn.config.create_ssl_context(certfile=str(cert), keyfile=str(key), password=None,
                                                 ssl_version=ssl.PROTOCOL_TLS_SERVER, cert_reqs=ssl.CERT_NONE,
                                                 ca_certs=None, ciphers=CIFRARI_TLS12)
    # proxy_headers=False: l'indirizzo del dispositivo è sempre quello della connessione. Con il valore
    # predefinito uvicorn userebbe X-Forwarded-For dagli indirizzi della variabile d'ambiente
    # FORWARDED_ALLOW_IPS: con "*" un dispositivo in rete potrebbe dichiararsi 127.0.0.1 (Admin e Regia).
    http = uvicorn.Config(app, host="0.0.0.0", port=http_port, log_config=log_config, proxy_headers=False)
    # Porta HTTPS: il TLS lo apre PortaHttps (non create_server(ssl=...)), così risponde anche in chiaro con
    # un rimando. Per questo uvicorn scrive nel log "Uvicorn running on http://0.0.0.0:8443".
    https = uvicorn.Config(app, host="0.0.0.0", port=https_port, log_config=log_config, lifespan="off",
                           http=type("PortaHttpsGara", (PortaHttps,), {"contesto": contesto}),
                           proxy_headers=False)
    return [uvicorn.Server(http), uvicorn.Server(https)]


def run(servers: list[uvicorn.Server]):
    """Esegue i server finché non viene chiesto di fermarli (should_exit) o finché uno si ferma."""
    async def main():
        tasks = [asyncio.create_task(s.serve()) for s in servers]
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        for s in servers:  # se uno si ferma (es. porta occupata) si ferma anche l'altro
            s.should_exit = True
        await asyncio.gather(*tasks, return_exceptions=True)
    asyncio.run(main())


def started(servers: list[uvicorn.Server]) -> bool:
    return all(s.started for s in servers)


def stop(servers: list[uvicorn.Server]):
    for s in servers:
        s.should_exit = True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Feuerbach: server")
    parser.add_argument("--http-port", type=int, default=HTTP_PORT)
    parser.add_argument("--https-port", type=int, default=HTTPS_PORT)
    args = parser.parse_args()
    from gdm.main import app
    run(create_servers(app, args.http_port, args.https_port))
