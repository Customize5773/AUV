"""Viewer kamera (JPEG per permintaan, coba ulang otomatis) untuk browser. Hanya mendengar di 127.0.0.1 Jetson: buka lewat SSH tunnel,
tidak ada port baru yang terbuka ke jaringan. Laptop: ssh -L 8090:127.0.0.1:8090 auv-wifi -> http://localhost:8090
"""
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


PAGE = b"""<!doctype html><title>AUV</title><body style="margin:0;background:#000">
<img id="v" style="width:100%"><div id="s" style="color:#0f0;font:14px monospace;position:fixed;top:4px;left:4px"></div>
<script>
const v=document.getElementById('v'),s=document.getElementById('s');let ok=Date.now();
function next(){const i=new Image();i.onload=()=>{v.src=i.src;ok=Date.now();s.textContent='';setTimeout(next,150)};
i.onerror=()=>{s.textContent='putus '+((Date.now()-ok)/1000).toFixed(0)+' s, mencoba lagi...';setTimeout(next,500)};
i.src='/frame.jpg?'+Date.now()}
next();
</script>"""


class Viewer:
    def __init__(self, port):
        self.frame, self.cond = b'', threading.Condition()
        viewer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_): pass

            def do_GET(self):
                # WiFi kolam putus-putus: halaman meminta satu JPEG per permintaan dan mencoba lagi sendiri
                # (stream MJPEG panjang berhenti total di browser sekali koneksi tersendat).
                if self.path.startswith('/frame.jpg'):
                    with viewer.cond:
                        frame = viewer.frame
                    body, kind = frame, 'image/jpeg'
                else:
                    body, kind = PAGE, 'text/html'
                self.send_response(200 if body else 503)
                self.send_header('Content-Type', kind)
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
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
