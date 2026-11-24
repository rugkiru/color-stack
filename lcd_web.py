import http.server
import socketserver
import os

os.chdir("/home/ohseojin/pi-game")

class Handler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/" or self.path.startswith("/?"):
            html = """<!doctype html><html><head><meta charset="utf-8"><title>LCD View</title>
<style>body{background:#111;display:flex;justify-content:center;align-items:center;height:100vh;margin:0}
img{width:480px;height:480px;image-rendering:pixelated;border:2px solid #555}</style></head>
<body><img id="s" src="/lcd_view.jpg"><script>
setInterval(()=>{document.getElementById("s").src="/lcd_view.jpg?t="+Date.now();},100);
</script></body></html>"""
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(html.encode("utf-8"))
        else:
            super().do_GET()

    def log_message(self, format, *args):
        pass

with socketserver.TCPServer(("0.0.0.0", 8000), Handler) as httpd:
    httpd.serve_forever()
