export interface ActionDefinition {
  code: string
  label: string
  description?: string
}

export interface ModuleDefinition {
  code: string
  name: string
  description: string
  icon: string
  order: number
  actions: ActionDefinition[]
}

/**
 * Registro maestro de módulos y acciones del CRM Médico.
 * 
 * EXTENSIBILIDAD:
 * Cuando se desarrolle una nueva funcionalidad (ej: Turnos, Historias Clínicas, Facturación),
 * simplemente añade el objeto del módulo aquí. Automáticamente aparecerá en la matriz
 * de permisos de roles y en los controles de acceso del sistema.
 */
export const SYSTEM_MODULES: ModuleDefinition[] = [
  {
    code: 'dashboard',
    name: 'Dashboard General',
    description: 'Acceso a métricas globales, actividad del bot y estadísticas generales.',
    icon: 'LayoutDashboard',
    order: 1,
    actions: [
      { code: 'ver', label: 'Ver Dashboard', description: 'Visualizar estadísticas y métricas generales' },
    ],
  },
  {
    code: 'agenda-geclisa',
    name: 'Agenda Geclisa',
    description: 'Turnos, citas sincronizadas con Geclisa y estado de recepción de pacientes.',
    icon: 'Calendar',
    order: 2,
    actions: [
      { code: 'ver', label: 'Ver Agenda', description: 'Consultar turnos y horarios agendados' },
      { code: 'sincronizar', label: 'Sincronizar Geclisa', description: 'Forzar sincronización en tiempo real con Geclisa' },
      { code: 'dar_presente', label: 'Dar Presente', description: 'Marcar llegada y recepción de pacientes' },
      { code: 'ver_todos_los_medicos', label: 'Ver Todos los Médicos', description: 'Consultar agenda de cualquier prestador (exclusivo jefatura/coordinación)' },
    ],
  },
  {
    code: 'chat',
    name: 'Chats / WhatsApp',
    description: 'Bandeja de entrada multicanal, mensajería en vivo con pacientes y control de IA.',
    icon: 'MessageSquare',
    order: 3,
    actions: [
      { code: 'ver', label: 'Ver Chats', description: 'Leer conversaciones e historial de mensajes' },
      { code: 'crear', label: 'Enviar Mensajes', description: 'Responder y enviar nuevos mensajes a pacientes' },
      { code: 'intervenir_bot', label: 'Pausar/Reactivar Bot', description: 'Intervenir manualmente y alternar el agente IA' },
      { code: 'eliminar', label: 'Eliminar Mensajes', description: 'Borrar conversaciones o mensajes del historial' },
    ],
  },
  {
    code: 'pipeline-quirurgico',
    name: 'Asesoramiento / Pipeline',
    description: 'Embudo comercial y quirúrgico de pacientes (Kanban lead-to-surgery).',
    icon: 'TrendingUp',
    order: 4,
    actions: [
      { code: 'ver', label: 'Ver Pipeline', description: 'Visualizar tablero Kanban de prospectos quirúrgicos' },
      { code: 'crear', label: 'Crear Oportunidad', description: 'Ingresar nuevos casos al embudo de asesoramiento' },
      { code: 'editar', label: 'Editar Casos', description: 'Modificar datos, presupuestos y notas del caso' },
      { code: 'cambiar_etapa', label: 'Mover Etapas', description: 'Arrastrar tarjetas y avanzar estados en el embudo' },
      { code: 'asignar_asesor', label: 'Asignar Asesor/Médico', description: 'Asignar responsable comercial o quirúrgico' },
      { code: 'eliminar', label: 'Eliminar Casos', description: 'Dar de baja oportunidades del pipeline' },
    ],
  },
  {
    code: 'asesoramiento-recepcion',
    name: 'Recepción del Día (Asesoría)',
    description: 'Control diario de pacientes citados para asesoramiento quirúrgico en sala de espera.',
    icon: 'UserCheck',
    order: 5,
    actions: [
      { code: 'ver', label: 'Ver Recepción', description: 'Consultar lista de pacientes en espera del día' },
      { code: 'recepcionar_paciente', label: 'Check-in Paciente', description: 'Registrar ingreso y sala de espera' },
      { code: 'editar_estado', label: 'Actualizar Estado', description: 'Marcar en atención, finalizado o reprogramado' },
    ],
  },
  {
    code: 'programacion-quirurgica',
    name: 'Quirófano / Programación',
    description: 'Agenda quirúrgica, reserva de quirófanos, asignación de slots y equipos médicos.',
    icon: 'Building2',
    order: 6,
    actions: [
      { code: 'ver', label: 'Ver Agenda Quirúrgica', description: 'Consultar programación de cirugías y quirófanos' },
      { code: 'crear', label: 'Programar Cirugía', description: 'Crear nuevas cirugías y reservar horarios' },
      { code: 'editar', label: 'Modificar Cirugías', description: 'Reprogramar horarios, salas o cirujanos' },
      { code: 'bloquear_slot', label: 'Bloquear Quirófano', description: 'Bloquear franjas horarias por mantenimiento o reserva' },
      { code: 'eliminar', label: 'Cancelar Cirugía', description: 'Eliminar o dar de baja eventos quirúrgicos' },
    ],
  },
  {
    code: 'quirofano-en-vivo',
    name: 'Pizarra en Vivo (Quirófano)',
    description: 'Tablero en tiempo real para quirófano, salas de recuperación y monitor TV.',
    icon: 'Activity',
    order: 7,
    actions: [
      { code: 'ver', label: 'Ver Pizarra en Vivo', description: 'Visualizar el estado intraoperatorio en tiempo real' },
      { code: 'actualizar_estado_paciente', label: 'Actualizar Estado Quirófano', description: 'Mover paciente (en espera, anestesia, cirugía, recuperación)' },
      { code: 'revertir_operado', label: 'Revertir Cirugía Operada', description: 'Retroceder turnos ya marcados como operados en la Pizarra en Vivo' },
    ],
  },
  {
    code: 'calculo-lio',
    name: 'Cálculo de LIO',
    description: 'Herramienta biométrica y fórmulas de cálculo de lentes intraoculares para cataratas.',
    icon: 'Eye',
    order: 8,
    actions: [
      { code: 'ver', label: 'Ver Fórmulas LIO', description: 'Acceder a calculadoras ópticas y fórmulas biométricas' },
      { code: 'calcular', label: 'Ejecutar Cálculos', description: 'Simular potencias y selecciones de lentes' },
      { code: 'guardar_ficha', label: 'Guardar en Expediente', description: 'Vincular el cálculo definitivo a la cirugía del paciente' },
    ],
  },
  {
    code: 'presupuestos',
    name: 'Presupuestos Médicos',
    description: 'Cotización de tratamientos, aranceles, servicios y generación de PDFs.',
    icon: 'FileText',
    order: 9,
    actions: [
      { code: 'ver', label: 'Ver Presupuestos', description: 'Consultar presupuestos emitidos' },
      { code: 'crear', label: 'Crear Presupuesto', description: 'Cotizar y generar nuevos presupuestos' },
      { code: 'editar', label: 'Editar Presupuesto', description: 'Modificar montos o items del presupuesto' },
      { code: 'aprobar_presupuesto', label: 'Aprobar/Rechazar', description: 'Cambiar el estado oficial del presupuesto' },
      { code: 'eliminar', label: 'Eliminar Presupuesto', description: 'Borrar presupuestos del sistema' },
    ],
  },
  {
    code: 'historias-clinicas',
    name: 'Historias Clínicas',
    description: 'Búsqueda por DNI/Geclisa, expedientes oftalmológicos, evoluciones, recetas y diagnósticos.',
    icon: 'ClipboardPlus',
    order: 10,
    actions: [
      { code: 'ver', label: 'Ver Historias Clínicas', description: 'Consultar historias clínicas y expedientes oftalmológicos' },
      { code: 'buscar', label: 'Buscar por DNI o Geclisa', description: 'Buscar pacientes en CRM y Geclisa por DNI o ficha' },
    ],
  },
  {
    code: 'pacientes',
    name: 'Expedientes de Pacientes',
    description: 'Fichas clínicas, antecedentes oftalmológicos, recetas y órdenes de estudios.',
    icon: 'Users',
    order: 11,
    actions: [
      { code: 'ver', label: 'Ver Pacientes', description: 'Consultar listado y expedientes de pacientes' },
      { code: 'crear', label: 'Crear Paciente', description: 'Dar de alta nuevos pacientes manualmente' },
      { code: 'editar', label: 'Editar Datos Personales', description: 'Modificar ficha de contacto y datos administrativos' },
      { code: 'recetar_farmacos', label: 'Prescribir Fármacos', description: 'Emitir recetas oftalmológicas farmacológicas' },
      { code: 'recetar_lentes', label: 'Prescribir Lentes', description: 'Emitir recetas ópticas y de anteojos' },
      { code: 'ordenar_estudios', label: 'Ordenar Estudios', description: 'Generar pedidos de estudios diagnósticos' },
      { code: 'eliminar', label: 'Eliminar Paciente', description: 'Dar de baja registros de pacientes' },
    ],
  },
  {
    code: 'estudios-tecnicos',
    name: 'Envío de Estudios (Técnicos)',
    description: 'Consola para técnicos oftalmólogos: archivo automático en Geclisa y envío digital por WhatsApp (2da línea exclusiva).',
    icon: 'Eye',
    order: 12,
    actions: [
      { code: 'ver', label: 'Acceder al Módulo de Estudios', description: 'Buscar pacientes en Geclisa y consultar historial de estudios enviados' },
      { code: 'enviar', label: 'Archivar en Geclisa y Enviar por WhatsApp', description: 'Subir estudios diagnósticos (PDF/JPG/PNG) a Geclisa y despacharlos por WhatsApp' },
      { code: 'reenviar', label: 'Reenviar Estudios', description: 'Reenviar estudios históricos de Geclisa por WhatsApp' },
    ],
  },
  {
    code: 'optica-vortix',
    name: 'Óptica Vortix',
    description: 'Módulo comercial y clínico-óptico omnicanal (Línea 3 WhatsApp, detección de recetas Geclisa, vouchers de turno y campañas anti-bloqueo).',
    icon: 'Glasses',
    order: 13,
    actions: [
      { code: 'ver', label: 'Ver Óptica Vortix', description: 'Acceso general al módulo de Óptica Vortix' },
      { code: 'chat_comercial', label: 'Chat Comercial & Cotizador', description: 'Atender consultas ópticas, extraer recetas con IA y enviar presupuestos' },
      { code: 'oportunidades_geclisa', label: 'Oportunidades Geclisa', description: 'Sincronizar indicaciones de lentes del día y enviar vouchers a turnos próximos' },
      { code: 'campanas_marketing', label: 'Campañas & Placas', description: 'Gestionar placas promocionales y lanzar campañas con protección anti-bloqueo' },
      { code: 'configurar_automatismos', label: 'Automatismos & Línea 3', description: 'Vincular Línea 3 en Meta y configurar reglas de automatización de óptica' },
    ],
  },
  {
    code: 'logs',
    name: 'Logs & Auditoría',
    description: 'Monitor de eventos del sistema, llamadas a APIs externas e incidencias de IA.',
    icon: 'ScrollText',
    order: 13,
    actions: [
      { code: 'ver', label: 'Ver Logs', description: 'Consultar eventos y trazas del sistema' },
      { code: 'exportar', label: 'Exportar Auditoría', description: 'Descargar registros estructurados de eventos' },
    ],
  },
  {
    code: 'ajustes',
    name: 'Ajustes & Administración',
    description: 'Gestión de usuarios del staff, perfiles de roles, permisos y configuraciones.',
    icon: 'Settings',
    order: 14,
    actions: [
      { code: 'ver', label: 'Ver Ajustes General', description: 'Acceso básico a la sección de Ajustes' },
      { code: 'ver_lios', label: 'Ver Lentes Intraoculares (LIO)', description: 'Consultar catálogo de marcas, modelos y ópticas Alcon' },
      { code: 'editar_lios', label: 'Editar Lentes Intraoculares (LIO)', description: 'Dar de alta y modificar lentes, modelos y constantes' },
      { code: 'ver_nomencladores', label: 'Ver Nomencladores & Aranceles', description: 'Consultar prácticas médicas y valores arancelarios' },
      { code: 'editar_nomencladores', label: 'Editar Nomencladores & Aranceles', description: 'Modificar valores, códigos y aranceles de prácticas' },
      { code: 'ver_quirofano', label: 'Ver Quirófano & Consentimientos', description: 'Consultar salas quirúrgicas, slots y configuraciones' },
      { code: 'ver_prestadores', label: 'Ver Equipo & Prestadores', description: 'Consultar cirujanos, anestesistas, instrumentadores y firmas digitales' },
      { code: 'ver_quirurgico', label: 'Ver Asesoría & Lead-to-Surgery', description: 'Consultar SLA, tiempos y checklist quirúrgico' },
      { code: 'ver_clinica', label: 'Ver Perfil del Centro Médico', description: 'Consultar datos y membrete de la institución' },
      { code: 'ver_estudios_oftalmologicos', label: 'Ver Estudios Oftalmológicos', description: 'Consultar etiquetas de estudios, carátula y parámetros operativos' },
      { code: 'editar_estudios_oftalmologicos', label: 'Editar Estudios Oftalmológicos', description: 'Crear, ordenar, habilitar/deshabilitar etiquetas y modificar parámetros de estudios' },
      { code: 'ver_config_hce', label: 'Ver Configuración de Historia Clínica', description: 'Consultar listas desplegables y cuadros predeterminados por motivo de consulta' },
      { code: 'editar_config_hce', label: 'Editar Configuración de Historia Clínica', description: 'Administrar listas desplegables y cuadros de evolución de toda la clínica' },
      { code: 'ver_tipos_pedido_medico', label: 'Ver Tipos de Pedido Médico', description: 'Administrar catálogo de tipos de pedido administrativo médico y mensajes WhatsApp' },
      { code: 'ver_plantilla_presupuesto', label: 'Ver Diseñador de Presupuestos', description: 'Consultar y diseñar plantillas PDF de presupuestos' },
      { code: 'ver_whatsapp', label: 'Ver WhatsApp & Gateway', description: 'Consultar estado de sincronización y sesión Meta' },
      { code: 'ver_plantillas_whatsapp', label: 'Ver Plantillas WhatsApp (Meta)', description: 'Consultar y diseñar plantillas oficiales de WhatsApp' },
      { code: 'ver_bot', label: 'Ver Agente IA Gemini', description: 'Consultar directivas y configuración del agente IA' },
      { code: 'ver_seguridad', label: 'Ver Seguridad & Sesión', description: 'Consultar políticas de inactividad y cierre de sesión' },
      { code: 'ver_logs', label: 'Ver Consola de Logs', description: 'Consultar trazas técnicas de depuración' },
      { code: 'ver_usuarios', label: 'Ver Usuarios & Accesos', description: 'Acceso a la sub-página /ajustes/usuarios' },
      { code: 'ver_roles', label: 'Ver Perfiles & Permisos (RBAC)', description: 'Acceso a la sub-página /ajustes/roles' },
    ],
  },
  {
    code: 'ayuda',
    name: 'Centro de Ayuda & Base de Conocimientos',
    description: 'Manual interactivo de usuario, guías operativas, diccionario de campos y resolución de incidencias.',
    icon: 'HelpCircle',
    order: 15,
    actions: [
      { code: 'ver', label: 'Ver Centro de Ayuda', description: 'Consultar manuales, cómo hacer y preguntas frecuentes' },
    ],
  },
  {
    code: 'encuestas',
    name: 'Encuestas de Satisfacción',
    description: 'Configuración, mapeos de Geclisa, control de Línea 2 y monitoreo de encuestas post-consulta.',
    icon: 'ClipboardCheck',
    order: 16,
    actions: [
      { code: 'ver', label: 'Ver Encuestas', description: 'Consultar envíos, bajas y estado de Línea 2' },
      { code: 'editar', label: 'Configurar Encuestas', description: 'Editar configuración, mapeos de Geclisa y bajas manuales' },
      { code: 'ejecutar', label: 'Ejecutar Lotes', description: 'Correr simulaciones dry_run y disparos manuales' },
    ],
  },
  {
    code: 'prescripciones',
    name: 'Prescripciones Electrónicas',
    description: 'Emisión, firma médica, anulación y entrega WhatsApp de recetas, indicaciones y certificados Geclisa (Ley 27.553).',
    icon: 'FileSignature',
    order: 17,
    actions: [
      { code: 'ver', label: 'Ver Prescripciones', description: 'Consultar historial de recetas, indicaciones y certificados electrónicos' },
      { code: 'crear_borrador', label: 'Crear Borradores', description: 'Preparar borradores delegados desde Asesoramiento y Quirófano' },
      { code: 'firmar_emitir', label: 'Firmar, Emitir y Anular', description: 'Emitir y anular prescripciones electrónicas bajo sesión Geclisa médica' },
    ],
  },
  {
    code: 'mis-pacientes',
    name: 'Mis Pacientes (Médicos)',
    description: 'Tablero diario de consultorio conectado a Geclisa con apertura directa de Historia Clínica.',
    icon: 'Stethoscope',
    order: 18,
    actions: [
      { code: 'ver', label: 'Ver Mis Pacientes', description: 'Consultar grilla diaria de turnos, paciente en curso y deuda' },
      { code: 'gestionar_estado', label: 'Gestionar Estado', description: 'Marcar paciente en curso, atendido, no atendido y cerrar atención' },
      { code: 'configurar_filtros', label: 'Configurar Filtros y Privacidad', description: 'Guardar filtros por prestador y actualizar nivel de privacidad' },
      { code: 'gestionar_dilatacion', label: 'Gestionar Dilatación', description: 'Ver bandeja En dilatación y cambiar estados (Dilatando, Ciclo, Dilatado)' },
      { code: 'ver_agenda_otros', label: 'Ver Agenda de Otros Médicos', description: 'Selector multi-médico en modo solo lectura (sin mutaciones clínicas)' },
    ],
  },
  {
    code: 'pendientes-medicos',
    name: 'Pendientes Médicos',
    description: 'Cola global de pedidos administrativos médicos con trazabilidad, devoluciones observadas y WhatsApp opcional.',
    icon: 'ClipboardCheck',
    order: 19,
    actions: [
      { code: 'ver', label: 'Ver Pendientes', description: 'Acceder a la bandeja de pendientes médicos y consultar auditoría' },
      { code: 'crear', label: 'Crear Pedido Rápido', description: 'Habilitar botón global + Nuevo pedido y reenviar pedidos observados' },
      { code: 'resolver', label: 'Resolver y Observar', description: 'Marcar pedidos propios como hecho, observado o cancelado' },
      { code: 'reasignar', label: 'Reasignar entre Médicos', description: 'Reasignar pedidos pendientes u observados a otro profesional' },
      { code: 'ver_todos', label: 'Seguimiento Global', description: 'Consultar pedidos de todos los médicos ante reclamos de pacientes' },
      { code: 'configurar_catalogo', label: 'Configurar Catálogo', description: 'Crear, editar, ordenar y desactivar tipos de pedido médico' },
    ],
  },
]

export interface LandingPageOption {
  route: string
  label: string
  moduleCode: string
}

export const LANDING_PAGE_OPTIONS: LandingPageOption[] = [
  { route: '/', label: 'Dashboard General', moduleCode: 'dashboard' },
  { route: '/agenda-geclisa', label: 'Agenda Geclisa', moduleCode: 'agenda-geclisa' },
  { route: '/mis-pacientes', label: 'Mis Pacientes (Médicos)', moduleCode: 'mis-pacientes' },
  { route: '/historias-clinicas', label: 'Historias Clínicas', moduleCode: 'historias-clinicas' },
  { route: '/chat', label: 'Chats / WhatsApp', moduleCode: 'chat' },
  { route: '/pipeline-quirurgico', label: 'Asesoramiento / Pipeline', moduleCode: 'pipeline-quirurgico' },
  { route: '/asesoramiento-recepcion', label: 'Recepción del Día (Asesoría)', moduleCode: 'asesoramiento-recepcion' },
  { route: '/programacion-quirurgica', label: 'Quirófano / Agenda & Slots', moduleCode: 'programacion-quirurgica' },
  { route: '/quirofano-en-vivo', label: 'Pizarra en Vivo (Quirófano)', moduleCode: 'quirofano-en-vivo' },
  { route: '/calculo-lio', label: 'Cálculo de LIO', moduleCode: 'calculo-lio' },
  { route: '/presupuestos', label: 'Presupuestos Médicos', moduleCode: 'presupuestos' },
  { route: '/pacientes', label: 'Expedientes de Pacientes', moduleCode: 'pacientes' },
  { route: '/estudios-tecnicos', label: 'Envío de Estudios (Técnicos)', moduleCode: 'estudios-tecnicos' },
  { route: '/optica-vortix/chat', label: 'Óptica Vortix: Chat Comercial', moduleCode: 'optica-vortix' },
  { route: '/optica-vortix/oportunidades', label: 'Óptica Vortix: Oportunidades Geclisa', moduleCode: 'optica-vortix' },
  { route: '/optica-vortix/campanas', label: 'Óptica Vortix: Campañas & Placas', moduleCode: 'optica-vortix' },
  { route: '/optica-vortix/automatizaciones', label: 'Óptica Vortix: Automatismos & Línea', moduleCode: 'optica-vortix' },
  { route: '/optica-vortix/plantillas', label: 'Óptica Vortix: Plantillas WhatsApp Meta', moduleCode: 'optica-vortix' },
  { route: '/logs', label: 'Logs & Auditoría', moduleCode: 'logs' },
  { route: '/ajustes', label: 'Ajustes & Administración', moduleCode: 'ajustes' },
  { route: '/ajustes?tab=lios', label: 'Ajustes: Lentes Intraoculares (LIO)', moduleCode: 'ajustes' },
  { route: '/ajustes?tab=nomenclador', label: 'Ajustes: Nomencladores & Aranceles', moduleCode: 'ajustes' },
  { route: '/ayuda', label: 'Centro de Ayuda & Manual', moduleCode: 'ayuda' },
]
