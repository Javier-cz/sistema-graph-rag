
import ipaddress
import socket
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup


# ============================================================
# CONFIGURACIÓN
# ============================================================

TIMEOUT_SEGUNDOS = 30
MAX_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_REDIRECCIONES = 5

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

CODIGOS_REDIRECCION = {301, 302, 303, 307, 308}


# ============================================================
# VALIDACIÓN DE URL PÚBLICA
# ============================================================

def validar_url_publica(url: str) -> str:
    if not isinstance(url, str) or not url.strip():
        raise ValueError("La URL no puede estar vacía.")

    url = url.strip()

    if any(ord(c) < 32 for c in url):
        raise ValueError("La URL contiene caracteres no permitidos.")

    try:
        partes = urlparse(url)

        if partes.scheme.lower() not in {"http", "https"}:
            raise ValueError("Solo se permiten URL HTTP y HTTPS.")

        if not partes.hostname:
            raise ValueError("La URL no contiene un dominio válido.")

        if partes.username is not None or partes.password is not None:
            raise ValueError("No se permiten credenciales en la URL.")

        puerto = partes.port

        if puerto is not None and puerto not in {80, 443}:
            raise ValueError("El puerto de la URL no está permitido.")

        host = partes.hostname.rstrip(".").lower()

        if (
            host == "localhost"
            or host.endswith(".localhost")
            or host.endswith(".local")
        ):
            raise ValueError("No se permiten dominios locales.")

        try:
            resultados_dns = socket.getaddrinfo(
                host,
                puerto or (443 if partes.scheme.lower() == "https" else 80),
                type=socket.SOCK_STREAM,
            )
        except socket.gaierror as error:
            raise ValueError(
                f"No se pudo resolver el dominio: {host}"
            ) from error

        if not resultados_dns:
            raise ValueError("El dominio no tiene IP válidas.")

        for resultado in resultados_dns:
            direccion = resultado[4][0].split("%")[0]
            ip = ipaddress.ip_address(direccion)

            if not ip.is_global:
                raise ValueError(
                    "La URL apunta a una dirección IP no pública."
                )

        return url

    except ValueError:
        raise
    except Exception as error:
        raise ValueError(f"URL no válida: {error}") from error


# ============================================================
# DESCARGA CONTROLADA
# ============================================================

def descargar_html(url: str) -> tuple[str, str]:
    url_actual = validar_url_publica(url)

    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.5",
    }

    with requests.Session() as sesion:
        for intento in range(MAX_REDIRECCIONES + 1):

            with sesion.get(
                url_actual,
                headers=headers,
                timeout=TIMEOUT_SEGUNDOS,
                allow_redirects=False,
                stream=True,
            ) as respuesta:

                if respuesta.status_code in CODIGOS_REDIRECCION:
                    if intento >= MAX_REDIRECCIONES:
                        raise ValueError(
                            "La página superó el límite de redirecciones."
                        )

                    destino = respuesta.headers.get("Location")

                    if not destino:
                        raise ValueError(
                            "La redirección no contiene un destino."
                        )

                    url_actual = validar_url_publica(
                        urljoin(url_actual, destino)
                    )
                    continue

                respuesta.raise_for_status()

                tipo = respuesta.headers.get(
                    "Content-Type", ""
                ).lower()

                if (
                    tipo
                    and "html" not in tipo
                    and "text/plain" not in tipo
                ):
                    raise ValueError(
                        "La URL no devuelve HTML ni texto plano."
                    )

                longitud = respuesta.headers.get("Content-Length")

                if longitud:
                    try:
                        if int(longitud) > MAX_BYTES:
                            raise ValueError(
                                "La página supera el límite de 5 MB."
                            )
                    except ValueError as error:
                        if "límite de 5 MB" in str(error):
                            raise

                contenido = bytearray()

                for bloque in respuesta.iter_content(
                    chunk_size=65536
                ):
                    if not bloque:
                        continue

                    contenido.extend(bloque)

                    if len(contenido) > MAX_BYTES:
                        raise ValueError(
                            "La página supera el límite de 5 MB."
                        )

                codificacion = respuesta.encoding or "utf-8"

                html = bytes(contenido).decode(
                    codificacion,
                    errors="replace",
                )

                return html, url_actual

    raise ValueError("No se pudo descargar la página.")


# ============================================================
# EXTRACCIÓN DE TEXTO
# ============================================================

def extraer_url(url: str) -> str:
    
    html, url_final = descargar_html(url)

    print(f"\n=== DIAGNÓSTICO DE EXTRACCIÓN URL ===", flush=True)
    print(f"URL solicitada: {url}", flush=True)
    print(f"URL final: {url_final}", flush=True)
    print(f"HTML descargado: {len(html)} caracteres", flush=True)

    soup = BeautifulSoup(html, "html.parser")

    for elemento in soup.find_all([
        "script",
        "style",
        "nav",
        "footer",
        "header",
        "noscript",
        "svg",
        "iframe",
        "form",
        "button",
    ]):
        elemento.decompose()

    for elemento in list(soup.find_all(True)):
        if elemento.parent is None or elemento.attrs is None:
            continue

        estilo = str(elemento.get("style") or "").replace(
            " ", ""
        ).lower()
        aria_hidden = str(
            elemento.get("aria-hidden") or ""
        ).lower()

        if (
            "display:none" in estilo
            or "visibility:hidden" in estilo
            or aria_hidden == "true"
        ):
            elemento.decompose()

    contenido_principal = (
        soup.find("main")
        or soup.find("article")
        or soup.body
        or soup
    )

    texto = contenido_principal.get_text(separator="\n")

    lineas = []
    lineas_vistas = set()

    for linea in texto.splitlines():
        linea = " ".join(linea.split())

        if not linea:
            continue

        clave = linea.casefold()

        if clave in lineas_vistas:
            continue

        lineas_vistas.add(clave)
        lineas.append(linea)

    texto_final = "\n".join(lineas).strip()

    print(f"Texto extraído: {len(texto_final)} caracteres", flush=True)
    print(f"Vista previa del texto: {texto_final[:2500]}", flush=True)
    print("=== FIN DEL DIAGNÓSTICO ===\n", flush=True)

    return texto_final


