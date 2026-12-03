"""Avvio del server: due porte, la stessa applicazione.

- HTTP_PORT (8000): per il computer server (127.0.0.1, il traffico non esce dal computer).
  Gli altri dispositivi che la usano vengono solo rimandati all'indirizzo HTTPS.
- HTTPS_PORT (8443): cifrata, per tablet e display della rete locale.

Uso da riga di comando, dalla radice del progetto (sviluppo e test):
    py -m gdm.server [--http-port 8000] [--https-port 8443]
"""
import argparse
import asyncio

import uvicorn

from gdm import tls

HTTP_PORT = 8000
# Cifrari per TLS 1.2 (TLS 1.3 ha i suoi, sempre attivi). Il predefinito di uvicorn ("TLSv1") accetta solo
# i vecchi cifrari CBC-SHA1: i browser che con TLS 1.2 propongono solo cifrari moderni (molti telefoni e
# tablet) si vedevano chiudere la connessione durante la negoziazione.
CIFRARI_TLS12 = "ECDHE+AESGCM:ECDHE+CHACHA20:ECDHE+AES:!aNULL:!eNULL:!MD5:!DSS"
HTTPS_PORT = 8443


def create_servers(app, http_port: int = HTTP_PORT, https_port: int = HTTPS_PORT,
                   log_config=uvicorn.config.LOGGING_CONFIG) -> list[uvicorn.Server]:
    """I due server uvicorn. Il ciclo di vita dell'app (avvio, battito) gira una volta sola: sul primo."""
    cert, key = tls.ensure_certificate()
    app.state.https_port = https_port
    # proxy_headers=False: l'indirizzo del dispositivo è sempre quello della connessione. Con il valore
    # predefinito uvicorn userebbe X-Forwarded-For dagli indirizzi della variabile d'ambiente
    # FORWARDED_ALLOW_IPS: con "*" un dispositivo in rete potrebbe dichiararsi 127.0.0.1 (Admin e Regia).
    http = uvicorn.Config(app, host="0.0.0.0", port=http_port, log_config=log_config, proxy_headers=False)
    https = uvicorn.Config(app, host="0.0.0.0", port=https_port, log_config=log_config, lifespan="off",
                           ssl_certfile=str(cert), ssl_keyfile=str(key), ssl_ciphers=CIFRARI_TLS12,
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
    parser = argparse.ArgumentParser(description="Gare di Mate: server")
    parser.add_argument("--http-port", type=int, default=HTTP_PORT)
    parser.add_argument("--https-port", type=int, default=HTTPS_PORT)
    args = parser.parse_args()
    from gdm.main import app
    run(create_servers(app, args.http_port, args.https_port))
