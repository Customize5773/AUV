"""Viewer kamera MJPEG untuk browser. Hanya mendengar di 127.0.0.1 Jetson: buka lewat SSH tunnel,
tidak ada port baru yang terbuka ke jaringan. Laptop: ssh -L 8090:127.0.0.1:8090 auv-wifi -> http://localhost:8090
"""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Viewer:
    def __init__(self, port):
        self.frame, self.cond = b'', threading.Condition()
        viewer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_): pass

            def do_GET(self):
                self.send_response(200)
                self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=f')
                self.end_headers()
                try:
                    while True:
                        with viewer.cond:
                            viewer.cond.wait(2)
                            frame = viewer.frame
                        self.wfile.write(b'--f\r\nContent-Type: image/jpeg\r\n\r\n' + frame + b'\r\n')
                except (BrokenPipeError, ConnectionResetError):
                    pass

        self.server = ThreadingHTTPServer(('127.0.0.1', port), Handler)
        self.server.daemon_threads = True
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def publish(self, jpeg):
        with self.cond:
            self.frame = jpeg
            self.cond.notify_all()

    def close(self):
        self.server.shutdown()
