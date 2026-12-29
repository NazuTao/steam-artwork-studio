"""Lanzador local de Steam Artwork Studio.

Uso:
    python app.py                 # abre el navegador en http://127.0.0.1:5000
    python app.py --no-browser    # solo levanta el servidor
    python app.py --port 8765
"""
from __future__ import annotations

import argparse
import os
import shutil
import socket
import threading
import time
import webbrowser

from steam_studio import create_app
from steam_studio.config import APP_NAME, APP_VERSION, DATA_DIR, ensure_dirs, purge_temp


def _lock_data_dir():
    """Candado de data/: devuelve el archivo abierto, o None si otra ventana lo tiene."""
    handle = open(DATA_DIR / ".lock", "a+")
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def _purge_on_window_close():
    """Windows: limpia tambien al cerrar la ventana con la X, cerrar sesion o apagar."""
    if os.name != "nt":
        return None
    import ctypes
    from ctypes import wintypes

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.DWORD)
    def handler(event):
        if event in (2, 5, 6):  # CLOSE, LOGOFF, SHUTDOWN
            purge_temp()
        return False  # Windows sigue con el cierre normal

    ctypes.windll.kernel32.SetConsoleCtrlHandler(handler, True)
    return handler  # hay que conservar la referencia


def _port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((host, port))
            return True
        except OSError:
            return False


def _pick_port(host: str, preferred: int) -> int:
    if preferred and _port_free(host, preferred):
        return preferred
    for port in range(preferred or 5000, (preferred or 5000) + 40):
        if _port_free(host, port):
            return port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


def _open_browser_later(url: str) -> None:
    def _open() -> None:
        time.sleep(0.9)
        try:
            webbrowser.open(url)
        except Exception:
            pass

    threading.Thread(target=_open, daemon=True).start()


def main() -> None:
    parser = argparse.ArgumentParser(description=f"{APP_NAME} - editor local de arte para Steam")
    parser.add_argument("--host", default="127.0.0.1", help="Interfaz de red (por defecto solo local)")
    parser.add_argument("--port", type=int, default=5000, help="Puerto preferido (si esta ocupado se busca otro)")
    parser.add_argument("--no-browser", action="store_true", help="No abrir el navegador automaticamente")
    args = parser.parse_args()

    ensure_dirs()
    lock = _lock_data_dir()
    if lock:
        purge_temp()
    console_handler = _purge_on_window_close() if lock else None
    port = _pick_port(args.host, args.port)
    url = f"http://{args.host}:{port}/"
    app = create_app()

    print("=" * 66)
    print(f"  {APP_NAME} v{APP_VERSION}")
    print("=" * 66)
    print(f"  URL local : {url}")
    print(f"  Datos     : {DATA_DIR}")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        print("  [AVISO] FFmpeg/FFprobe no estan en el PATH: los GIF/video no se podran procesar.")
    else:
        print("  FFmpeg    : OK")
    print("  Sin subida automatica a Steam: tu descargas el ZIP y lo subes manualmente.")
    print("  Los archivos temporales se borran al abrir y al cerrar la app.")
    print("  Pulsa Ctrl+C en esta ventana para cerrar la app.")
    print("=" * 66)

    if not args.no_browser:
        _open_browser_later(url)

    try:
        # use_reloader=False: evita abrir el navegador dos veces y problemas con hilos.
        app.run(host=args.host, port=port, debug=False, threaded=True, use_reloader=False)
    except KeyboardInterrupt:
        print("\nCerrando Steam Artwork Studio...")
    finally:
        if lock:
            purge_temp()
            lock.close()


if __name__ == "__main__":
    main()
