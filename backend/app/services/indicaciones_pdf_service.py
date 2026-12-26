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
from app.services.clinical_pdf_chrome import (
    NumberedCanvas,
    build_compliance_zone,
    build_contingency_banner,
    build_patient_card,
    build_signature_block,
    draw_clinical_chrome,
    load_lienzo_config,
    resolve_page_geometry,
)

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
    es_fallback_local: bool = False,
    es_borrador: bool = False,
    strict_signature: bool = False,
) -> Dict[str, Any]:
    """
    Genera el PDF oficial de Indicaciones Médicas Quirúrgicas u Órdenes Médicas.
    Si la práctica médica tiene más de una indicación asociada (1 a N), cada indicación
    se imprime en una hoja independiente con sus datos de paciente completos y firma.
    """
    # 1. Configuración del Lienzo Maestro (vía capa compartida; fuerza mostrar_firma=True)
    cfg = load_lienzo_config(override=config_diseno, settings_loader=load_settings)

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
    mostrar_firma = True  # Obligatoria en documentos prescriptivos Track A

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

        # 7. ZONA DE CUMPLIMIENTO / CONTINGENCIA + FIRMA Y SELLO MÉDICO (capa compartida)
        link_elec = str(datos_emision.get("link_electronico") or "").strip()
        links_elec = datos_emision.get("links_electronicos") or ([link_elec] if link_elec else [])
        if links_elec and not es_fallback_local and not es_borrador:
            story.append(build_compliance_zone(links_elec, content_width))
        elif es_fallback_local:
            story.append(
                build_contingency_banner(
                    datos_emision.get("fallback_motivo"),
                    content_width,
                    require_wet_signature=True,
                )
            )

        prof_sig = {
            "nombre": medico_nombre,
            "matricula": medico_matricula,
            "especialidad": medico_especialidad,
            "firma_url": firma_url or "",
        }
        story.append(
            build_signature_block(
                prof_sig,
                content_width,
                es_fallback_local=es_fallback_local,
                es_borrador=es_borrador,
                strict_signature=strict_signature,
            )
        )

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

        # Marca de agua diagonal para borradores
        if es_borrador:
            canvas.saveState()
            canvas.translate(page_size[0] / 2.0, page_size[1] / 2.0)
            canvas.rotate(28)
            canvas.setFillColor(colors.Color(0.75, 0.12, 0.12, alpha=0.14))
            canvas.setFont("Helvetica-Bold", 24 if is_compact else 30)
            canvas.drawCentredString(0, 0, "BORRADOR — PENDIENTE FIRMA MÉDICA")
            canvas.restoreState()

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
    es_fallback_local: bool = False,
    es_borrador: bool = False,
    strict_signature: bool = False,
    config_diseno: Optional[Dict[str, Any]] = None,
) -> bytes:
    """
    Genera 1 PDF multipágina respetando `lienzo_indicaciones.tamano_hoja` con 1 orden de estudio
    por página, encabezado/pie unificados y bloque de firma compartida (`clinical_pdf_chrome.py`).
    """
    if not pedidos:
        pedidos = [{}]

    cfg = load_lienzo_config(override=config_diseno, settings_loader=load_settings)
    geom = resolve_page_geometry(cfg.get("tamano_hoja") or "media_a4_horizontal")
    page_size = geom["page_size"]
    margin_left = geom["margin_left"]
    margin_right = geom["margin_right"]
    margin_top = geom["margin_top"]
    margin_bottom = geom["margin_bottom"]
    content_width = geom["content_width"]
    is_compact = geom["is_compact"]

    prof = profesional or {}
    prof_nombre = (prof.get("nombre") or pedidos[0].get("profesional_nombre") or "").strip()
    prof_mat = (prof.get("matricula") or pedidos[0].get("profesional_matricula") or "").strip()
    prof_sig = {
        "nombre": prof_nombre,
        "matricula": prof_mat,
        "especialidad": prof.get("especialidad") or "",
        "firma_url": prof.get("firma_url") or "",
    }

    raw_fecha = pedidos[0].get("fecha") or datetime.now().strftime("%Y-%m-%d")
    try:
        fecha_str = datetime.strptime(str(raw_fecha)[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except Exception:
        fecha_str = str(raw_fecha)

    styles = getSampleStyleSheet()
    c_primario = parse_color_hex(cfg.get("color_primario"), "#0369A1")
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
        topMargin=margin_top,
        bottomMargin=margin_bottom,
    )

    story: List[Any] = []
    total_pages = len(pedidos)
    hc_num_global = ""

    for idx, ped in enumerate(pedidos):
        est_list = ped.get("estudios") or ped.get("items") or []
        estudio_nombre = (ped.get("estudio_nombre") or (est_list[0] if est_list else "") or ped.get("titulo") or "Estudio oftalmológico").strip()
        ojo_str = _format_ojo_completo(ped.get("ojo"))
        dx_str = (ped.get("diagnostico") or "").strip() or "Evaluación oftalmológica"
        texto_est = (ped.get("texto_estudio") or "").strip()
        obs_str = (ped.get("observaciones") or "").strip()

        pac_table, hc_num = build_patient_card(paciente, content_width, {"lbl": lbl_style, "val": val_style})
        if not hc_num_global:
            hc_num_global = hc_num
        story.append(pac_table)
        story.append(Spacer(1, 7))
        story.append(Paragraph("SOLICITUD DE PRÁCTICAS Y ESTUDIOS COMPLEMENTARIOS", section_banner))
        story.append(HRFlowable(width="100%", thickness=0.7, color=colors.HexColor("#CBD5E1"), spaceAfter=6))

        body_rows: List[List[Any]] = [
            [Paragraph("<b>Estudio solicitado:</b>", lbl_style), Paragraph(f"<b>{_xml_escape(estudio_nombre)}</b>", study_title_style)],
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
        story.append(Spacer(1, 10 if is_compact else 18))
        story.append(
            build_signature_block(
                prof_sig,
                content_width,
                es_fallback_local=es_fallback_local,
                es_borrador=es_borrador,
                strict_signature=strict_signature,
            )
        )

        if idx < total_pages - 1:
            story.append(PageBreak())

    chrome_meta = {
        "titulo_documento": "ORDEN DE ESTUDIOS",
        "fecha": fecha_str,
        "hc_num": hc_num_global,
        "pie_pagina": cfg.get("pie_pagina") or "Resumen informativo — no reemplaza copia certificada de HCE",
    }

    def _on_page(canvas_obj, doc_obj):
        draw_clinical_chrome(canvas_obj, doc_obj, cfg, chrome_meta, es_borrador=es_borrador)

    def _canvas_maker(*args, **kwargs):
        return NumberedCanvas(
            *args,
            show_page_numbers=(total_pages > 1),
            margin_right=margin_right,
            footer_y=10 if is_compact else 13,
            **kwargs,
        )

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page, canvasmaker=_canvas_maker)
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
    es_borrador: bool = False,
    strict_signature: bool = False,
    config_diseno: Optional[Dict[str, Any]] = None,
) -> bytes:
    """
    Genera PDF de una sola página bajo `lienzo_indicaciones` para Recetas de Anteojos:
    tablas ópticas Lejos/Cerca, Diagnóstico, 'Medir centros', firma médica y QR/link QBI2
    (o banner único de contingencia local cuando `es_fallback_local=True`).
    """
    norm = normalizar_datos_opticos(datos_opticos)
    cfg = load_lienzo_config(override=config_diseno, settings_loader=load_settings)
    geom = resolve_page_geometry(cfg.get("tamano_hoja") or "media_a4_horizontal")
    page_size = geom["page_size"]
    margin_left = geom["margin_left"]
    margin_right = geom["margin_right"]
    margin_top = geom["margin_top"]
    margin_bottom = geom["margin_bottom"]
    content_width = geom["content_width"]
    is_compact = geom["is_compact"]

    prof = profesional or {}
    prof_sig = {
        "nombre": (prof.get("nombre") or prof.get("nombre_apellido") or "").strip(),
        "matricula": (prof.get("matricula") or "").strip(),
        "especialidad": prof.get("especialidad") or "",
        "firma_url": prof.get("firma_url") or "",
    }

    try:
        fecha_str = datetime.strptime(str(norm["fecha"])[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except Exception:
        fecha_str = str(norm["fecha"])

    styles = getSampleStyleSheet()
    c_primario = parse_color_hex(cfg.get("color_primario"), "#0369A1")
    c_texto = colors.HexColor("#16323F")

    lbl_style = ParagraphStyle(
        "RxOptLbl", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.8, leading=10, textColor=c_texto
    )
    val_style = ParagraphStyle(
        "RxOptVal", parent=styles["Normal"], fontName="Helvetica", fontSize=7.8, leading=10, textColor=c_texto
    )
    section_banner = ParagraphStyle(
        "RxOptBanner", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8.5, leading=10.5, textColor=colors.HexColor("#334155"), alignment=1, spaceAfter=2
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=page_size,
        leftMargin=margin_left,
        rightMargin=margin_right,
        topMargin=margin_top,
        bottomMargin=margin_bottom,
    )

    story: List[Any] = []
    pac_table, hc_num = build_patient_card(paciente, content_width, {"lbl": lbl_style, "val": val_style})
    story.append(pac_table)
    story.append(Spacer(1, 5))
    story.append(Paragraph("PRESCRIPCIÓN ÓPTICA DE ANTEOJOS", section_banner))
    story.append(HRFlowable(width="100%", thickness=0.7, color=colors.HexColor("#CBD5E1"), spaceAfter=4))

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

    story.append(Spacer(1, 5))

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
        ("TOPPADDING", (0, 0), (-1, -1), 2.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.5),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
        ("LINEBELOW", (0, 0), (-1, -2), 0.3, colors.HexColor("#E2E8F0")),
    ]))
    story.append(info_tbl)

    link_clean = (link_electronico or "").strip()
    if link_clean and not es_fallback_local and not es_borrador:
        story.append(build_compliance_zone([link_clean], content_width))
    elif es_fallback_local:
        story.append(
            build_contingency_banner(
                fallback_motivo,
                content_width,
                require_wet_signature=False,
            )
        )

    story.append(
        build_signature_block(
            prof_sig,
            content_width,
            es_fallback_local=es_fallback_local,
            es_borrador=es_borrador,
            strict_signature=strict_signature,
        )
    )

    chrome_meta = {
        "titulo_documento": "RECETA DE ANTEOJOS",
        "fecha": fecha_str,
        "hc_num": hc_num,
        "pie_pagina": cfg.get("pie_pagina") or f"Prescripción óptica emitida por {cfg.get('nombre_institucion')}",
    }

    def _on_page(canvas_obj, doc_obj):
        draw_clinical_chrome(canvas_obj, doc_obj, cfg, chrome_meta, es_borrador=es_borrador)

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes


def generar_pdf_receta_medicamentos_portada(
    paciente: Dict[str, Any],
    medicamentos: List[Dict[str, Any]],
    profesional: Optional[Dict[str, Any]] = None,
    links_electronicos: Optional[List[str]] = None,
    es_fallback_local: bool = False,
    fallback_motivo: Optional[str] = None,
    target_mediabox: Optional[Any] = None,
    es_portada_combinada: bool = False,
    es_borrador: bool = False,
    strict_signature: bool = False,
    config_diseno: Optional[Dict[str, Any]] = None,
    fecha: Optional[str] = None,
) -> bytes:
    """
    Genera la portada (página 1) en Lienzo Maestro para recetas de medicamentos QBI2
    (o el documento completo en contingencia local sin QBI2).
    - Si `target_mediabox` viene provisto, adapta el tamaño de página al de QBI2.
    - Si `es_portada_combinada=True`, omite numeración `Página X de Y`.
    - Lista todos los enlaces verificables Ley 27.553 en la Zona de Cumplimiento.
    - Suprime la imagen `firma_url` en `es_fallback_local=True` o `es_borrador=True`.
    """
    cfg = load_lienzo_config(override=config_diseno, settings_loader=load_settings)
    geom = resolve_page_geometry(
        cfg.get("tamano_hoja") or "media_a4_horizontal",
        target_mediabox=target_mediabox,
    )
    page_size = geom["page_size"]
    margin_left = geom["margin_left"]
    margin_right = geom["margin_right"]
    margin_top = geom["margin_top"]
    margin_bottom = geom["margin_bottom"]
    content_width = geom["content_width"]
    is_compact = geom["is_compact"]

    prof = profesional or {}
    prof_sig = {
        "nombre": (prof.get("nombre") or prof.get("nombre_apellido") or "").strip(),
        "matricula": (prof.get("matricula") or "").strip(),
        "especialidad": prof.get("especialidad") or "",
        "firma_url": prof.get("firma_url") or "",
    }

    raw_fecha = fecha or datetime.now().strftime("%Y-%m-%d")
    try:
        fecha_str = datetime.strptime(str(raw_fecha)[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except Exception:
        fecha_str = str(raw_fecha)

    styles = getSampleStyleSheet()
    c_primario = parse_color_hex(cfg.get("color_primario"), "#0369A1")
    c_texto = colors.HexColor("#16323F")

    lbl_style = ParagraphStyle(
        "RxMedLbl", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8, leading=10.5, textColor=c_texto
    )
    val_style = ParagraphStyle(
        "RxMedVal", parent=styles["Normal"], fontName="Helvetica", fontSize=8.2, leading=10.8, textColor=c_texto
    )
    section_banner = ParagraphStyle(
        "RxMedBanner", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=8.5, leading=11, textColor=colors.HexColor("#334155"), alignment=1, spaceAfter=3
    )

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=page_size,
        leftMargin=margin_left,
        rightMargin=margin_right,
        topMargin=margin_top,
        bottomMargin=margin_bottom,
    )

    story: List[Any] = []
    pac_table, hc_num = build_patient_card(paciente, content_width, {"lbl": lbl_style, "val": val_style})
    story.append(pac_table)
    story.append(Spacer(1, 7))
    story.append(Paragraph("RECETA MÉDICA — RESUMEN DE PRESCRIPCIÓN", section_banner))
    story.append(HRFlowable(width="100%", thickness=0.7, color=colors.HexColor("#CBD5E1"), spaceAfter=6))

    meds = medicamentos or []
    med_rows: List[List[Any]] = [
        [
            Paragraph("<b>Medicamento / Droga</b>", lbl_style),
            Paragraph("<b>Dosis</b>", lbl_style),
            Paragraph("<b>Frecuencia</b>", lbl_style),
            Paragraph("<b>Duración</b>", lbl_style),
            Paragraph("<b>Indicaciones</b>", lbl_style),
        ]
    ]
    if meds:
        for m in meds:
            if not isinstance(m, dict):
                continue
            droga = str(m.get("droga") or m.get("nombre") or m.get("farmaco") or m.get("monodroga") or "—").strip()
            dosis = str(m.get("dosis") or m.get("cantidad") or "—").strip()
            freq = str(m.get("frecuencia") or m.get("cada") or "—").strip()
            dur = str(m.get("duracion") or "—").strip()
            obs = str(m.get("instrucciones") or m.get("observaciones") or "").strip()
            med_rows.append([
                Paragraph(f"<b>{_xml_escape(droga)}</b>", val_style),
                Paragraph(_xml_escape(dosis), val_style),
                Paragraph(_xml_escape(freq), val_style),
                Paragraph(_xml_escape(dur), val_style),
                Paragraph(_xml_escape(obs), val_style),
            ])
    else:
        med_rows.append([
            Paragraph("Ver detalle en las páginas oficiales adjuntas de QBI2.", val_style),
            "", "", "", "",
        ])

    med_tbl = Table(
        med_rows,
        colWidths=[
            content_width * 0.30,
            content_width * 0.14,
            content_width * 0.16,
            content_width * 0.14,
            content_width * 0.26,
        ],
    )
    med_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#EFF6FF")),
        ("TEXTCOLOR", (0, 0), (-1, 0), c_primario),
        ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#94A3B8")),
        ("INNERGRID", (0, 0), (-1, -1), 0.3, colors.HexColor("#E2E8F0")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 3.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3.5),
    ]))
    story.append(med_tbl)

    if es_portada_combinada:
        story.append(Spacer(1, 5))
        note_style = ParagraphStyle(
            "RxMedNote",
            parent=styles["Normal"],
            fontName="Helvetica-Oblique",
            fontSize=7.2,
            leading=9.2,
            textColor=colors.HexColor("#475569"),
        )
        story.append(
            Paragraph(
                "Las páginas siguientes contienen la receta oficial emitida por QBI2 con código de barras para dispensa en farmacia.",
                note_style,
            )
        )

    links_clean = [str(u).strip() for u in (links_electronicos or []) if str(u or "").strip()]
    if links_clean and not es_fallback_local and not es_borrador:
        story.append(build_compliance_zone(links_clean, content_width))
    elif es_fallback_local:
        story.append(
            build_contingency_banner(
                fallback_motivo,
                content_width,
                require_wet_signature=True,
            )
        )

    story.append(
        build_signature_block(
            prof_sig,
            content_width,
            es_fallback_local=es_fallback_local,
            es_borrador=es_borrador,
            strict_signature=strict_signature,
        )
    )

    chrome_meta = {
        "titulo_documento": "RECETA MÉDICA ELECTRÓNICA" if not es_fallback_local else "RECETA MÉDICA (CONTINGENCIA)",
        "fecha": fecha_str,
        "hc_num": hc_num,
        "pie_pagina": cfg.get("pie_pagina") or "",
    }

    def _on_page(canvas_obj, doc_obj):
        draw_clinical_chrome(canvas_obj, doc_obj, cfg, chrome_meta, es_borrador=es_borrador)

    def _canvas_maker(*args, **kwargs):
        return NumberedCanvas(
            *args,
            show_page_numbers=not es_portada_combinada,
            margin_right=margin_right,
            footer_y=10 if is_compact else 13,
            **kwargs,
        )

    doc.build(story, onFirstPage=_on_page, onLaterPages=_on_page, canvasmaker=_canvas_maker)
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes


# ---------------------------------------------------------------------------
# Track B — Exportaciones Documentales de HC (Ley 26.529, sin Bandeja de Firma)
# ---------------------------------------------------------------------------

def _fmt_track_b_date(raw: Any) -> str:
    if not raw:
        return "—"
    s = str(raw).strip()
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").strftime("%d/%m/%Y")
    except Exception:
        return s[:16]


def _extract_consulta_rows(
    consulta: Dict[str, Any],
    allowed_sections: Optional[set] = None,
) -> List[List[Any]]:
    """Extrae filas (etiqueta, valor_texto) de una evolución oftalmológica respetando `allowed_sections`."""
    def _want(key: str) -> bool:
        return allowed_sections is None or key in allowed_sections

    rows: List[Tuple[str, str]] = []

    if _want("av"):
        av = consulta.get("agudeza_visual") or {}
        if isinstance(av, dict):
            od = av.get("od") or {}
            oi = av.get("oi") or {}
            parts = []
            if od.get("sc") or oi.get("sc"):
                parts.append(f"SC OD {od.get('sc') or '—'} / OI {oi.get('sc') or '—'}")
            if od.get("cc") or oi.get("cc"):
                parts.append(f"CC OD {od.get('cc') or '—'} / OI {oi.get('cc') or '—'}")
            if od.get("csc") or oi.get("csc"):
                parts.append(f"CSC OD {od.get('csc') or '—'} / OI {oi.get('csc') or '—'}")
            if parts:
                rows.append(("Agudeza Visual", " · ".join(parts)))

    def _fmt_rx_eye(eye: Any) -> str:
        if not isinstance(eye, dict) or (not eye.get("esf") and not eye.get("cil")):
            return ""
        p = []
        if eye.get("esf"):
            p.append(str(eye["esf"]))
        if eye.get("cil"):
            eje = f" x {eye['eje']}°" if eye.get("eje") else ""
            p.append(f"{eye['cil']}{eje}")
        if eye.get("add"):
            p.append(f"Add {eye['add']}")
        return " ".join(p)

    if _want("rx"):
        rx = consulta.get("refraccion") or {}
        if isinstance(rx, dict):
            r_od = _fmt_rx_eye(rx.get("od"))
            r_oi = _fmt_rx_eye(rx.get("oi"))
            if r_od or r_oi:
                rows.append(("Refracción Subjetiva", f"OD: {r_od or '—'}  |  OI: {r_oi or '—'}"))

    if _want("arm"):
        arm = consulta.get("arm") or consulta.get("autorefractometria") or {}
        if isinstance(arm, dict):
            a_od = _fmt_rx_eye(arm.get("od"))
            a_oi = _fmt_rx_eye(arm.get("oi"))
            if a_od or a_oi:
                rows.append(("ARM / Cicloplejía", f"OD: {a_od or '—'}  |  OI: {a_oi or '—'}"))

    if _want("k"):
        k = consulta.get("queratometria") or {}
        if isinstance(k, dict):
            kod = k.get("od") or {}
            koi = k.get("oi") or {}
            if kod.get("k1") or kod.get("k2") or koi.get("k1") or koi.get("k2"):
                rows.append((
                    "Queratometría",
                    f"OD: {kod.get('k1') or '—'}/{kod.get('k2') or '—'}  |  OI: {koi.get('k1') or '—'}/{koi.get('k2') or '—'}",
                ))

    if _want("pio"):
        pio = consulta.get("presion_intraocular") or {}
        if isinstance(pio, dict):
            pod = pio.get("od") or {}
            poi = pio.get("oi") or {}
            val_od = pod.get("apl") or pod.get("aire") or ""
            val_oi = poi.get("apl") or poi.get("aire") or ""
            if val_od or val_oi:
                rows.append(("PIO / Paquimetría", f"OD: {val_od or '—'} mmHg  |  OI: {val_oi or '—'} mmHg"))

    if _want("bmc"):
        bmc = consulta.get("biomicroscopia") or {}
        if isinstance(bmc, dict):
            txt = (
                " | ".join(
                    p for p in [
                        f"OD: {bmc.get('od')}" if bmc.get("od") else "",
                        f"OI: {bmc.get('oi')}" if bmc.get("oi") else "",
                    ] if p
                )
                if bmc.get("modo") == "sep"
                else str(bmc.get("od") or bmc.get("ao") or "").strip()
            )
            if txt:
                rows.append(("Biomicroscopía", txt))

    if _want("fo"):
        fo = consulta.get("fondo_ojo") or {}
        if isinstance(fo, dict):
            txt = (
                " | ".join(
                    p for p in [
                        f"OD: {fo.get('od')}" if fo.get("od") else "",
                        f"OI: {fo.get('oi')}" if fo.get("oi") else "",
                    ] if p
                )
                if fo.get("modo") == "sep"
                else str(fo.get("od") or fo.get("ao") or "").strip()
            )
            if txt:
                rows.append(("Fondo de Ojo", txt))

    if _want("obs"):
        obs = str(consulta.get("observaciones_consulta") or "").strip()
        if obs:
            rows.append(("Observaciones", obs))

    conducta = consulta.get("conducta") or {}
    if not isinstance(conducta, dict):
        conducta = {}

    if _want("dx"):
        dx = str(conducta.get("dx_presuntivo") or consulta.get("diagnostico") or "").strip()
        if dx:
            rows.append(("Diagnóstico", dx))

    if _want("conducta"):
        plan = (
            f"OD: {conducta.get('plan_cx') or '—'} | OI: {conducta.get('plan_cx2')}"
            if conducta.get("plan_cx2")
            else str(conducta.get("plan_cx") or "").strip()
        )
        if plan:
            rows.append(("Conducta", plan))
        ind_txt = str(consulta.get("indicaciones_texto") or "").strip()
        if ind_txt:
            rows.append(("Indicaciones", ind_txt))
        prox = str(consulta.get("proximo_control") or "").strip()
        if prox:
            rows.append(("Próximo control", prox))

    return [[lbl, val] for lbl, val in rows]


def _build_consulta_card_flowable(
    consulta: Dict[str, Any],
    content_width: float,
    c_primario: Any,
    lbl_style: Any,
    val_style: Any,
    allowed_sections: Optional[set] = None,
) -> KeepTogether:
    fecha_str = _fmt_track_b_date(consulta.get("fecha"))
    motivos_raw = consulta.get("motivos_consulta") or []
    if isinstance(motivos_raw, list) and motivos_raw:
        motivo_str = ", ".join(str(m) for m in motivos_raw if m)
    else:
        motivo_str = str(consulta.get("motivo_consulta") or "").strip()

    tipo_str = str(consulta.get("tipo_consulta") or "EVOLUCIÓN").upper()
    prof_nombre = str(consulta.get("profesional_nombre") or "Profesional interviniente").strip()
    prof_mat = str(consulta.get("profesional_matricula") or "").strip()
    attr = f"{prof_nombre}" + (f" · M.P. {prof_mat}" if prof_mat else "")
    sha = str(consulta.get("firma_sha256") or "").strip()
    if sha:
        attr += f" · SHA: {sha[:12]}…"

    hdr_style = ParagraphStyle(
        "TrackBCardHdr",
        fontName="Helvetica-Bold",
        fontSize=7.8,
        leading=10,
        textColor=c_primario,
    )
    meta_style = ParagraphStyle(
        "TrackBCardMeta",
        fontName="Helvetica-Oblique",
        fontSize=6.8,
        leading=8.8,
        textColor=colors.HexColor("#475569"),
    )

    header_txt = f"<b>{_xml_escape(fecha_str)}</b> — {_xml_escape(tipo_str)}"
    if motivo_str:
        header_txt += f" · {_xml_escape(motivo_str)}"

    data_rows: List[List[Any]] = [
        [Paragraph(header_txt, hdr_style), Paragraph(_xml_escape(attr), meta_style)]
    ]

    extracted = _extract_consulta_rows(consulta, allowed_sections=allowed_sections)
    if extracted:
        for lbl, val in extracted:
            data_rows.append([
                Paragraph(f"<b>{_xml_escape(lbl)}</b>", lbl_style),
                Paragraph(_xml_escape(val).replace("\n", "<br/>"), val_style),
            ])
    else:
        data_rows.append([
            Paragraph("<i>Sin datos registrados en las secciones seleccionadas.</i>", meta_style),
            "",
        ])

    tbl = Table(data_rows, colWidths=[content_width * 0.25, content_width * 0.75])
    style_cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#F1F5F9")),
        ("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#CBD5E1")),
        ("LINEBELOW", (0, 0), (-1, -2), 0.3, colors.HexColor("#E2E8F0")),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 5),
        ("TOPPADDING", (0, 0), (-1, -1), 3),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
    ]
    if not extracted:
        style_cmds.append(("SPAN", (0, 1), (1, 1)))
    tbl.setStyle(TableStyle(style_cmds))
    return KeepTogether([tbl, Spacer(1, 6)])


def generar_pdf_evolucion_hc(
    paciente: Dict[str, Any],
    consulta: Dict[str, Any],
    config_diseno: Optional[Dict[str, Any]] = None,
) -> bytes:
    """
    Genera PDF Track B (Ficha de Evolución) usando el marco visual compartido de `lienzo_indicaciones`,
    con foliado `Página X de Y` y atribución de médico/matrícula (Ley 26.529).
    """
    cfg = load_lienzo_config(override=config_diseno, settings_loader=load_settings)
    geom = resolve_page_geometry(cfg.get("tamano_hoja") or "media_a4_horizontal")
    c_primario = parse_color_hex(cfg.get("color_primario"), "#0369A1")
    styles = getSampleStyleSheet()
    lbl_style = ParagraphStyle("EvoLbl", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.4, leading=9.6, textColor=colors.HexColor("#1E293B"))
    val_style = ParagraphStyle("EvoVal", parent=styles["Normal"], fontName="Helvetica", fontSize=7.6, leading=10.0, textColor=colors.HexColor("#0F172A"))

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=geom["page_size"],
        leftMargin=geom["margin_left"],
        rightMargin=geom["margin_right"],
        topMargin=geom["margin_top"],
        bottomMargin=geom["margin_bottom"],
    )

    pac_tbl, hc_num = build_patient_card(paciente, geom["content_width"], {"lbl": lbl_style, "val": val_style})
    story: List[Any] = [
        pac_tbl,
        Spacer(1, 7),
        _build_consulta_card_flowable(consulta, geom["content_width"], c_primario, lbl_style, val_style, allowed_sections=None),
    ]

    chrome_meta = {
        "titulo_documento": "FICHA DE EVOLUCIÓN OFTALMOLÓGICA",
        "fecha": _fmt_track_b_date(consulta.get("fecha")),
        "hc_num": hc_num,
        "pie_pagina": "Copia documental de Historia Clínica (Ley 26.529) — Atribución profesional por evolución.",
    }

    doc.build(
        story,
        onFirstPage=lambda cv, d: draw_clinical_chrome(cv, d, cfg, chrome_meta, es_borrador=False),
        onLaterPages=lambda cv, d: draw_clinical_chrome(cv, d, cfg, chrome_meta, es_borrador=False),
        canvasmaker=lambda *a, **kw: NumberedCanvas(
            *a,
            show_page_numbers=True,
            margin_right=geom["margin_right"],
            footer_y=10 if geom["is_compact"] else 13,
            **kw,
        ),
    )
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes


def generar_pdf_resumen_hc(
    paciente: Dict[str, Any],
    consultas: List[Dict[str, Any]],
    secciones_resumen: Optional[List[str]] = None,
    config_diseno: Optional[Dict[str, Any]] = None,
) -> bytes:
    """
    Genera PDF Track B (Resumen Cronológico de HC) usando el marco visual compartido de `lienzo_indicaciones`,
    ordenado cronológicamente, filtrado por `secciones_resumen`, con atribución de médico/matrícula por evolución
    y foliado `Página X de Y` (Ley 26.529).
    """
    cfg = load_lienzo_config(override=config_diseno, settings_loader=load_settings)
    geom = resolve_page_geometry(cfg.get("tamano_hoja") or "media_a4_horizontal")
    c_primario = parse_color_hex(cfg.get("color_primario"), "#0369A1")
    styles = getSampleStyleSheet()
    lbl_style = ParagraphStyle("ResLbl", parent=styles["Normal"], fontName="Helvetica-Bold", fontSize=7.2, leading=9.4, textColor=colors.HexColor("#1E293B"))
    val_style = ParagraphStyle("ResVal", parent=styles["Normal"], fontName="Helvetica", fontSize=7.4, leading=9.8, textColor=colors.HexColor("#0F172A"))

    allowed = set(secciones_resumen) if secciones_resumen is not None else None
    sorted_consultas = sorted(consultas or [], key=lambda c: str(c.get("fecha") or ""))

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=geom["page_size"],
        leftMargin=geom["margin_left"],
        rightMargin=geom["margin_right"],
        topMargin=geom["margin_top"],
        bottomMargin=geom["margin_bottom"],
    )

    pac_tbl, hc_num = build_patient_card(paciente, geom["content_width"], {"lbl": lbl_style, "val": val_style})
    story: List[Any] = [pac_tbl, Spacer(1, 7)]
    if sorted_consultas:
        for c in sorted_consultas:
            story.append(
                _build_consulta_card_flowable(c, geom["content_width"], c_primario, lbl_style, val_style, allowed_sections=allowed)
            )
    else:
        story.append(Paragraph("El paciente no registra evoluciones clínicas cargadas.", val_style))

    chrome_meta = {
        "titulo_documento": "RESUMEN CRONOLÓGICO DE HISTORIA CLÍNICA",
        "fecha": datetime.now().strftime("%d/%m/%Y"),
        "hc_num": hc_num,
        "pie_pagina": f"Exportación documental Ley 26.529 — {len(sorted_consultas)} evolución(es) en orden cronológico.",
    }

    doc.build(
        story,
        onFirstPage=lambda cv, d: draw_clinical_chrome(cv, d, cfg, chrome_meta, es_borrador=False),
        onLaterPages=lambda cv, d: draw_clinical_chrome(cv, d, cfg, chrome_meta, es_borrador=False),
        canvasmaker=lambda *a, **kw: NumberedCanvas(
            *a,
            show_page_numbers=True,
            margin_right=geom["margin_right"],
            footer_y=10 if geom["is_compact"] else 13,
            **kw,
        ),
    )
    pdf_bytes = buffer.getvalue()
    buffer.close()
    return pdf_bytes
