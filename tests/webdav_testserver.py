"""Kleiner WebDAV-Server für die Tests (pip install wsgidav cheroot). Aufruf: python webdav_testserver.py ORDNER PORT"""
import sys
from cheroot import wsgi
from wsgidav.wsgidav_app import WsgiDAVApp

root, port = sys.argv[1], int(sys.argv[2])
config = {
    "host": "127.0.0.1", "port": port, "provider_mapping": {"/": root}, "verbose": 0, "logging": {"enable": False},
    "http_authenticator": {"domain_controller": None, "accept_basic": True, "accept_digest": False, "default_to_digest": False},
    "simple_dc": {"user_mapping": {"*": {"dienst": {"password": "geheim"}}}},
    "lock_storage": True, "property_manager": True,
}
server = wsgi.Server((config["host"], port), WsgiDAVApp(config))
try:
    server.start()
except KeyboardInterrupt:
    server.stop()
