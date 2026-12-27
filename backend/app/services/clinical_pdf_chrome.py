import io
import logging
import os
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlparse

import httpx
from fastapi import HTTPException
from PIL import Image
from pypdf import PdfReader, PdfWriter
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import KeepTogether, Paragraph, Spacer, Table, TableStyle

from app.services.config_service import load_settings as _default_load_settings
from app.services.config_service import obtener_o_cachear_logo_local

logger = logging.getLogger(__name__)

# In-memory short-TTL cache for remote signature image bytes
_SIGNATURE_CACHE: Dict[str, Tuple[float, bytes]] = {}
SIGNATURE_CACHE_TTL_SECONDS: float = 60.0

DEFAULT_LIENZO_CONFIG: Dict[str, Any] = {
    "titulo_documento": "ORDEN MÉDICA DE PROCEDIMIENTO",
    "nombre_institucion": "CENTRO VISIÓN",
    "subtitulo_institucion": "Especialidades Oftalmológicas y Cirugía de Alta Complejidad",
    "direccion": "Mitre 540, Ciudad de Mendoza, Mendoza",
    "telefono": "0800-222-4040",
    "email": "info@centrovision.com.ar",
    "sitio_web": "www.centrovision.com.ar",
    "color_primario": "#0369A1",
    "color_secundario": "#0284C7",
    "tamano_hoja": "media_a4_horizontal",
    "pie_pagina": "Documento médico oficial emitido electrónicamente por Centro Visión.",
    "mostrar_logo": True,
    "mostrar_firma": True,
    "mostrar_qr": True,
    "logo_url": "",
}


def parse_color_hex(hex_str: Any, default: str = "#0369A1") -> colors.HexColor:
    """Convierte un color hex en HexColor seguro de ReportLab."""
    raw = str(hex_str or "").strip()
    if not raw.startswith("#") or len(raw) not in (4, 7):
        raw = default
    try:
        return colors.HexColor(raw)
    except Exception:
        return colors.HexColor(default)


def xml_escape(text: Any) -> str:
    """Escapa texto para uso seguro dentro de Paragraph de ReportLab."""
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def formatear_dni(dni_raw: Any) -> str:
    """Formatea un DNI argentino agregando separadores de miles."""
    s = "".join(c for c in str(dni_raw or "") if c.isdigit())
    if not s:
        return str(dni_raw or "-").strip() or "-"
    try:
        return f"{int(s):,}".replace(",", ".")
    except Exception:
        return s


def load_lienzo_config(
    override: Optional[Dict[str, Any]] = None,
    settings_loader: Optional[Callable[[], Dict[str, Any]]] = None,
) -> Dict[str, Any]:
    """
    Carga la configuración del lienzo maestro (`lienzo_indicaciones`),
    resuelve `logo_url` desde `lienzo_indicaciones.logo_url` (con fallback a `clinica.logo_url`)
    y fuerza `mostrar_firma = True` independientemente de valores previos en DB u overrides.
    """
    loader = settings_loader or _default_load_settings
    settings: Dict[str, Any] = {}
    try:
        raw_settings = loader()
        if isinstance(raw_settings, dict):
            settings = raw_settings
    except Exception as exc:
        logger.warning(f"No se pudo cargar settings en clinical_pdf_chrome: {exc}")

    lienzo_db = settings.get("lienzo_indicaciones") or {}
    clinica_db = settings.get("clinica") or {}

    cfg = dict(DEFAULT_LIENZO_CONFIG)
    if isinstance(lienzo_db, dict):
        cfg.update(lienzo_db)
    if isinstance(override, dict):
        cfg.update(override)

    # Resolver logo_url: lienzo_indicaciones.logo_url -> clinica.logo_url
    lienzo_logo = str(cfg.get("logo_url") or "").strip()
    clinica_logo = str(clinica_db.get("logo_url") or "").strip()
    cfg["logo_url"] = lienzo_logo or clinica_logo or ""

    # Fallback de nombre de institución si quedó vacío
    if not str(cfg.get("nombre_institucion") or "").strip():
        cfg["nombre_institucion"] = (
            str(clinica_db.get("nombre") or "").strip()
            or DEFAULT_LIENZO_CONFIG["nombre_institucion"]
        )

    # Regla legal/funcional: la firma médica es obligatoria y no puede desactivarse
    cfg["mostrar_firma"] = True
    return cfg


def resolve_page_geometry(
    tamano_hoja: str = "media_a4_horizontal",
    target_mediabox: Optional[Tuple[float, float]] = None,
) -> Dict[str, Any]:
    """
    Calcula tamaño de página, márgenes, ancho útil y flag `is_compact`
    para `media_a4_horizontal`, `a4`, `letter` o un `target_mediabox` externo (p. ej. QBI2).
    """
    if target_mediabox and len(target_mediabox) == 2:
        w = float(target_mediabox[0])
        h = float(target_mediabox[1])
        page_size = (w, h)
        is_compact = h < 500
        margin_left = 22 if is_compact else 32
        margin_right = 22 if is_compact else 32
        margin_top = 48 if is_compact else 58
        margin_bottom = 32 if is_compact else 38
    else:
        t = str(tamano_hoja or "media_a4_horizontal").strip().lower()
        if "media" in t or "a5" in t or "horizontal" in t:
            # Media hoja A4 Horizontal: 21.0 cm x 14.85 cm
            page_size = (595.2756, 420.9449)
            margin_left = 22
            margin_right = 22
            margin_top = 48
            margin_bottom = 30
            is_compact = True
        elif "a4" in t:
            page_size = A4
            margin_left = 34
            margin_right = 34
            margin_top = 56
            margin_bottom = 36
            is_compact = False
        else:  # letter
            page_size = letter
            margin_left = 34
            margin_right = 34
            margin_top = 56
            margin_bottom = 36
            is_compact = False

    content_width = page_size[0] - (margin_left + margin_right)
    return {
        "page_size": page_size,
        "margin_left": margin_left,
        "margin_right": margin_right,
        "margin_top": margin_top,
        "margin_bottom": margin_bottom,
        "content_width": content_width,
        "is_compact": is_compact,
    }


def _is_signature_url_allowed(url: str) -> bool:
    """
    Valida que la URL remota de `firma_url` pertenezca a un origen permitido
    (host de SUPABASE_URL, bucket *.supabase.co/storage/v1/, o ALLOWED_SIGNATURE_ORIGINS).
    """
    try:
        parsed = urlparse(url)
    except Exception:
        return False

    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return False

    host = parsed.hostname.lower()
    path = parsed.path or ""

    # 1. Host exacto configurado en SUPABASE_URL
    supabase_url = (os.getenv("SUPABASE_URL") or "").strip()
    if supabase_url:
        try:
            sb_host = (urlparse(supabase_url).hostname or "").lower()
            if sb_host and host == sb_host:
                return True
        except Exception:
            pass

    # 2. Allowlist explícita adicional vía env var
    extra = (os.getenv("ALLOWED_SIGNATURE_ORIGINS") or "").strip()
    if extra:
        allowed_hosts = {
            h.strip().lower().split("://")[-1].split("/")[0].split(":")[0]
            for h in extra.split(",")
            if h.strip()
        }
        if host in allowed_hosts:
            return True

    # 3. Bucket público/firmado estándar de Supabase Storage
    if host.endswith(".supabase.co") and "/storage/v1/" in path:
        return True

    return False


def _validate_image_bytes(raw: bytes) -> bool:
    if not raw or len(raw) < 32:
        return False
    try:
        with Image.open(io.BytesIO(raw)) as img:
            img.verify()
        return True
    except Exception:
        return False


def fetch_signature_image_bytes(
    firma_url: Optional[str],
    strict: bool = False,
) -> Optional[bytes]:
    """
    Obtiene y valida bytes de imagen de firma médica.
    - Soporta rutas `/static/...` y archivos locales.
    - Para URLs remotas (`http`/`https`), aplica allowlist de origen y caché en memoria con TTL corto (60 s).
    - Si `strict=True` (emisión Track A) y el origen no está permitido o falla descarga/decodificación,
      lanza `HTTPException(status_code=502)`.
    """
    url = str(firma_url or "").strip()
    if not url:
        return None

    # Ruta estática local relativa
    if url.startswith("/static/"):
        try:
            from app.services.pdf_service import PDF_DIR
        except Exception:
            PDF_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static")
        static_rel = url.replace("/static/", "", 1)
        candidate = os.path.join(PDF_DIR, static_rel)
        if os.path.exists(candidate):
            try:
                with open(candidate, "rb") as f:
                    raw = f.read()
                if _validate_image_bytes(raw):
                    return raw
            except Exception as exc:
                logger.warning(f"No se pudo leer firma local {candidate}: {exc}")
        if strict:
            raise HTTPException(
                status_code=502,
                detail="No se pudo descargar o decodificar la imagen de firma médica.",
            )
        return None

    # Ruta local absoluta/relativa existente
    if os.path.exists(url) and os.path.isfile(url):
        try:
            with open(url, "rb") as f:
                raw = f.read()
            if _validate_image_bytes(raw):
                return raw
        except Exception as exc:
            logger.warning(f"No se pudo leer archivo de firma {url}: {exc}")
        if strict:
            raise HTTPException(
                status_code=502,
                detail="No se pudo descargar o decodificar la imagen de firma médica.",
            )
        return None

    # URL remota: allowlist anti-SSRF
    if url.startswith("http://") or url.startswith("https://"):
        if not _is_signature_url_allowed(url):
            logger.warning(f"Origen de firma_url rechazado por allowlist: {url}")
            if strict:
                raise HTTPException(
                    status_code=502,
                    detail="Origen de firma_url no permitido.",
                )
            return None

        now = time.time()
        cached = _SIGNATURE_CACHE.get(url)
        if cached and (now - cached[0]) < SIGNATURE_CACHE_TTL_SECONDS:
            return cached[1]

        try:
            with httpx.Client(timeout=8.0, follow_redirects=False) as client:
                resp = client.get(url)
            if resp.status_code != 200 or not _validate_image_bytes(resp.content):
                logger.warning(f"Firma médica inválida o HTTP {resp.status_code} desde {url}")
                if strict:
                    raise HTTPException(
                        status_code=502,
                        detail="No se pudo descargar o decodificar la imagen de firma médica.",
                    )
                return None
            _SIGNATURE_CACHE[url] = (now, resp.content)
            return resp.content
        except HTTPException:
            raise
        except Exception as exc:
            logger.warning(f"Error descargando firma médica desde {url}: {exc}")
            if strict:
                raise HTTPException(
                    status_code=502,
                    detail="No se pudo descargar o decodificar la imagen de firma médica.",
                )
            return None

    if strict:
        raise HTTPException(
            status_code=502,
            detail="No se pudo descargar o decodificar la imagen de firma médica.",
        )
    return None


def clear_signature_cache() -> None:
    """Limpia la caché en memoria de firmas médicas (útil en tests)."""
    _SIGNATURE_CACHE.clear()


class NumberedCanvas(rl_canvas.Canvas):
    """
    Canvas de doble pasada liviana para estampar `Página X de Y` en el pie.
    Cuando `show_page_numbers=False` (ej. portada combinada QBI2), omite la numeración.
    """

    def __init__(
        self,
        *args,
        show_page_numbers: bool = True,
        margin_right: float = 24.0,
        footer_y: float = 10.0,
        **kwargs,
    ):
        super().__init__(*args, **kwargs)
        self._saved_page_states: List[Dict[str, Any]] = []
        self._show_page_numbers = show_page_numbers
        self._margin_right = margin_right
        self._footer_y = footer_y

    def showPage(self):
        self._saved_page_states.append(dict(self.__dict__))
        self._startPage()

    def save(self):
        total_pages = len(self._saved_page_states)
        for state in self._saved_page_states:
            self.__dict__.update(state)
            if self._show_page_numbers and total_pages > 0:
                self._draw_page_number(total_pages)
            super().showPage()
        super().save()

    def _draw_page_number(self, total_pages: int):
        w, _h = self._pagesize
        self.saveState()
        self.setFont("Helvetica", 6.5)
        self.setFillColor(colors.HexColor("#64748B"))
        self.drawRightString(
            w - self._margin_right,
            self._footer_y,
            f"Página {self._pageNumber} de {total_pages}",
        )
        self.restoreState()


def draw_clinical_chrome(
    canvas_obj: rl_canvas.Canvas,
    doc_obj: Any,
    cfg: Dict[str, Any],
    meta: Optional[Dict[str, Any]] = None,
    es_borrador: bool = False,
) -> None:
    """
    Dibuja exclusivamente el marco visual compartido por página:
    encabezado institucional (logo/nombre, subtítulo, título), fecha y HC#,
    pie configurable y marca de agua diagonal cuando `es_borrador=True`.
    """
    m = meta or {}
    canvas_obj.saveState()
    w, h = doc_obj.pagesize
    ml = doc_obj.leftMargin
    mr = doc_obj.rightMargin
    is_compact = h < 500

    c_primario = parse_color_hex(cfg.get("color_primario"), "#0369A1")
    nombre_inst = str(cfg.get("nombre_institucion") or "CENTRO VISIÓN").strip()
    subtitulo_inst = str(cfg.get("subtitulo_institucion") or "").strip()
    titulo_doc = str(m.get("titulo_documento") or cfg.get("titulo_documento") or "DOCUMENTO CLÍNICO").strip()
    pie_pagina = str(m.get("pie_pagina") or cfg.get("pie_pagina") or "").strip()
    fecha_str = str(m.get("fecha") or "").strip()
    hc_num = str(m.get("hc_num") or "").strip()
    ref_geclisa = str(m.get("ref_geclisa") or "").strip()
    footer_extra = str(m.get("footer_extra") or "").strip()
    mostrar_logo = bool(cfg.get("mostrar_logo", True))

    # Encabezado superior
    y_top = h - (12 if is_compact else 18)
    logo_drawn = False
    if mostrar_logo:
        logo_url = str(cfg.get("logo_url") or "").strip()
        logo_path = obtener_o_cachear_logo_local(logo_url) if logo_url else None
        if logo_path and os.path.exists(logo_path):
            try:
                canvas_obj.drawImage(
                    logo_path,
                    ml,
                    y_top - 26,
                    width=110,
                    height=24,
                    preserveAspectRatio=True,
                    mask="auto",
                )
                logo_drawn = True
            except Exception as exc:
                logger.debug(f"No se pudo dibujar logo en cabecera PDF: {exc}")

    if not logo_drawn:
        canvas_obj.setFont("Helvetica-Bold", 11 if is_compact else 13)
        canvas_obj.setFillColor(c_primario)
        canvas_obj.drawString(ml, y_top - 13, nombre_inst)
        if subtitulo_inst:
            canvas_obj.setFont("Helvetica", 6.5 if is_compact else 7.5)
            canvas_obj.setFillColor(colors.HexColor("#64748B"))
            canvas_obj.drawString(ml, y_top - 23, subtitulo_inst[:75])

    # Derecha: título + fecha + HC
    canvas_obj.setFont("Helvetica-Bold", 8.5 if is_compact else 10)
    canvas_obj.setFillColor(c_primario)
    canvas_obj.drawRightString(w - mr, y_top - 10, titulo_doc[:52])

    meta_parts = []
    if fecha_str:
        meta_parts.append(f"Fecha: {fecha_str}")
    if hc_num:
        meta_parts.append(f"HC: {hc_num}")
    if ref_geclisa:
        meta_parts.append(f"Ref Geclisa: #{ref_geclisa}")
    if meta_parts:
        canvas_obj.setFont("Helvetica", 7.2 if is_compact else 8)
        canvas_obj.setFillColor(colors.HexColor("#334155"))
        canvas_obj.drawRightString(w - mr, y_top - 21, "  |  ".join(meta_parts))

    header_line_y = y_top - (29 if is_compact else 31)
    canvas_obj.setStrokeColor(c_primario)
    canvas_obj.setLineWidth(1.0)
    canvas_obj.line(ml, header_line_y, w - mr, header_line_y)

    # Pie de página
    foot_line_y = 22 if is_compact else 26
    canvas_obj.setStrokeColor(colors.HexColor("#CBD5E1"))
    canvas_obj.setLineWidth(0.5)
    canvas_obj.line(ml, foot_line_y, w - mr, foot_line_y)

    if pie_pagina:
        canvas_obj.setFont("Helvetica", 6.3 if is_compact else 6.5)
        canvas_obj.setFillColor(colors.HexColor("#64748B"))
        max_len = 105 if is_compact else 125
        foot_y = 11 if footer_extra else (10 if is_compact else 13)
        canvas_obj.drawString(ml, foot_y, pie_pagina[:max_len])
    if footer_extra:
        canvas_obj.setFont("Helvetica-Bold", 6.0 if is_compact else 6.3)
        canvas_obj.setFillColor(colors.HexColor("#475569"))
        canvas_obj.drawString(ml, 4 if is_compact else 6, footer_extra[:130])

    # Marca de agua diagonal para borradores
    if es_borrador:
        canvas_obj.saveState()
        canvas_obj.translate(w / 2.0, h / 2.0)
        canvas_obj.rotate(28)
        canvas_obj.setFillColor(colors.Color(0.75, 0.12, 0.12, alpha=0.14))
        canvas_obj.setFont("Helvetica-Bold", 24 if is_compact else 30)
        canvas_obj.drawCentredString(0, 0, "BORRADOR — PENDIENTE FIRMA MÉDICA")
        canvas_obj.restoreState()

    canvas_obj.restoreState()


def build_patient_card(
    paciente: Dict[str, Any],
    content_width: float,
    styles: Optional[Dict[str, Any]] = None,
) -> Tuple[Table, str]:
    """
    Construye la tarjeta unificada de datos filiatorios y cobertura del paciente.
    Devuelve `(table, hc_num)`.
    """
    p = paciente or {}
    pac_nombre = str(p.get("nombre_completo") or p.get("nombre") or "Paciente").strip()
    pac_dni = formatear_dni(p.get("dni"))
    hc_num = str(
        p.get("nro_hc")
        or (f"#{p['geclisa_ficha_id']}" if p.get("geclisa_ficha_id") else "—")
    )
    obra_social = str(p.get("obra_social") or "Particular").strip()
    plan_cob = str(p.get("plan_cobertura") or p.get("plan") or "—").strip()
    nro_afiliado = str(p.get("nro_afiliado") or "—").strip()

    s = styles or {}
    lbl_style = s.get("lbl") or ParagraphStyle(
        "ChromePacLbl",
        fontName="Helvetica-Bold",
        fontSize=7.5,
        leading=9.5,
        textColor=colors.HexColor("#16323F"),
    )
    val_style = s.get("val") or ParagraphStyle(
        "ChromePacVal",
        fontName="Helvetica",
        fontSize=7.8,
        leading=10,
        textColor=colors.HexColor("#16323F"),
    )

    tbl = Table(
        [
            [
                Paragraph(f"<b>Paciente:</b> {xml_escape(pac_nombre)}", lbl_style),
                Paragraph(f"<b>DNI:</b> {xml_escape(pac_dni)}", lbl_style),
                Paragraph(f"<b>Historia Clínica:</b> {xml_escape(hc_num)}", lbl_style),
            ],
            [
                Paragraph(f"<b>Obra Social:</b> {xml_escape(obra_social)}", val_style),
                Paragraph(f"<b>Plan:</b> {xml_escape(plan_cob)}", val_style),
                Paragraph(f"<b>Nro Afiliado:</b> {xml_escape(nro_afiliado)}", val_style),
            ],
        ],
        colWidths=[content_width * 0.44, content_width * 0.26, content_width * 0.30],
    )
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
                ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
                ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#E2E8F0")),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 3),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ]
        )
    )
    return tbl, hc_num


def build_signature_block(
    profesional: Optional[Dict[str, Any]],
    content_width: float,
    styles: Optional[Dict[str, Any]] = None,
    es_fallback_local: bool = False,
    es_borrador: bool = False,
    strict_signature: bool = False,
) -> KeepTogether:
    """
    Construye el bloque de firma médica (`KeepTogether`).
    - Suprime la imagen `firma_url` siempre que `es_fallback_local=True` o `es_borrador=True`.
    - En `es_fallback_local=True`, deja línea en blanco para firma hológrafa y sello en papel.
    - En emisión activa, obtiene la imagen vía `fetch_signature_image_bytes(strict=strict_signature)`.
    """
    from reportlab.platypus import Image as RLImage

    prof = profesional or {}
    prof_nombre = str(prof.get("nombre") or prof.get("nombre_apellido") or "").strip()
    prof_mat = str(prof.get("matricula") or "").strip()
    prof_esp = str(prof.get("especialidad") or "").strip()
    firma_url = str(prof.get("firma_url") or "").strip()

    s = styles or {}
    name_style = s.get("sig_name") or ParagraphStyle(
        "ChromeSigName",
        fontName="Helvetica-Bold",
        fontSize=8,
        leading=10,
        alignment=1,
        textColor=colors.HexColor("#0F172A"),
    )
    meta_style = s.get("sig_meta") or ParagraphStyle(
        "ChromeSigMeta",
        fontName="Helvetica",
        fontSize=6.8,
        leading=8.5,
        alignment=1,
        textColor=colors.HexColor("#475569"),
    )

    sig_visual: Any = Spacer(1, 36)
    if not es_fallback_local and not es_borrador and firma_url:
        sig_bytes = fetch_signature_image_bytes(firma_url, strict=strict_signature)
        if sig_bytes:
            try:
                rl_img = RLImage(io.BytesIO(sig_bytes), width=220, height=68, kind="proportional")
                rl_img.hAlign = "CENTER"
                sig_visual = rl_img
            except Exception as exc:
                logger.warning(f"No se pudo renderizar imagen de firma en ReportLab: {exc}")
                if strict_signature:
                    raise HTTPException(
                        status_code=502,
                        detail="No se pudo descargar o decodificar la imagen de firma médica.",
                    )

    lines_html = f"<b>{xml_escape(prof_nombre or 'Firma y Sello Médico')}</b>"
    sub_parts = []
    if prof_esp:
        sub_parts.append(xml_escape(prof_esp))
    if prof_mat:
        sub_parts.append(f"M.P. {xml_escape(prof_mat)}")

    caption_extra = ""
    if es_fallback_local:
        caption_extra = "Firma hológrafa y sello en papel"
    elif es_borrador:
        caption_extra = "BORRADOR — Pendiente firma médica"

    inner_rows: List[List[Any]] = [
        [sig_visual],
        [Paragraph(lines_html, name_style)],
    ]
    if sub_parts:
        inner_rows.append([Paragraph(" · ".join(sub_parts), meta_style)])
    if caption_extra:
        inner_rows.append([Paragraph(f"<i>{xml_escape(caption_extra)}</i>", meta_style)])

    sig_w = min(236.0, content_width * 0.48)
    sig_inner = Table(inner_rows, colWidths=[sig_w])
    sig_inner.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
                ("LINEABOVE", (0, 1), (0, 1), 0.7, colors.HexColor("#334155")),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                ("LEFTPADDING", (0, 0), (-1, -1), 4),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )

    outer = Table([["", sig_inner]], colWidths=[content_width - sig_w, sig_w])
    outer.setStyle(
        TableStyle(
            [
                ("LEFTPADDING", (0, 0), (-1, -1), 0),
                ("RIGHTPADDING", (0, 0), (-1, -1), 0),
                ("TOPPADDING", (0, 0), (-1, -1), 0),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
                ("VALIGN", (0, 0), (-1, -1), "BOTTOM"),
            ]
        )
    )
    return KeepTogether([Spacer(1, 2), outer])


def _make_qr_rl_image(url: str, size: float = 46.0) -> Optional[Any]:
    from reportlab.platypus import Image as RLImage

    try:
        import qrcode

        qr = qrcode.QRCode(version=1, box_size=4, border=1)
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        buf.seek(0)
        return RLImage(buf, width=size, height=size)
    except Exception as exc:
        logger.warning(f"No se pudo generar QR para {url}: {exc}")
        return None


def build_compliance_zone(
    links_electronicos: List[str],
    content_width: float,
    styles: Optional[Dict[str, Any]] = None,
) -> KeepTogether:
    """
    Construye la Zona de Cumplimiento Ley 27.553 (`KeepTogether`):
    QR verificable para el primer enlace y lista completa de enlaces clicables.
    """
    links = [str(u).strip() for u in (links_electronicos or []) if str(u or "").strip()]
    if not links:
        return KeepTogether([])

    title_style = ParagraphStyle(
        "ChromeCompTitle",
        fontName="Helvetica-Bold",
        fontSize=7.2,
        leading=9.2,
        textColor=colors.HexColor("#0F766E"),
    )
    link_style = ParagraphStyle(
        "ChromeCompLink",
        fontName="Helvetica",
        fontSize=6.4,
        leading=8.2,
        textColor=colors.HexColor("#1D4ED8"),
    )
    hint_style = ParagraphStyle(
        "ChromeCompHint",
        fontName="Helvetica",
        fontSize=6.2,
        leading=7.8,
        textColor=colors.HexColor("#64748B"),
    )

    qr_img = _make_qr_rl_image(links[0], size=38.0)
    lines = [Paragraph("<b>Prescripción Electrónica Verificable (Ley 27.553)</b>", title_style)]
    for idx, url in enumerate(links, start=1):
        prefix = f"Rx {idx}: " if len(links) > 1 else ""
        disp = url if len(url) <= 72 else url[:69] + "..."
        safe_href = xml_escape(url)
        lines.append(
            Paragraph(f'{xml_escape(prefix)}<link href="{safe_href}"><u>{xml_escape(disp)}</u></link>', link_style)
        )
    lines.append(Paragraph("Verifique autenticidad escaneando el QR o abriendo el enlace.", hint_style))

    if qr_img is not None:
        tbl = Table([[qr_img, lines]], colWidths=[46, content_width - 46])
    else:
        tbl = Table([[lines]], colWidths=[content_width])

    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F0FDFA")),
                ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#5EEAD4")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 2.5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
            ]
        )
    )
    return KeepTogether([Spacer(1, 2), tbl])


def build_contingency_banner(
    motivo: Optional[str],
    content_width: float,
    styles: Optional[Dict[str, Any]] = None,
    require_wet_signature: bool = True,
) -> KeepTogether:
    """
    Construye el banner de contingencia en papel (`KeepTogether`), preservando
    la subcadena literal `CONTINGENCIA LOCAL`.
    """
    title_txt = (
        "CONTINGENCIA LOCAL — REQUIERE FIRMA HOLÓGRAFA Y SELLO EN PAPEL (NO VÁLIDO DIGITAL)"
        if require_wet_signature
        else "EMISIÓN DE CONTINGENCIA LOCAL — SIN VALIDEZ ELECTRÓNICA LEY 27.553"
    )
    motivo_clean = str(motivo or "No pudo validarse electrónicamente en QBI2.").strip()
    if len(motivo_clean) > 140:
        motivo_clean = motivo_clean[:137] + "..."

    title_style = ParagraphStyle(
        "ChromeContTitle",
        fontName="Helvetica-Bold",
        fontSize=7.0,
        leading=9.0,
        textColor=colors.HexColor("#991B1B"),
    )
    body_style = ParagraphStyle(
        "ChromeContBody",
        fontName="Helvetica",
        fontSize=6.4,
        leading=8.2,
        textColor=colors.HexColor("#7F1D1D"),
    )

    tbl = Table(
        [[[Paragraph(xml_escape(title_txt), title_style), Paragraph(xml_escape(motivo_clean), body_style)]]],
        colWidths=[content_width],
    )
    tbl.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#FEF2F2")),
                ("BOX", (0, 0), (-1, -1), 0.8, colors.HexColor("#DC2626")),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return KeepTogether([Spacer(1, 4), tbl])


def inspect_pdf_mediabox(pdf_bytes: Optional[bytes]) -> Optional[Tuple[float, float]]:
    """Lee el `(width, height)` en puntos de la primera página de un PDF."""
    if not pdf_bytes:
        return None
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
        if not reader.pages:
            return None
        mb = reader.pages[0].mediabox
        return (float(mb.width), float(mb.height))
    except Exception as exc:
        logger.warning(f"No se pudo inspeccionar mediabox del PDF: {exc}")
        return None


def merge_pdfs_bytes(parts: List[bytes]) -> bytes:
    """Concatena en memoria una lista de PDFs usando `pypdf.PdfWriter`."""
    writer = PdfWriter()
    for part in parts:
        if not part:
            continue
        reader = PdfReader(io.BytesIO(part))
        for page in reader.pages:
            writer.add_page(page)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
