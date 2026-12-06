import csv
import http.server
import json
import os
import re
import socketserver
import threading
import webbrowser

PORT = 8000
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CSV_FILE = os.path.join(BASE_DIR, "tareas.csv")
INDEX_FILE = os.path.join(BASE_DIR, "index.html") 
FIELDNAMES = [
    "id", "tipo", "curso", "unidad", "titulo", "descripcion",
    "puntos", "fecha_entrega", "etiqueta_fecha", "urgencia",
    "estado", "destino", "video_titulo", "video_fecha", "resumen_ia", "recursos"
]


def leer_csv():
    if not os.path.exists(CSV_FILE):
        raise FileNotFoundError(f"No se encontró el archivo CSV requerido en: {CSV_FILE}")
    with open(CSV_FILE, mode="r", encoding="utf-8", newline="") as f:
        reader = csv.DictReader(f)
        rows = []
        for row in reader:
            if not row.get("id"):
                continue
            row["id"] = int(row["id"])
            row["puntos"] = int(row["puntos"] or 0)
            rows.append(row)
        return rows


def guardar_csv(rows):
    with open(CSV_FILE, mode="w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        for r in rows:
            writer.writerow({k: r.get(k, "") for k in FIELDNAMES})


def parsear_cronograma_texto(texto, siguiente_id, auto_publicar):
    lineas = [l.strip() for l in texto.splitlines() if l.strip()]
    nuevos = []
    for linea in lineas:
        pts_match = re.search(r"(\d+)\s*pts", linea, re.IGNORECASE)
        puntos = int(pts_match.group(1)) if pts_match else 0

        fecha_match = re.search(r"(\d{4}-\d{2}-\d{2})", linea)
        fecha_iso = f"{fecha_match.group(1)}T23:59:00" if fecha_match else "2026-12-12T23:59:00"
        etiqueta_fecha = f"{fecha_match.group(1)} · 23:59" if fecha_match else "12 dic · 23:59"

        unidad_match = re.search(r"(Unidad\s*\d+)", linea, re.IGNORECASE)
        unidad = unidad_match.group(1).title() if unidad_match else "Unidad 03"

        destino = "Novedades" if "novedades" in linea.lower() or puntos == 0 else "Trabajo en clase"
        titulo_limpio = re.sub(r"\(.*?\)", "", linea).strip(" -.")

        nuevos.append({
            "id": siguiente_id,
            "tipo": "tarea" if auto_publicar else "borrador",
            "curso": "Arquitectura del Software",
            "unidad": unidad,
            "titulo": titulo_limpio[:80] if titulo_limpio else "Actividad de cronograma",
            "descripcion": linea,
            "puntos": puntos,
            "fecha_entrega": fecha_iso,
            "etiqueta_fecha": etiqueta_fecha,
            "urgencia": "Nueva actividad" if auto_publicar else "",
            "estado": "asignado" if auto_publicar else "borrador",
            "destino": destino,
            "video_titulo": f"Sesión: {unidad}",
            "video_fecha": "GRABACIÓN VINCULADA · CSV",
            "resumen_ia": f"Actividad extraída del cronograma: {linea}",
            "recursos": "Guía de estudio (PDF)"
        })
        siguiente_id += 1
    return nuevos


class AulaCSVHandler(http.server.BaseHTTPRequestHandler):
    def _send_json(self, data, status=200):
        payload = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        if self.path == "/" or self.path.startswith("/index.html"):
            if not os.path.exists(INDEX_FILE):
                self.send_error(404, "No se encontró index.html")
                return
            with open(INDEX_FILE, "rb") as f:
                html = f.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
        elif self.path == "/api/datos":
            try:
                self._send_json({"ok": True, "datos": leer_csv()})
            except Exception as e:
                self._send_json({"ok": False, "error": str(e)}, status=500)
        else:
            self.send_error(404, "Ruta no encontrada")

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        body = json.loads(self.rfile.read(length).decode("utf-8") or "{}")
        rows = leer_csv()

        if self.path == "/api/aprobar":
            for r in rows:
                if r["tipo"] == "borrador":
                    r["tipo"] = "tarea"
                    r["estado"] = "asignado"
                    r["urgencia"] = "Nueva actividad"
            guardar_csv(rows)
            self._send_json({"ok": True, "datos": rows})

        elif self.path == "/api/ajustar":
            accion = body.get("accion")
            for r in rows:
                if r["tipo"] == "borrador":
                    if accion == "puntos" and r["puntos"] > 0:
                        r["puntos"] += 5
                    elif accion == "fecha":
                        r["etiqueta_fecha"] = r["etiqueta_fecha"].replace("10 dic", "11 dic").replace("11 dic", "12 dic")
            guardar_csv(rows)
            self._send_json({"ok": True, "datos": rows})

        elif self.path == "/api/procesar_cronograma":
            texto = body.get("texto", "").strip()
            if not texto:
                self._send_json({"ok": False, "error": "Debes ingresar el texto o contenido CSV del cronograma."}, status=400)
                return
            siguiente_id = max([r["id"] for r in rows], default=0) + 1
            auto_pub = bool(body.get("auto_publicar", False))
            nuevos = parsear_cronograma_texto(texto, siguiente_id, auto_pub)
            rows.extend(nuevos)
            guardar_csv(rows)
            self._send_json({"ok": True, "datos": rows})
        else:
            self._send_json({"ok": False, "error": "Operación no soportada"}, status=400)


if __name__ == "__main__":
    datos_iniciales = leer_csv()
    print(f"Cargados {len(datos_iniciales)} registros reales desde {CSV_FILE}")
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.TCPServer(("", PORT), AulaCSVHandler) as httpd:
        url = f"http://127.0.0.1:{PORT}/index.html"
        print(f"Servidor activo en: {url}")
        threading.Timer(0.8, lambda: webbrowser.open(url)).start()
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nServidor detenido.")
