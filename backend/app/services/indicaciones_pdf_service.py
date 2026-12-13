import os
import re
import uuid
import io
import logging
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple

from reportlab.lib.pagesizes import letter, A4
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle,
    KeepTogether, Image as RLImage, HRFlowable, PageBreak
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib import colors

from app.services.config_service import load_settings, obtener_o_cachear_logo_local, obtener_o_cachear_firma_local

logger = logging.getLogger("indicaciones_pdf_service")

STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "static")
os.makedirs(STATIC_DIR, exist_ok=True)


def parse_color_hex(hex_str: str, default: str = "#0369A1") -> colors.HexColor:
    try:
        if hex_str and hex_str.startswith("#") and len(hex_str) in [4, 7]:
            return colors.HexColor(hex_str)
        return colors.HexColor(default)
    except Exception:
        return colors.HexColor(default)


def formatear_dni(dni_raw: Any) -> str:
    """
    Formatea el DNI limpiando ceros residuales a la izquierda o separando por miles.
    Ej: '033516799' -> '33.516.799'
    """
    if not dni_raw:
        return "-"
    dni_str = str(dni_raw).strip()
    if not dni_str or dni_str == "-":
        return "-"
    if "." in dni_str:
        return dni_str
    if dni_str.isdigit():
        dni_num = int(dni_str)
        if dni_num > 1000000:
            return f"{dni_num:,}".replace(",", ".")
        return str(dni_num)
    return dni_str


from app.services.markdown_utils import (
    build_indicaciones_vars_dict,
    render_texto_variables,
    parse_markdown_to_pdf_flowables,
)


def _split_cuerpo_ordenes_si_multiples(raw_cuerpo: str, tipo_documento: Optional[str] = None) -> List[str]:
    """
    Si un texto contiene múltiples pedidos médicos (p.ej. separados por `---` en una orden_medica
    o múltiples bloques `Solicito:`), los divide en formularios independientes.
    """
    txt = str(raw_cuerpo or "").strip()
    if not txt:
        return []

    solicito_matches = re.findall(r"(?im)^\s*solicito\s*:", txt)
    es_orden = str(tipo_documento or "").strip().lower() == "orden_medica"

    if re.search(r"\n\s*---+\s*\n", txt) and (es_orden or len(solicito_matches) >= 2):
        partes = [p.strip() for p in re.split(r"\n\s*---+\s*\n", txt) if p and p.strip()]
        if len(partes) > 1:
            return partes

    if len(solicito_matches) >= 2:
        partes = [p.strip() for p in re.split(r"(?im)(?=^\s*solicito\s*:)", txt) if p and p.strip()]
        if len(partes) > 1:
            return partes

    return [txt]


def generar_pdf_indicacion_medica(
    datos_emision: Dict[str, Any],
    config_diseno: Optional[Dict[str, Any]] = None,
    guardar_en_disco: bool = True,
    filename_override: Optional[str] = None,
    es_fallback_local: bool = False
) -> Dict[str, Any]:
    """
    Genera el PDF oficial de Indicaciones Médicas Quirúrgicas u Órdenes Médicas.
    Si la práctica médica tiene más de una indicación asociada (1 a N), cada indicación
    se imprime en una hoja independiente con sus datos de paciente completos y firma.
    """
    # 1. Configuración del Lienzo Maestro
    cfg = dict(config_diseno or {})
    if not cfg:
        try:
            cfg = load_settings().get("lienzo_indicaciones") or {}
        except Exception as e:
            logger.warning(f"No se pudo cargar lienzo_indicaciones: {e}")
            cfg = {}

    color_primario_hex = cfg.get("color_primario", "#0369A1")
    color_secundario_hex = cfg.get("color_secundario", "#0284C7")
    
    c_primario = parse_color_hex(color_primario_hex, "#0369A1")
    c_secundario = parse_color_hex(color_secundario_hex, "#0284C7")
    c_fondo_card = colors.HexColor("#F8FAFC")
    c_borde_card = colors.HexColor("#E2E8F0")
    c_alerta_fondo = colors.HexColor("#FEF2F2")
    c_alerta_borde = colors.HexColor("#FCA5A5")
    c_alerta_texto = colors.HexColor("#991B1B")

    mostrar_logo = cfg.get("mostrar_logo", True)
    mostrar_firma = cfg.get("mostrar_firma", True)

    nombre_institucion = cfg.get("nombre_institucion") or "CENTRO VISIÓN"
    subtitulo_institucion = cfg.get("subtitulo_institucion") or "Especialidades Oftalmológicas y Cirugía de Alta Complejidad"
    if es_fallback_local:
        pie_pagina_custom = "Registro interno sin validación electrónica (Ley 27.553)"
    else:
        pie_pagina_custom = cfg.get("pie_pagina") or f"Documento médico oficial emitido electrónicamente por {nombre_institucion}."

    # Datos clínicos y demográficos del paciente
    emision_id = str(datos_emision.get("id") or uuid.uuid4())
    paciente_nombre = str(datos_emision.get("paciente_nombre") or "Paciente").strip()
    paciente_dni = formatear_dni(datos_emision.get("paciente_dni"))
    paciente_os = str(datos_emision.get("paciente_obra_social") or datos_emision.get("paciente_cobertura") or "-").strip()
    paciente_plan = str(datos_emision.get("paciente_plan") or datos_emision.get("paciente_plan_cobertura") or "").strip()
    if paciente_plan and paciente_plan != "-" and paciente_plan.lower() not in paciente_os.lower():
        paciente_cobertura_display = f"{paciente_os} (Plan: {paciente_plan})"
    else:
        paciente_cobertura_display = paciente_os
    paciente_afiliado = str(datos_emision.get("paciente_afiliado") or datos_emision.get("paciente_nro_afiliado") or "-").strip()
    paciente_domicilio = str(datos_emision.get("paciente_domicilio") or datos_emision.get("paciente_direccion") or "-").strip()
    practica_nombre = str(datos_emision.get("practica_nombre") or datos_emision.get("practica") or "Cirugía Oftalmológica").strip()
    ojo_intervenido = str(datos_emision.get("ojo_intervenido") or datos_emision.get("ojo") or "").strip()

    medico_id = datos_emision.get("medico_id") or datos_emision.get("medico_cirujano_id")
    medico_nombre = datos_emision.get("medico_nombre") or datos_emision.get("medico_cirujano_nombre") or "Médico Cirujano"
    medico_matricula = datos_emision.get("medico_matricula") or datos_emision.get("medico_cirujano_matricula") or ""
    firma_url = datos_emision.get("firma_url") or datos_emision.get("medico_firma_url") or cfg.get("firma_url")
    medico_especialidad = datos_emision.get("medico_especialidad") or "Especialista en Oftalmología"

    # Auto-resolución dinámica con el catálogo de prestadores si falta matrícula o firma
    if (not medico_matricula or str(medico_matricula).strip() in ("", "-", "None") or not firma_url) and (medico_id or medico_nombre):
        try:
            from app.db import obtener_prestador_por_cirujano
            prest_info = obtener_prestador_por_cirujano(medico_id, medico_nombre)
            if prest_info:
                if not medico_matricula or str(medico_matricula).strip() in ("", "-", "None"):
                    medico_matricula = prest_info.get("matricula") or ""
                if not firma_url:
                    firma_url = prest_info.get("firma_url")
                if not datos_emision.get("medico_especialidad") and prest_info.get("especialidad"):
                    medico_especialidad = prest_info["especialidad"]
        except Exception as e_p:
            logger.warning(f"Aviso resolviendo prestador en indicaciones_pdf_service: {e_p}")

    firma_local_path = obtener_o_cachear_firma_local(firma_url) if mostrar_firma else None
    raw_fecha = datos_emision.get("fecha")
    if raw_fecha and "-" in str(raw_fecha):
        p_f = str(raw_fecha).split("T")[0].split("-")
        if len(p_f) == 3 and len(p_f[0]) == 4:
            fecha_emision = f"{p_f[2]}/{p_f[1]}/{p_f[0]}"
        else:
            fecha_emision = str(raw_fecha)
    else:
        fecha_emision = str(raw_fecha) if raw_fecha else datetime.now().strftime("%d/%m/%Y")
    hora_emision = datos_emision.get("hora") or datetime.now().strftime("%H:%M")
    geclisa_im_id = datos_emision.get("geclisa_im_id")

    # Tamaño de página y dimensiones según el lienzo
    tamano_hoja = str(cfg.get("tamano_hoja", "media_a4_horizontal")).lower()
    if "media" in tamano_hoja or "a5" in tamano_hoja or "horizontal" in tamano_hoja:
        # Media hoja A4 Horizontal: 21.0 cm x 14.85 cm
        page_size = (595.2756, 420.9449)
        margin_left = 24
        margin_right = 24
        margin_top = 12
        margin_bottom = 26  # Espacio reservado para pie de página fijo
        is_compact = True
    elif "a4" in tamano_hoja:
        page_size = A4
        margin_left = 34
        margin_right = 34
        margin_top = 24
        margin_bottom = 36  # Espacio reservado para pie de página fijo
        is_compact = False
    else:  # letter
        page_size = letter
        margin_left = 34
        margin_right = 34
        margin_top = 24
        margin_bottom = 36  # Espacio reservado para pie de página fijo
        is_compact = False

    content_width = page_size[0] - (margin_left + margin_right)

    # Estilos tipográficos
    styles = getSampleStyleSheet()
    
    title_style = ParagraphStyle(
        'DocTitle',
        parent=styles['Heading1'],
        fontName='Helvetica-Bold',
        fontSize=12 if is_compact else 14,
        leading=15 if is_compact else 17,
        textColor=c_primario,
        spaceAfter=2
    )

    subtitle_style = ParagraphStyle(
        'DocSubtitle',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=7.5 if is_compact else 8.5,
        leading=10 if is_compact else 11,
        textColor=colors.HexColor("#64748B")
    )

    section_heading = ParagraphStyle(
        'SectionHeading',
        parent=styles['Heading2'],
        fontName='Helvetica-Bold',
        fontSize=9 if is_compact else 10,
        leading=12 if is_compact else 13,
        textColor=c_primario,
        spaceBefore=6 if is_compact else 10,
        spaceAfter=3 if is_compact else 4
    )

    body_style = ParagraphStyle(
        'DocBody',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8.5 if is_compact else 9,
        leading=11.5 if is_compact else 13,
        textColor=colors.HexColor("#1E293B")
    )

    body_bold = ParagraphStyle(
        'DocBodyBold',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=8.5 if is_compact else 9,
        leading=11.5 if is_compact else 13,
        textColor=colors.HexColor("#1E293B")
    )

    # Estilo dedicado para el cuerpo clínico incrustado con interlineado más amplio y cómodo
    cuerpo_style = ParagraphStyle(
        'DocCuerpoClinico',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=9.5 if is_compact else 10.5,
        leading=15.0 if is_compact else 16.5,
        textColor=colors.HexColor("#1E293B")
    )

    cuerpo_bold = ParagraphStyle(
        'DocCuerpoClinicoBold',
        parent=styles['Normal'],
        fontName='Helvetica-Bold',
        fontSize=9.5 if is_compact else 10.5,
        leading=15.0 if is_compact else 16.5,
        textColor=colors.HexColor("#0F172A")
    )

    alerta_style = ParagraphStyle(
        'AlertaText',
        parent=styles['Normal'],
        fontName='Helvetica',
        fontSize=8 if is_compact else 8.5,
        leading=10.5 if is_compact else 12,
        textColor=c_alerta_texto
    )

    # Resolver lista de páginas / indicaciones (Multi-página para 1 a N)
    modulos_raw = datos_emision.get("modulos")
    lista_indicaciones = []

    geclisa_im_ids_raw = datos_emision.get("geclisa_im_ids") or []
    geclisa_im_ids_list = [x for x in geclisa_im_ids_raw if x is not None]

    if isinstance(modulos_raw, list) and len(modulos_raw) > 0:
        for idx, m in enumerate(modulos_raw):
            if m.get("activo", True) is False:
                continue
            txt = m.get("cuerpo_indicaciones") or m.get("texto_indicaciones") or ""
            meds = m.get("medicamentos") or []
            cuid = m.get("cuidados_generales") or ""
            alar = m.get("pautas_alarma") or ""
            if txt.strip() or meds or cuid.strip() or alar.strip():
                mod_geclisa_id = m.get("geclisa_im_id")
                if not mod_geclisa_id and idx < len(geclisa_im_ids_list):
                    mod_geclisa_id = geclisa_im_ids_list[idx]
                lista_indicaciones.append({
                    "titulo": m.get("titulo") or "INDICACIÓN MÉDICA",
                    "cuerpo": txt,
                    "medicamentos": meds,
                    "cuidados": cuid,
                    "alarmas": alar,
                    "geclisa_im_id": mod_geclisa_id
                })
    
    # Si no se pasó lista de módulos estructurados, detectar si hay múltiples órdenes médicas (--- o múltiples Solicito:)
    if not lista_indicaciones:
        raw_cuerpo = datos_emision.get("cuerpo_indicaciones") or datos_emision.get("texto_indicaciones") or ""
        bloques_cuerpo = _split_cuerpo_ordenes_si_multiples(raw_cuerpo, datos_emision.get("tipo_documento"))
        if not bloques_cuerpo:
            bloques_cuerpo = [raw_cuerpo]
        for idx, bloque in enumerate(bloques_cuerpo):
            item_im_id = (
                geclisa_im_ids_list[idx]
                if idx < len(geclisa_im_ids_list)
                else (geclisa_im_id if idx == 0 else None)
            )
            lista_indicaciones.append({
                "titulo": "INDICACIÓN MÉDICA",
                "cuerpo": bloque,
                "medicamentos": (datos_emision.get("medicamentos") or []) if idx == 0 else [],
                "cuidados": (datos_emision.get("cuidados_generales") or "") if idx == 0 else "",
                "alarmas": (datos_emision.get("pautas_alarma") or "") if idx == 0 else "",
                "geclisa_im_id": item_im_id
            })

    # Diccionario canonico de reemplazo de variables
    vars_dict = build_indicaciones_vars_dict({
        "paciente_nombre": paciente_nombre,
        "paciente_dni": paciente_dni,
        "paciente_obra_social": paciente_os,
        "paciente_plan": paciente_plan,
        "paciente_afiliado": paciente_afiliado,
        "paciente_domicilio": paciente_domicilio,
        "medico_nombre": medico_nombre,
        "medico_matricula": medico_matricula,
        "medico_especialidad": medico_especialidad,
        "practica_nombre": practica_nombre,
        "ojo_intervenido": ojo_intervenido,
        "fecha": fecha_emision,
        "hora": hora_emision,
    })

    # Iniciar construcción del documento ReportLab
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=page_size,
        leftMargin=margin_left,
        rightMargin=margin_right,
        topMargin=margin_top,
        bottomMargin=margin_bottom
    )

    story = []
    logo_path = obtener_o_cachear_logo_local(cfg.get("logo_url")) if mostrar_logo else None

    # Función auxiliar para renderizar una página completa de indicación médica
    def render_pagina_indicacion(item_ind: Dict[str, Any], es_ultima: bool, page_idx: int = 1):
        cuerpo_txt = render_texto_variables(item_ind["cuerpo"], vars_dict)
        cuid_txt = render_texto_variables(item_ind["cuidados"], vars_dict)
        alar_txt = render_texto_variables(item_ind["alarmas"], vars_dict)
        meds_list = item_ind["medicamentos"]

        tiene_meds = isinstance(meds_list, list) and len(meds_list) > 0
        tiene_cuidados = bool(cuid_txt.strip())
        tiene_alarmas = bool(alar_txt.strip())
        lineas_cuerpo = len([l for l in cuerpo_txt.split('\n') if l.strip()])

        # Detección de alta densidad en media hoja para garantizar 1 sola hoja sin desborde
        es_alta_densidad = is_compact and (tiene_alarmas or tiene_cuidados or tiene_meds or lineas_cuerpo > 4)

        p_cuerpo_style = ParagraphStyle(
            f'DocCuerpo_{page_idx}',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=8.5 if es_alta_densidad else (9.5 if is_compact else 10.5),
            leading=12.2 if es_alta_densidad else (14.5 if is_compact else 16.5),
            textColor=colors.HexColor("#1E293B")
        )
        p_cuerpo_bold = ParagraphStyle(
            f'DocCuerpoBold_{page_idx}',
            parent=styles['Normal'],
            fontName='Helvetica-Bold',
            fontSize=8.5 if es_alta_densidad else (9.5 if is_compact else 10.5),
            leading=12.2 if es_alta_densidad else (14.5 if is_compact else 16.5),
            textColor=colors.HexColor("#0F172A")
        )
        p_section_heading = ParagraphStyle(
            f'SectionHeading_{page_idx}',
            parent=styles['Heading2'],
            fontName='Helvetica-Bold',
            fontSize=8.0 if es_alta_densidad else (9.0 if is_compact else 10.0),
            leading=10.5 if es_alta_densidad else (12.0 if is_compact else 13.0),
            textColor=c_primario,
            spaceBefore=3 if es_alta_densidad else (5 if is_compact else 8),
            spaceAfter=2 if es_alta_densidad else (3 if is_compact else 4)
        )
        p_alerta_style = ParagraphStyle(
            f'AlertaText_{page_idx}',
            parent=styles['Normal'],
            fontName='Helvetica',
            fontSize=7.2 if es_alta_densidad else (8.0 if is_compact else 8.5),
            leading=9.2 if es_alta_densidad else (10.5 if is_compact else 12.0),
            textColor=c_alerta_texto
        )

        # Diccionarios de estilos Markdown escalados segun densidad de hoja
        md_styles = {
            "h1": ParagraphStyle(
                f'MdH1_{page_idx}',
                parent=styles['Heading1'],
                fontName='Helvetica-Bold',
                fontSize=10.5 if es_alta_densidad else (11.5 if is_compact else 13.0),
                leading=13.5 if es_alta_densidad else (15.0 if is_compact else 17.0),
                textColor=c_primario,
            ),
            "h2": ParagraphStyle(
                f'MdH2_{page_idx}',
                parent=styles['Heading2'],
                fontName='Helvetica-Bold',
                fontSize=9.5 if es_alta_densidad else (10.5 if is_compact else 11.5),
                leading=12.5 if es_alta_densidad else (14.0 if is_compact else 15.5),
                textColor=c_primario,
            ),
            "h3": ParagraphStyle(
                f'MdH3_{page_idx}',
                parent=styles['Heading3'],
                fontName='Helvetica-Bold',
                fontSize=8.8 if es_alta_densidad else (9.8 if is_compact else 10.8),
                leading=12.0 if es_alta_densidad else (13.5 if is_compact else 15.0),
                textColor=colors.HexColor("#0F172A"),
            ),
            "cuerpo": p_cuerpo_style,
            "bullet": ParagraphStyle(
                f'MdBullet_{page_idx}',
                parent=p_cuerpo_style,
                leftIndent=10,
                firstLineIndent=-8,
            ),
            "quote": ParagraphStyle(
                f'MdQuote_{page_idx}',
                parent=p_cuerpo_style,
                fontName='Helvetica-Oblique',
                textColor=colors.HexColor("#92400E"),
            ),
        }
        md_alerta_styles = {
            "cuerpo": p_alerta_style,
            "h1": ParagraphStyle(f'MdAlH1_{page_idx}', parent=p_alerta_style, fontName='Helvetica-Bold'),
            "h2": ParagraphStyle(f'MdAlH2_{page_idx}', parent=p_alerta_style, fontName='Helvetica-Bold'),
            "h3": ParagraphStyle(f'MdAlH3_{page_idx}', parent=p_alerta_style, fontName='Helvetica-Bold'),
            "bullet": ParagraphStyle(f'MdAlBul_{page_idx}', parent=p_alerta_style, leftIndent=8, firstLineIndent=-6),
            "quote": ParagraphStyle(f'MdAlQt_{page_idx}', parent=p_alerta_style, fontName='Helvetica-Bold'),
        }

        raw_lower = cuerpo_txt.lower()
        es_orden = "solicito:" in raw_lower or "solicito " in raw_lower or "pedido" in raw_lower
        titulo_doc = (
            item_ind.get("titulo_documento")
            or datos_emision.get("titulo_documento")
            or (item_ind.get("titulo") if item_ind.get("titulo") and item_ind.get("titulo") != "INDICACIÓN MÉDICA" else None)
            or cfg.get("titulo_documento")
            or ("ORDEN MÉDICA DE PROCEDIMIENTO" if es_orden else "INDICACIONES MÉDICAS")
        )

        # 1. ENCABEZADO INSTITUCIONAL
        col_w_header = [110 if is_compact else 130, content_width - (110 if is_compact else 130)]
        item_geclisa_id = item_ind.get("geclisa_im_id") or geclisa_im_id
        header_right = [
            Paragraph(titulo_doc, title_style),
            Paragraph(f"<b>{nombre_institucion}</b> • {subtitulo_institucion}", subtitle_style),
            Paragraph(f"Fecha: {fecha_emision} • Hora: {hora_emision} hs" + (f" • Ref Geclisa: #{item_geclisa_id}" if item_geclisa_id else ""), subtitle_style)
        ]

        header_left = []
        if logo_path and os.path.exists(logo_path):
            try:
                img_w = 95 if is_compact else 115
                img_h = 30 if is_compact else 40
                header_left.append(RLImage(logo_path, width=img_w, height=img_h))
            except Exception:
                header_left.append(Paragraph(f"<b>{nombre_institucion}</b>", title_style))
        else:
            header_left.append(Paragraph(f"<b>{nombre_institucion}</b>", title_style))

        header_table = Table([[header_left, header_right]], colWidths=col_w_header)
        header_table.setStyle(TableStyle([
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('BOTTOMPADDING', (0,0), (-1,-1), 1 if is_compact else 4),
        ]))
        story.append(header_table)
        story.append(HRFlowable(width="100%", thickness=1.0, color=c_primario, spaceBefore=2 if is_compact else 4, spaceAfter=4 if is_compact else 8))

        # 2. TARJETA OFICIAL DEL PACIENTE (Ficha demográfica completa)
        col_w_card = [65, (content_width - 140) / 2, 75, (content_width - 140) / 2]
        card_data = [
            [
                Paragraph("<b>Paciente:</b>", body_style),
                Paragraph(paciente_nombre, body_bold),
                Paragraph("<b>DNI:</b>", body_style),
                Paragraph(paciente_dni, body_bold),
            ],
            [
                Paragraph("<b>Cobertura:</b>", body_style),
                Paragraph(paciente_cobertura_display, body_style),
                Paragraph("<b>N° Afiliado:</b>", body_style),
                Paragraph(paciente_afiliado, body_style),
            ],
            [
                Paragraph("<b>Domicilio:</b>", body_style),
                Paragraph(paciente_domicilio, body_style),
                Paragraph("", body_style),
                Paragraph("", body_style),
            ]
        ]
        card_table = Table(card_data, colWidths=col_w_card)
        card_table.setStyle(TableStyle([
            ('SPAN', (1, 2), (3, 2)),
            ('BACKGROUND', (0,0), (-1,-1), c_fondo_card),
            ('BOX', (0,0), (-1,-1), 0.75, c_borde_card),
            ('INNERGRID', (0,0), (-1,-1), 0.5, c_borde_card),
            ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
            ('TOPPADDING', (0,0), (-1,-1), 1.5 if is_compact else 4),
            ('BOTTOMPADDING', (0,0), (-1,-1), 1.5 if is_compact else 4),
            ('LEFTPADDING', (0,0), (-1,-1), 4),
            ('RIGHTPADDING', (0,0), (-1,-1), 4),
        ]))
        story.append(card_table)
        story.append(Spacer(1, 3 if es_alta_densidad else (5 if is_compact else 8)))

        # 3. TEXTO DEL CUERPO DE LA INDICACIÓN / SOLICITUD (Markdown + Variables)
        if cuerpo_txt.strip():
            cuerpo_flowables = parse_markdown_to_pdf_flowables(
                item_ind["cuerpo"],
                md_styles,
                content_width=content_width,
                vars_dict=vars_dict,
            )
            story.extend(cuerpo_flowables)
            story.append(Spacer(1, 3 if es_alta_densidad else (5 if is_compact else 8)))

        # 4. ESQUEMA DE MEDICACIÓN Y COLIRIOS (SOLO SI TIENE FÁRMACOS)
        if isinstance(meds_list, list) and len(meds_list) > 0:
            story.append(Paragraph("ESQUEMA DE MEDICACIÓN Y COLIRIOS OFTALMOLÓGICOS", p_section_heading))
            headers_med = [
                Paragraph("<b>Medicamento / Principio Activo</b>", ParagraphStyle(f'HM1_{page_idx}', parent=body_bold, textColor=colors.white)),
                Paragraph("<b>Dosis</b>", ParagraphStyle(f'HM2_{page_idx}', parent=body_bold, textColor=colors.white)),
                Paragraph("<b>Frecuencia</b>", ParagraphStyle(f'HM3_{page_idx}', parent=body_bold, textColor=colors.white)),
                Paragraph("<b>Duración</b>", ParagraphStyle(f'HM4_{page_idx}', parent=body_bold, textColor=colors.white)),
                Paragraph("<b>Instrucciones Clave</b>", ParagraphStyle(f'HM5_{page_idx}', parent=body_bold, textColor=colors.white)),
            ]
            tabla_med_data = [headers_med]
            for m in meds_list:
                droga = m.get("droga") or m.get("medicamento") or m.get("nombre") or "-"
                dosis = m.get("dosis") or "1 gota"
                frec = m.get("frecuencia") or m.get("horario") or "-"
                duracion = m.get("duracion") or "7 días"
                instrucciones = m.get("instrucciones") or m.get("notas") or "Instilar en fondo de saco"
                tabla_med_data.append([
                    Paragraph(f"<b>{droga}</b>", body_style),
                    Paragraph(dosis, body_style),
                    Paragraph(f"<b>{frec}</b>", body_style),
                    Paragraph(duracion, body_style),
                    Paragraph(instrucciones, body_style)
                ])

            col_w_med = [135, 50, 95, 65, content_width - 345]
            tabla_med = Table(tabla_med_data, colWidths=col_w_med)
            tabla_med.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,0), c_primario),
                ('TEXTCOLOR', (0,0), (-1,0), colors.white),
                ('GRID', (0,0), (-1,-1), 0.5, c_borde_card),
                ('ROWBACKGROUNDS', (0,1), (-1,-1), [colors.white, colors.HexColor("#F1F5F9")]),
                ('VALIGN', (0,0), (-1,-1), 'MIDDLE'),
                ('TOPPADDING', (0,0), (-1,-1), 2.0 if is_compact else 4),
                ('BOTTOMPADDING', (0,0), (-1,-1), 2.0 if is_compact else 4),
                ('LEFTPADDING', (0,0), (-1,-1), 4),
                ('RIGHTPADDING', (0,0), (-1,-1), 4),
            ]))
            story.append(tabla_med)
            story.append(Spacer(1, 3 if is_compact else 6))

            golden_rule_style = ParagraphStyle(
                f'GoldenRule_{page_idx}',
                parent=styles['Normal'],
                fontName='Helvetica',
                fontSize=7.0 if is_compact else 8,
                leading=9.0 if is_compact else 11,
                textColor=colors.HexColor("#92400E")
            )
            golden_content = [
                Paragraph("<b>⏳ REGLA DE ORO ENTRE GOTAS:</b> Si le coincide colocarse 2 colirios al mismo horario, aplique el primero, <b>espere 10 minutos completos</b> con el ojo cerrado para que se absorba, y luego instile el segundo.", golden_rule_style)
            ]
            golden_table = Table([[golden_content]], colWidths=[content_width])
            golden_table.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,-1), colors.HexColor("#FFFBEB")),
                ('BOX', (0,0), (-1,-1), 0.75, colors.HexColor("#F59E0B")),
                ('TOPPADDING', (0,0), (-1,-1), 2.5),
                ('BOTTOMPADDING', (0,0), (-1,-1), 2.5),
                ('LEFTPADDING', (0,0), (-1,-1), 6),
                ('RIGHTPADDING', (0,0), (-1,-1), 6),
            ]))
            story.append(golden_table)
            story.append(Spacer(1, 4 if is_compact else 8))

        # 5. PAUTAS DE REPOSO Y CUIDADOS (Markdown + Variables)
        if cuid_txt.strip():
            story.append(Paragraph("PAUTAS DE REPOSO Y CUIDADOS", p_section_heading))
            cuid_flowables = parse_markdown_to_pdf_flowables(
                item_ind["cuidados"],
                md_styles,
                content_width=content_width,
                vars_dict=vars_dict,
            )
            story.extend(cuid_flowables)
            story.append(Spacer(1, 2.5 if es_alta_densidad else (4 if is_compact else 6)))

        # 6. PAUTAS DE ALARMA (GUARDIA 24 HS) (Markdown + Variables)
        if alar_txt.strip():
            story.append(Paragraph("PAUTAS DE ALARMA (GUARDIA 24 HS)", p_section_heading))
            alar_flowables = parse_markdown_to_pdf_flowables(
                item_ind["alarmas"],
                md_alerta_styles,
                content_width=content_width - 10,
                vars_dict=vars_dict,
            )
            alerta_content = [
                Paragraph("<b>¡ATENCIÓN! SIGNOS DE ALERTA MÉDICA:</b>", ParagraphStyle(f'ABold_{page_idx}', parent=p_alerta_style, fontName='Helvetica-Bold')),
                *alar_flowables,
                Paragraph(f"<b>Guardia Oftalmológica {nombre_institucion}:</b> Urgencias disponible las 24 horas.", p_alerta_style)
            ]
            alerta_table = Table([[alerta_content]], colWidths=[content_width])
            alerta_table.setStyle(TableStyle([
                ('BACKGROUND', (0,0), (-1,-1), c_alerta_fondo),
                ('BOX', (0,0), (-1,-1), 0.75, c_alerta_borde),
                ('TOPPADDING', (0,0), (-1,-1), 2.0 if es_alta_densidad else 3.5),
                ('BOTTOMPADDING', (0,0), (-1,-1), 2.0 if es_alta_densidad else 3.5),
                ('LEFTPADDING', (0,0), (-1,-1), 5),
                ('RIGHTPADDING', (0,0), (-1,-1), 5),
            ]))
            story.append(alerta_table)
            story.append(Spacer(1, 3.5 if es_alta_densidad else (5 if is_compact else 8)))

        # 7. FIRMA Y SELLO DEL CIRUJANO (DESPLAZADA HACIA ABAJO Y A LA DERECHA)
        if mostrar_firma:
            firma_img = None
            if firma_local_path and os.path.exists(firma_local_path):
                try:
                    f_w = 110 if es_alta_densidad else (120 if is_compact else 140)
                    f_h = 38 if es_alta_densidad else (42 if is_compact else 50)
                    firma_img = RLImage(firma_local_path, width=f_w, height=f_h)
                except Exception as e_f:
                    logger.warning(f"Error cargando imagen de firma: {e_f}")

            spacer_h = 2 if es_alta_densidad else (4 if is_compact and firma_img else (10 if is_compact else 16))
            story.append(Spacer(1, spacer_h))

            firma_content = []
            if firma_img:
                firma_content.append(firma_img)
                firma_content.append(Spacer(1, 1))
            else:
                firma_content.append(HRFlowable(width="85%", thickness=0.8, color=colors.HexColor("#94A3B8"), spaceBefore=2, spaceAfter=2))

            firma_content.append(Paragraph(f"<b>{medico_nombre}</b>", ParagraphStyle(f'FirmaMed_{page_idx}', parent=subtitle_style, fontSize=7.8 if is_compact else 8.5, leading=9.5 if is_compact else 11, alignment=1)))
            firma_content.append(Paragraph(f"{medico_especialidad} • MP {medico_matricula or '-'}", ParagraphStyle(f'FirmaMP_{page_idx}', parent=subtitle_style, fontSize=6.8 if is_compact else 7.5, leading=8.5 if is_compact else 10, alignment=1)))

            firma_table = Table([[Paragraph("", body_style), firma_content]], colWidths=[content_width * 0.58, content_width * 0.42])
            firma_table.setStyle(TableStyle([
                ('ALIGN', (1,0), (1,-1), 'CENTER'),
                ('VALIGN', (0,0), (-1,-1), 'BOTTOM'),
                ('LEFTPADDING', (0,0), (-1,-1), 0),
                ('RIGHTPADDING', (0,0), (-1,-1), 0),
                ('TOPPADDING', (0,0), (-1,-1), 0),
                ('BOTTOMPADDING', (0,0), (-1,-1), 0),
            ]))
            story.append(KeepTogether([firma_table]))

        if not es_ultima:
            story.append(PageBreak())

    # Generar cada indicación en su respectiva hoja
    total_ind = len(lista_indicaciones)
    for i, item_ind in enumerate(lista_indicaciones):
        render_pagina_indicacion(item_ind, es_ultima=(i == total_ind - 1), page_idx=i+1)

    # Pie de página fijo al final de cada hoja (Pinned Footer)
    def draw_page_footer(canvas, doc_obj):
        canvas.saveState()
        p_num = canvas._pageNumber
        cur_geclisa_id = geclisa_im_id
        if 1 <= p_num <= len(lista_indicaciones):
            cur_geclisa_id = lista_indicaciones[p_num - 1].get("geclisa_im_id") or geclisa_im_id

        # Línea divisoria horizontal
        y_line = 20 if is_compact else 28
        canvas.setStrokeColor(colors.HexColor("#CBD5E1"))
        canvas.setLineWidth(0.6)
        canvas.line(margin_left, y_line, page_size[0] - margin_right, y_line)

        # Texto legal institucional configurable
        canvas.setFont('Helvetica', 6.6 if is_compact else 7.5)
        canvas.setFillColor(colors.HexColor("#64748B"))
        y_legal = 12 if is_compact else 18
        txt_legal = pie_pagina_custom or "Documento médico oficial emitido electrónicamente por Centro Visión."
        canvas.drawString(margin_left, y_legal, txt_legal[:140])

        # Trazabilidad clínica y Geclisa
        y_sub = 5 if is_compact else 9
        canvas.setFont('Helvetica-Bold' if cur_geclisa_id else 'Helvetica', 6.3 if is_compact else 7.2)
        canvas.setFillColor(colors.HexColor("#475569"))
        geclisa_txt = f" • Ref Geclisa: #{cur_geclisa_id}" if cur_geclisa_id else ""
        estado_validacion = "Registro interno sin validación electrónica" if es_fallback_local else "Validado clínicamente"
        trazabilidad = f"ID Emisión: {emision_id[:8]}{geclisa_txt} • {estado_validacion} • Centro Visión"
        canvas.drawString(margin_left, y_sub, trazabilidad)

        # Número de página a la derecha si es multi-página
        if len(lista_indicaciones) > 1:
            canvas.setFont('Helvetica', 6.6 if is_compact else 7.5)
            canvas.setFillColor(colors.HexColor("#64748B"))
            canvas.drawRightString(page_size[0] - margin_right, y_sub, f"Hoja {p_num} de {len(lista_indicaciones)}")

        canvas.restoreState()

    # Compilar PDF con pie de página fijo
    doc.build(story, onFirstPage=draw_page_footer, onLaterPages=draw_page_footer)
    pdf_bytes = buffer.getvalue()
    buffer.close()

    # Guardar en disco para distribución pública / WhatsApp si corresponde
    raw_override = filename_override or datos_emision.get("filename_override")
    filename = os.path.basename(str(raw_override)) if raw_override else f"indicacion_{emision_id}.pdf"
    filepath = os.path.join(STATIC_DIR, filename)
    url_publica = f"/static/{filename}"

    if guardar_en_disco:
        try:
            with open(filepath, "wb") as f:
                f.write(pdf_bytes)
            logger.info(f"PDF de indicación guardado en disco: {filepath}")
        except Exception as e:
            logger.error(f"Error guardando PDF en disco: {e}")

    return {
        "pdf_bytes": pdf_bytes,
        "file_path": filepath,
        "filename": filename,
        "url": url_publica,
        "emision_id": emision_id,
        "total_paginas": total_ind
    }


def _format_ojo_completo(ojo: Any) -> str:
    code = str(ojo or "AO").strip().upper()
    if code == "OD":
        return "Ojo derecho"
    if code == "OI":
        return "Ojo izquierdo"
    return "Ambos ojos"


def _xml_escape(text: Any) -> str:
    s = str(text or "")
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def generar_pdf_pedidos_estudios_a5(
    paciente: Dict[str, Any],
    pedidos: List[Dict[str, Any]],
    profesional: Optional[Dict[str, Any]] = None,
) -> bytes:
    """
    Genera 1 PDF multipágina en A5 apaisada (595.28 x 420.94 pt) con 1 orden de estudio por página
    y encabezado/pie fijados mediante callbacks onPage para optimizar el espacio vertical.
    """
    if not pedidos:
        pedidos = [{}]

    page_size = (595.2756, 420.9449)
    margin_left = 22
    margin_right = 22
    content_width = page_size[0] - (margin_left + margin_right)

    settings = load_settings()
    logo_path = obtener_o_cachear_logo_local(settings.get("logo_url") or "")

    prof = profesional or {}
    prof_nombre = (prof.get("nombre") or pedidos[0].get("profesional_nombre") or "").strip()
    prof_mat = (prof.get("matricula") or pedidos[0].get("profesional_matricula") or "").strip()
    firma_url = prof.get("firma_url") or ""
    firma_path = obtener_o_cachear_firma_local(firma_url) if firma_url else None

    pac_nombre = (paciente.get("nombre_completo") or paciente.get("nombre") or "Paciente").strip()
    pac_dni = formatear_dni(paciente.get("dni"))
    hc_num = str(paciente.get("nro_hc") or (f"#{paciente['geclisa_ficha_id']}" if paciente.get("geclisa_ficha_id") else "—"))
    obra_social = (paciente.get("obra_social") or "Particular").strip()
    plan_cob = (paciente.get("plan_cobertura") or "—").strip()
    nro_afiliado = (paciente.get("nro_afiliado") or "—").strip()

    raw_fecha = pedidos[0].get("fecha") or datetime.now().strftime("%Y-%m-%d")
    try:
        fecha_str = datetime.strptime(str(raw_fecha)[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except Exception:
        fecha_str = str(raw_fecha)

    styles = getSampleStyleSheet()
    c_primario = colors.HexColor("#0E7C86")
    c_texto = colors.HexColor("#16323F")

    lbl_style = ParagraphStyle(
        "EstLbl", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8, leading=10.5, textColor=c_texto
    )
    val_style = ParagraphStyle(
        "EstVal", parent=styles["Normal"], fontName="Helvetica", fontSize=8.5, leading=11.5, textColor=c_texto
    )
    study_title_style = ParagraphStyle(
        "EstTitle", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=11, leading=14, textColor=c_primario, spaceBefore=2, spaceAfter=4
    )
    section_banner = ParagraphStyle(
        "EstBanner", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.HexColor("#334155"), alignment=1, spaceAfter=4
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=page_size,
        leftMargin=margin_left,
        rightMargin=margin_right,
        topMargin=54,
        bottomMargin=50,
    )

    story: List[Any] = []
    total_pages = len(pedidos)

    for idx, ped in enumerate(pedidos):
        est_list = ped.get("estudios") or ped.get("items") or []
        estudio_nombre = (ped.get("estudio_nombre") or (est_list[0] if est_list else "") or ped.get("titulo") or "Estudio oftalmológico").strip()
        ojo_str = _format_ojo_completo(ped.get("ojo"))
        dx_str = (ped.get("diagnostico") or "").strip() or "Evaluación oftalmológica"
        texto_est = (ped.get("texto_estudio") or "").strip()
        obs_str = (ped.get("observaciones") or "").strip()

        # Tarjeta filiatoria compacta en 2 filas
        pac_table = Table(
            [
                [
                    Paragraph(f"<b>Paciente:</b> {_xml_escape(pac_nombre)}", lbl_style),
                    Paragraph(f"<b>DNI:</b> {_xml_escape(pac_dni)}", lbl_style),
                    Paragraph(f"<b>Historia Clínica:</b> {_xml_escape(hc_num)}", lbl_style),
                ],
                [
                    Paragraph(f"<b>Obra Social:</b> {_xml_escape(obra_social)}", val_style),
                    Paragraph(f"<b>Plan:</b> {_xml_escape(plan_cob)}", val_style),
                    Paragraph(f"<b>Nro Afiliado:</b> {_xml_escape(nro_afiliado)}", val_style),
                ],
            ],
            colWidths=[content_width * 0.44, content_width * 0.26, content_width * 0.30],
        )
        pac_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
            ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
            ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#E2E8F0")),
            ("LEFTPADDING", (0, 0), (-1, -1), 6),
            ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ("TOPPADDING", (0, 0), (-1, -1), 3.5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ]))
        story.append(pac_table)
        story.append(Spacer(1, 7))
        story.append(Paragraph("SOLICITUD DE PRÁCTICAS Y ESTUDIOS COMPLEMENTARIOS", section_banner))
        story.append(HRFlowable(width="100%", thickness=0.7, color=colors.HexColor("#CBD5E1"), spaceAfter=6))

        body_rows: List[List[Any]] = [
            [Paragraph(f"<b>Estudio solicitado:</b>", lbl_style), Paragraph(f"<b>{_xml_escape(estudio_nombre)}</b>", study_title_style)],
            [Paragraph("<b>Ojo:</b>", lbl_style), Paragraph(_xml_escape(ojo_str), val_style)],
            [Paragraph("<b>Diagnóstico:</b>", lbl_style), Paragraph(_xml_escape(dx_str), val_style)],
        ]
        if texto_est:
            body_rows.append([Paragraph("<b>Detalle / Justificación:</b>", lbl_style), Paragraph(_xml_escape(texto_est).replace("\n", "<br/>"), val_style)])
        if obs_str:
            body_rows.append([Paragraph("<b>Observaciones:</b>", lbl_style), Paragraph(_xml_escape(obs_str).replace("\n", "<br/>"), val_style)])

        body_table = Table(body_rows, colWidths=[content_width * 0.24, content_width * 0.76])
        body_table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 4),
            ("RIGHTPADDING", (0, 0), (-1, -1), 4),
            ("TOPPADDING", (0, 0), (-1, -1), 3),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
            ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#94A3B8")),
            ("LINEBELOW", (0, 0), (-1, -2), 0.3, colors.HexColor("#E2E8F0")),
        ]))
        story.append(body_table)

        if idx < total_pages - 1:
            story.append(PageBreak())

    def _draw_header_and_footer(canvas, doc_obj):
        canvas.saveState()
        w, h = page_size
        # Encabezado fijo en 1 banda
        y_top = h - 16
        if logo_path and os.path.exists(logo_path):
            try:
                canvas.drawImage(logo_path, margin_left, y_top - 26, width=115, height=26, preserveAspectRatio=True, mask="auto")
            except Exception:
                canvas.setFont("Helvetica-Bold", 11)
                canvas.setFillColor(c_primario)
                canvas.drawString(margin_left, y_top - 16, "CENTROVISIÓN")
        else:
            canvas.setFont("Helvetica-Bold", 11)
            canvas.setFillColor(c_primario)
            canvas.drawString(margin_left, y_top - 16, "CENTROVISIÓN")

        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#334155"))
        canvas.drawRightString(w - margin_right, y_top - 10, f"Fecha: {fecha_str}")
        canvas.drawRightString(w - margin_right, y_top - 21, f"HC: {hc_num}")
        canvas.setStrokeColor(colors.HexColor("#0F172A"))
        canvas.setLineWidth(1.0)
        canvas.line(margin_left, y_top - 32, w - margin_right, y_top - 32)

        # Pie compacto + firma a la derecha en misma banda
        y_foot_line = 42
        canvas.setStrokeColor(colors.HexColor("#CBD5E1"))
        canvas.setLineWidth(0.6)
        canvas.line(margin_left, y_foot_line, w - margin_right, y_foot_line)

        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#64748B"))
        canvas.drawString(margin_left, 16, "Resumen informativo — no reemplaza copia certificada de HCE")
        if total_pages > 1:
            canvas.drawString(margin_left, 26, f"Orden {canvas.getPageNumber()} de {total_pages}")

        # Firma derecha
        sig_x_center = w - margin_right - 90
        if firma_path and os.path.exists(firma_path):
            try:
                canvas.drawImage(firma_path, sig_x_center - 45, 22, width=90, height=26, preserveAspectRatio=True, mask="auto")
            except Exception:
                pass
        canvas.setStrokeColor(colors.HexColor("#334155"))
        canvas.setLineWidth(0.5)
        canvas.line(w - margin_right - 180, 22, w - margin_right, 22)
        canvas.setFont("Helvetica-Bold", 7.5)
        canvas.setFillColor(c_texto)
        canvas.drawCentredString(sig_x_center, 13, prof_nombre or "Firma y Sello Médico")
        if prof_mat:
            canvas.setFont("Helvetica", 7)
            canvas.setFillColor(colors.HexColor("#475569"))
            canvas.drawCentredString(sig_x_center, 5, f"M.P. {prof_mat}")

        canvas.restoreState()

    doc.build(story, onFirstPage=_draw_header_and_footer, onLaterPages=_draw_header_and_footer)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes


def _norm_opt_val(val: Any) -> str:
    s = str(val).strip() if val is not None else ""
    if s in ("", "None", "null"):
        return ""
    return s


def _norm_ojo_optico(ojo: Any) -> Dict[str, str]:
    d = ojo if isinstance(ojo, dict) else {}
    return {
        "esf": _norm_opt_val(d.get("esf")),
        "cil": _norm_opt_val(d.get("cil")),
        "eje": _norm_opt_val(d.get("eje")),
        "dnp": _norm_opt_val(d.get("dnp")),
    }


def _ojo_tiene_valores(ojo: Dict[str, str]) -> bool:
    return any(bool(ojo.get(k)) for k in ("esf", "cil", "eje", "dnp"))


def normalizar_datos_opticos(datos_opticos: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Normaliza la estructura óptica de una receta de anteojos para compartir
    exactamente los mismos valores entre Geclisa/QBI2 y el PDF A5 Centrovisión.
    """
    raw = datos_opticos if isinstance(datos_opticos, dict) else {}
    lejos_raw = raw.get("lejos") if isinstance(raw.get("lejos"), dict) else {}
    cerca_raw = raw.get("cerca") if isinstance(raw.get("cerca"), dict) else None

    lejos = {
        "od": _norm_ojo_optico(lejos_raw.get("od")),
        "oi": _norm_ojo_optico(lejos_raw.get("oi")),
    }
    cerca = None
    if cerca_raw is not None:
        cerca_od = _norm_ojo_optico(cerca_raw.get("od"))
        cerca_oi = _norm_ojo_optico(cerca_raw.get("oi"))
        if _ojo_tiene_valores(cerca_od) or _ojo_tiene_valores(cerca_oi):
            cerca = {"od": cerca_od, "oi": cerca_oi}

    dx_manual = _norm_opt_val(raw.get("diagnostico"))
    dx_auto = _norm_opt_val(raw.get("diagnostico_auto"))
    diagnostico = dx_manual or dx_auto or "Ametropía"
    nota_optica = _norm_opt_val(raw.get("nota_optica")) if "nota_optica" in raw and raw.get("nota_optica") is not None else "Medir centros"

    return {
        "fecha": _norm_opt_val(raw.get("fecha")) or datetime.now().strftime("%Y-%m-%d"),
        "lejos": lejos,
        "cerca": cerca,
        "tipo_cristal": _norm_opt_val(raw.get("tipo_cristal")),
        "diagnostico": diagnostico,
        "nota_optica": nota_optica,
        "observaciones": _norm_opt_val(raw.get("observaciones")),
    }


def _fmt_ojo_texto(label: str, ojo: Dict[str, str]) -> str:
    esf = ojo["esf"] or "Neutro"
    cil = ojo["cil"]
    eje = ojo["eje"]
    dnp = ojo["dnp"]
    partes = [f"Esf {esf}"]
    if cil:
        partes.append(f"Cil {cil}" + (f" x {eje}°" if eje else ""))
    elif eje:
        partes.append(f"Eje {eje}°")
    if dnp:
        partes.append(f"DNP {dnp}")
    return f"  {label}: " + " | ".join(partes)


def formatear_texto_receta_anteojos(
    datos_opticos: Optional[Dict[str, Any]],
    max_chars: int = 1800,
) -> str:
    """
    Construye el texto canónico de prescripción óptica para Geclisa IndicacionesMedicas / QBI2,
    truncando observaciones si supera max_chars.
    """
    norm = normalizar_datos_opticos(datos_opticos)
    lineas = [
        "PRESCRIPCIÓN ÓPTICA DE ANTEOJOS",
        f"Diagnóstico: {norm['diagnostico']}",
        "Visión de Lejos:",
        _fmt_ojo_texto("OD", norm["lejos"]["od"]),
        _fmt_ojo_texto("OI", norm["lejos"]["oi"]),
    ]
    if norm["cerca"]:
        lineas.append("Visión de Cerca:")
        lineas.append(_fmt_ojo_texto("OD", norm["cerca"]["od"]))
        lineas.append(_fmt_ojo_texto("OI", norm["cerca"]["oi"]))
    if norm["tipo_cristal"]:
        lineas.append(f"Tipo de cristales: {norm['tipo_cristal']}")
    if norm["nota_optica"]:
        lineas.append(f"Nota óptica: {norm['nota_optica']}")

    base_txt = "\n".join(lineas)
    obs = norm["observaciones"]
    if obs:
        prefix = "\nIndicaciones ópticas: "
        disponible = max_chars - len(base_txt) - len(prefix)
        if disponible > 20:
            if len(obs) > disponible:
                obs = obs[: max(0, disponible - 3)].rstrip() + "..."
            return base_txt + prefix + obs
    return base_txt[:max_chars]


def _construir_tarjeta_paciente_a5(
    paciente: Dict[str, Any],
    content_width: float,
    lbl_style: ParagraphStyle,
    val_style: ParagraphStyle,
) -> Tuple[Table, str]:
    pac_nombre = (paciente.get("nombre_completo") or paciente.get("nombre") or "Paciente").strip()
    pac_dni = formatear_dni(paciente.get("dni"))
    hc_num = str(
        paciente.get("nro_hc")
        or (f"#{paciente['geclisa_ficha_id']}" if paciente.get("geclisa_ficha_id") else "—")
    )
    obra_social = (paciente.get("obra_social") or "").strip() or "—"
    plan_cob = (paciente.get("plan_cobertura") or "").strip() or "—"
    nro_afiliado = (paciente.get("nro_afiliado") or "").strip() or "—"

    pac_table = Table(
        [
            [
                Paragraph(f"<b>Paciente:</b> {_xml_escape(pac_nombre)}", lbl_style),
                Paragraph(f"<b>DNI:</b> {_xml_escape(pac_dni)}", lbl_style),
                Paragraph(f"<b>Historia Clínica:</b> {_xml_escape(hc_num)}", lbl_style),
            ],
            [
                Paragraph(f"<b>Obra Social:</b> {_xml_escape(obra_social)}", val_style),
                Paragraph(f"<b>Plan:</b> {_xml_escape(plan_cob)}", val_style),
                Paragraph(f"<b>Nro Afiliado:</b> {_xml_escape(nro_afiliado)}", val_style),
            ],
        ],
        colWidths=[content_width * 0.44, content_width * 0.26, content_width * 0.30],
    )
    pac_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#F8FAFC")),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#E2E8F0")),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return pac_table, hc_num


def _build_tabla_optica_a5(
    titulo: str,
    seccion: Dict[str, Dict[str, str]],
    table_width: float,
    lbl_style: ParagraphStyle,
    val_style: ParagraphStyle,
    c_primario: Any,
) -> Table:
    hdr_style = ParagraphStyle(
        "OptHdr", parent=lbl_style, fontSize=7.5, leading=9.5, textColor=colors.white, alignment=1
    )
    cell_style = ParagraphStyle(
        "OptCell", parent=val_style, fontSize=8, leading=10, alignment=1
    )
    eye_style = ParagraphStyle(
        "OptEye", parent=lbl_style, fontSize=8, leading=10, alignment=1, textColor=c_primario
    )

    rows = [
        [Paragraph(f"<b>{_xml_escape(titulo)}</b>", ParagraphStyle("OptTit", parent=lbl_style, fontSize=8, textColor=colors.white)), "", "", "", ""],
        [
            Paragraph("<b>Ojo</b>", hdr_style),
            Paragraph("<b>Esfera</b>", hdr_style),
            Paragraph("<b>Cilindro</b>", hdr_style),
            Paragraph("<b>Eje</b>", hdr_style),
            Paragraph("<b>DNP</b>", hdr_style),
        ],
    ]
    for ojo_lbl, ojo_key in (("OD", "od"), ("OI", "oi")):
        ojo = seccion[ojo_key]
        eje_fmt = f"{ojo['eje']}°" if ojo["eje"] else "—"
        rows.append([
            Paragraph(f"<b>{ojo_lbl}</b>", eye_style),
            Paragraph(_xml_escape(ojo["esf"] or "—"), cell_style),
            Paragraph(_xml_escape(ojo["cil"] or "—"), cell_style),
            Paragraph(_xml_escape(eje_fmt), cell_style),
            Paragraph(_xml_escape(ojo["dnp"] or "—"), cell_style),
        ])

    col_widths = [
        table_width * 0.14,
        table_width * 0.24,
        table_width * 0.24,
        table_width * 0.18,
        table_width * 0.20,
    ]
    tbl = Table(rows, colWidths=col_widths)
    tbl.setStyle(TableStyle([
        ("SPAN", (0, 0), (-1, 0)),
        ("BACKGROUND", (0, 0), (-1, 0), c_primario),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#1E3A5F")),
        ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#94A3B8")),
        ("INNERGRID", (0, 1), (-1, -1), 0.35, colors.HexColor("#CBD5E1")),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return tbl


def _generar_qr_image_reader(url: str) -> Optional[Any]:
    try:
        import qrcode
        from reportlab.lib.utils import ImageReader

        qr = qrcode.QRCode(version=1, box_size=4, border=1)
        qr.add_data(url)
        qr.make(fit=True)
        img = qr.make_image(fill_color="black", back_color="white")
        qr_buf = io.BytesIO()
        img.save(qr_buf, format="PNG")
        qr_buf.seek(0)
        return ImageReader(qr_buf)
    except Exception as e:
        logger.warning(f"No se pudo generar QR de receta de anteojos: {e}")
        return None


def generar_pdf_receta_anteojos_a5(
    paciente: Dict[str, Any],
    datos_opticos: Optional[Dict[str, Any]],
    profesional: Optional[Dict[str, Any]] = None,
    link_electronico: Optional[str] = None,
    es_fallback_local: bool = False,
    fallback_motivo: Optional[str] = None,
) -> bytes:
    """
    Genera PDF A5 apaisada (595.28 x 420.94 pt) con diseño Centrovisión para Recetas de Anteojos:
    tablas ópticas Lejos/Cerca, Diagnóstico, 'Medir centros', firma médica y QR/link QBI2
    (o banner único de contingencia local cuando es_fallback_local=True).
    """
    norm = normalizar_datos_opticos(datos_opticos)
    page_size = (595.2756, 420.9449)
    margin_left = 22
    margin_right = 22
    content_width = page_size[0] - (margin_left + margin_right)

    settings = load_settings()
    logo_path = obtener_o_cachear_logo_local(settings.get("logo_url") or "")

    prof = profesional or {}
    prof_nombre = (prof.get("nombre") or prof.get("nombre_apellido") or "").strip()
    prof_mat = (prof.get("matricula") or "").strip()
    firma_url = prof.get("firma_url") or ""
    firma_path = obtener_o_cachear_firma_local(firma_url) if firma_url else None

    try:
        fecha_str = datetime.strptime(str(norm["fecha"])[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except Exception:
        fecha_str = str(norm["fecha"])

    styles = getSampleStyleSheet()
    c_primario = colors.HexColor("#0E7C86")
    c_texto = colors.HexColor("#16323F")

    lbl_style = ParagraphStyle(
        "RxOptLbl", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8, leading=10.5, textColor=c_texto
    )
    val_style = ParagraphStyle(
        "RxOptVal", parent=styles["Normal"], fontName="Helvetica", fontSize=8, leading=10.5, textColor=c_texto
    )
    section_banner = ParagraphStyle(
        "RxOptBanner", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.HexColor("#334155"), alignment=1, spaceAfter=3
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=page_size,
        leftMargin=margin_left,
        rightMargin=margin_right,
        topMargin=52,
        bottomMargin=60,
    )

    story: List[Any] = []
    pac_table, hc_num = _construir_tarjeta_paciente_a5(paciente, content_width, lbl_style, val_style)
    story.append(pac_table)
    story.append(Spacer(1, 5))
    story.append(Paragraph("PRESCRIPCIÓN ÓPTICA DE ANTEOJOS", section_banner))
    story.append(HRFlowable(width="100%", thickness=0.7, color=colors.HexColor("#CBD5E1"), spaceAfter=5))

    if norm["cerca"]:
        half_w = (content_width - 8) / 2.0
        tbl_lejos = _build_tabla_optica_a5("VISIÓN DE LEJOS", norm["lejos"], half_w, lbl_style, val_style, c_primario)
        tbl_cerca = _build_tabla_optica_a5("VISIÓN DE CERCA", norm["cerca"], half_w, lbl_style, val_style, c_primario)
        grid_opt = Table([[tbl_lejos, "", tbl_cerca]], colWidths=[half_w, 8, half_w])
        grid_opt.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
        ]))
        story.append(grid_opt)
    else:
        story.append(_build_tabla_optica_a5("VISIÓN DE LEJOS", norm["lejos"], content_width, lbl_style, val_style, c_primario))

    story.append(Spacer(1, 6))

    dx_trunc = norm["diagnostico"][:140] + ("..." if len(norm["diagnostico"]) > 140 else "")
    obs_trunc = norm["observaciones"][:220] + ("..." if len(norm["observaciones"]) > 220 else "")
    cristal_str = norm["tipo_cristal"] or "Según indicación óptica"
    nota_opt_str = norm.get("nota_optica") or ""

    cristal_cell = _xml_escape(cristal_str)
    if nota_opt_str:
        nota_trunc = nota_opt_str[:90] + ("..." if len(nota_opt_str) > 90 else "")
        cristal_cell += f" &nbsp;&nbsp;|&nbsp;&nbsp; <b>Nota óptica:</b> {_xml_escape(nota_trunc)}"

    info_rows: List[List[Any]] = [
        [Paragraph("<b>Diagnóstico:</b>", lbl_style), Paragraph(_xml_escape(dx_trunc), val_style)],
        [Paragraph("<b>Tipo de cristales:</b>", lbl_style), Paragraph(cristal_cell, val_style)],
    ]
    if obs_trunc:
        info_rows.append([
            Paragraph("<b>Indicaciones ópticas:</b>", lbl_style),
            Paragraph(_xml_escape(obs_trunc).replace("\n", "<br/>"), val_style),
        ])

    info_tbl = Table(info_rows, colWidths=[content_width * 0.23, content_width * 0.77])
    info_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
        ("LINEBELOW", (0, 0), (-1, -2), 0.3, colors.HexColor("#E2E8F0")),
    ]))
    story.append(info_tbl)

    link_clean = (link_electronico or "").strip()
    qr_reader = _generar_qr_image_reader(link_clean) if link_clean else None

    def _draw_header_and_footer(canvas, doc_obj):
        canvas.saveState()
        w, h = page_size
        y_top = h - 16
        if logo_path and os.path.exists(logo_path):
            try:
                canvas.drawImage(logo_path, margin_left, y_top - 26, width=115, height=26, preserveAspectRatio=True, mask="auto")
            except Exception:
                canvas.setFont("Helvetica-Bold", 11)
                canvas.setFillColor(c_primario)
                canvas.drawString(margin_left, y_top - 16, "CENTROVISIÓN")
        else:
            canvas.setFont("Helvetica-Bold", 11)
            canvas.setFillColor(c_primario)
            canvas.drawString(margin_left, y_top - 16, "CENTROVISIÓN")

        canvas.setFont("Helvetica", 8)
        canvas.setFillColor(colors.HexColor("#334155"))
        canvas.drawRightString(w - margin_right, y_top - 10, f"Fecha: {fecha_str}")
        canvas.drawRightString(w - margin_right, y_top - 21, f"HC: {hc_num}")
        canvas.setStrokeColor(colors.HexColor("#0F172A"))
        canvas.setLineWidth(1.0)
        canvas.line(margin_left, y_top - 32, w - margin_right, y_top - 32)

        # Pie izquierdo: QR/link QBI2 o banner único de contingencia local
        y_foot_line = 52
        canvas.setStrokeColor(colors.HexColor("#CBD5E1"))
        canvas.setLineWidth(0.6)
        canvas.line(margin_left, y_foot_line, w - margin_right, y_foot_line)

        if link_clean:
            text_x = margin_left
            if qr_reader is not None:
                canvas.drawImage(qr_reader, margin_left, 7, width=40, height=40, preserveAspectRatio=True)
                text_x = margin_left + 46
            canvas.setFont("Helvetica-Bold", 7)
            canvas.setFillColor(colors.HexColor("#0F766E"))
            canvas.drawString(text_x, 36, "Prescripción Electrónica Verificable (Ley 27.553)")
            short_url = link_clean if len(link_clean) <= 58 else link_clean[:55] + "..."
            canvas.setFont("Helvetica", 6.5)
            canvas.setFillColor(colors.HexColor("#1D4ED8"))
            canvas.drawString(text_x, 25, short_url)
            canvas.linkURL(link_clean, (text_x, 22, text_x + 230, 34), relative=0)
            canvas.setFont("Helvetica", 6.5)
            canvas.setFillColor(colors.HexColor("#64748B"))
            canvas.drawString(text_x, 14, "Verifique autenticidad escaneando el QR o abriendo el enlace")
        elif es_fallback_local:
            canvas.setFillColor(colors.HexColor("#FEF2F2"))
            canvas.setStrokeColor(colors.HexColor("#DC2626"))
            canvas.setLineWidth(0.6)
            canvas.rect(margin_left, 10, 325, 36, fill=1, stroke=1)
            canvas.setFont("Helvetica-Bold", 7)
            canvas.setFillColor(colors.HexColor("#991B1B"))
            canvas.drawString(margin_left + 6, 33, "EMISIÓN DE CONTINGENCIA LOCAL — SIN VALIDEZ ELECTRÓNICA LEY 27.553")
            motivo_txt = (fallback_motivo or "No pudo firmarse electrónicamente en QBI2.").strip()
            if len(motivo_txt) > 68:
                motivo_txt = motivo_txt[:65] + "..."
            canvas.setFont("Helvetica", 6.5)
            canvas.setFillColor(colors.HexColor("#7F1D1D"))
            canvas.drawString(margin_left + 6, 19, motivo_txt)
        else:
            canvas.setFont("Helvetica", 7)
            canvas.setFillColor(colors.HexColor("#64748B"))
            canvas.drawString(margin_left, 18, "Prescripción óptica emitida por Centrovisión")

        # Firma derecha
        sig_x_center = w - margin_right - 90
        if firma_path and os.path.exists(firma_path):
            try:
                canvas.drawImage(firma_path, sig_x_center - 45, 22, width=90, height=26, preserveAspectRatio=True, mask="auto")
            except Exception:
                pass
        canvas.setStrokeColor(colors.HexColor("#334155"))
        canvas.setLineWidth(0.5)
        canvas.line(w - margin_right - 180, 22, w - margin_right, 22)
        canvas.setFont("Helvetica-Bold", 7.5)
        canvas.setFillColor(c_texto)
        canvas.drawCentredString(sig_x_center, 13, prof_nombre or "Firma y Sello Médico")
        if prof_mat:
            canvas.setFont("Helvetica", 7)
            canvas.setFillColor(colors.HexColor("#475569"))
            canvas.drawCentredString(sig_x_center, 5, f"M.P. {prof_mat}")

        canvas.restoreState()

    doc.build(story, onFirstPage=_draw_header_and_footer, onLaterPages=_draw_header_and_footer)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes
