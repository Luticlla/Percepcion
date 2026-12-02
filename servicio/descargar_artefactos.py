"""Build de Dockerfile.vercel (Vercel y Render): descarga artefactos_v1.zip de DATOS_URL, verifica el SHA-256 de data/fuentes.json
y lo descomprime (artefactos/facenet_ft_final.pt y galeria_final.npz; sus MD5 se verifican al arrancar)."""
import hashlib
import io
import json
import os
import urllib.request
import zipfile

paquete = next(p for p in json.load(open("data/fuentes.json"))["paquetes"] if p["archivo"] == "artefactos_v1.zip")
url = f"{os.environ['DATOS_URL'].rstrip('/')}/{paquete['archivo']}"
datos = urllib.request.urlopen(url, timeout=300).read()
real = hashlib.sha256(datos).hexdigest()
if real != paquete["sha256"]:
    raise SystemExit(f"SHA-256 de {url} no coincide con data/fuentes.json: {real}")
zipfile.ZipFile(io.BytesIO(datos)).extractall(".")
print("artefactos verificados:", sorted(os.listdir("artefactos")))
