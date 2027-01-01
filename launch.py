"""Start only on loopback. The tab receives a fresh capability in the URL fragment."""
import errno
import os
import socket
import sys
import threading
import time
import webbrowser
import uvicorn
from storage import data_dir
from main import KEY,app


def acquire():
    folder = data_dir()
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    file = (folder/'app.lock').open('a+b')
    file.seek(0)
    try:
        if os.name=='nt':
            import msvcrt
            msvcrt.locking(file.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(file,fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as exc:
        file.close()
        if exc.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            raise
        # Notify the existing process without storing a port or the private URL.
        os.utime(file.name, None)
        return None
    return file


def main():
    lock = acquire()
    if lock is None:
        return
    with lock, socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        port = sock.getsockname()[1]
        config = uvicorn.Config(app,host='127.0.0.1',port=port,log_level='error',access_log=False)
        server = uvicorn.Server(config)

        def open_tab():
            while not server.started:
                if server.should_exit:
                    return
                time.sleep(.15)
            last_request = None
            while not server.should_exit:
                stamp = os.stat(lock.name).st_mtime_ns
                if stamp != last_request:
                    last_request = stamp
                    webbrowser.open(f'http://127.0.0.1:{port}/#'+KEY,new=2)
                    print('Окно открыто. Для завершения нажмите Ctrl+C.')
                time.sleep(.6)

        threading.Thread(target=open_tab,daemon=True).start()
        try:
            server.run(sockets=[sock])
        except KeyboardInterrupt:
            pass
        if not server.started:
            sys.exit('Не удалось запустить приложение. Старые данные не удалены.')


if __name__ == '__main__':
    main()
