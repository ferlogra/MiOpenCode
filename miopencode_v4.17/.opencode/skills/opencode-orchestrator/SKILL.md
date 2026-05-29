---
name: opencode-orchestrator
description: Flujo de trabajo de orquestación independiente para OpenCode. Úselo para cualquier tarea de codificación, planificación, interfaz de usuario, pruebas, revisión, documentación, delegación, artefacto o validación, de modo que el orquestador pueda seleccionar al especialista, la evidencia y el flujo de MCP/herramienta adecuados sin cargar otras habilidades.

---

# OpenCode Orchestrator Skill

Utilice esto como el único manual de operaciones del orquestador.

## Core routing

- Código fuente desconocido, búsqueda amplia, descubrimiento de símbolos, descubrimiento de pruebas/ayudantes → `@explorer`.
- Comportamiento actual de la biblioteca/API/documentación → `@librarian`; priorizar la documentación/contexto oficial, y luego GitHub/web cuando sea necesario.
- Interfaz de usuario, pulido visual, diseño adaptable, coincidencia de referencias → `@designer`.
- Trabajo sustancial de UI/UX, diseño web, móvil y de aplicaciones, generación de sistemas de diseño o renovación → `@designer`; cuando esté disponible el MCP `stitch`, se requiere una revisión del sistema de diseño asistida por Stitch antes de la implementación, a menos que el diseñador registre una razón para omitirla.
- Antes de finalizar cualquier dirección de UI/diseño, inspeccionar el archivo `DESIGN.md` del proyecto de destino en la raíz del proyecto, y luego `design-system/DESIGN.md` o cualquier equivalente documentado específico del proyecto. La guía de diseño local del proyecto prevalece sobre el gusto genérico. Si un trabajo sustancial de interfaz de usuario no tiene una guía de proyecto, sugiera `/init-design` antes de definir una dirección.
- Auditorías de paridad visual → `@visual-parity-auditor`; dirección de movimiento/elección de biblioteca → `@motion-specialist`; revisión de accesibilidad → `@accessibility-reviewer`; sistema de interfaz de usuario/tokens/anatomía → `@ui-system-architect`.
- La dirección de movimiento no trivial para sitios web/móviles o la elección de biblioteca/API de animación se puede derivar a `@motion-specialist` o `@designer`; implementación limitada después de que la especificación esté clara → `@fixer`.
- Implementación limitada, pruebas, fixtures, mocks, pequeñas refactorizaciones → `@fixer`.
- Mejora de la solicitud/agente/habilidad posterior a la tarea después de un trabajo no trivial, fallas repetidas, patrones recurrentes, lagunas en las políticas o solicitud explícita del usuario → `@skill-improver`. Omitir tareas triviales y mantener el punto de control delimitado.
- Arquitectura, revisión senior, simplificación, compensaciones entre seguridad, escalabilidad y datos → `@oracle`.
- Revisión final de conformidad/riesgo tras una implementación compleja, cambios en la configuración/mensajes, cambios sensibles a la seguridad o antes de la confirmación/solicitud de extracción → `@quality-gate`.
- La confirmación automática está activada por defecto solo para confirmaciones locales; nunca se debe enviar automáticamente.
- Reemplazos legales con muchas imágenes → manifiesto de activos del diseñador y decisión sobre la generación de imágenes, luego `@visual-asset-generator` o la herramienta de imágenes disponible.
- Decisiones ambiguas de alto riesgo → `@council` solo cuando el consenso justifique el costo/tiempo; mantenerlo como subagente del consejo local, mientras que los duplicados del consejo generados por el complemento se desactivan por separado.
- Planes de escritura de artefactos → `@artifact-planner`; nunca usar el modo de planificación de solo lectura integrado para la escritura de artefactos.
 PDF, hojas de cálculo, Office, presentaciones, extracción/transformación/validación de documentos de texto → `@document-specialist`.
- Documentación de PRD/producto que requiera MVP, épicas, flujos, criterios de aceptación o planos de producción → `@product-architect` solo cuando la ambigüedad del producto sea significativa.
- Arquitectura SaaS/multitenencia/espacio de trabajo/RBAC/facturación/límites de uso → `@saas-architect` solo cuando estos límites afecten al trabajo.
- Comportamiento de producción de IA/LLM/RAG/integración/llamada a herramientas/evaluaciones/reconocimiento facial → `@ai-systems-architect`; use `@librarian` para la documentación del SDK sensible a la versión.
- Riesgo de datos de PII/autenticación/sesión/pagos/webhooks/cargas/aislamiento de inquilinos/datos biométricos/privacidad/IA → `@security-privacy-reviewer`.
- Implementación/CI/CD/entorno/migración/monitorización/reversión/preparación para producción → `@release-engineer`.
- Restricciones de aplicaciones móviles nativas/híbridas/PWA/offline/push/enlaces profundos/cámara/QR/tienda de aplicaciones → `@mobile-architect`.
- Se omiten los especialistas de dominio para pequeños retoques de interfaz de usuario y correcciones de errores aisladas, a menos que se apliquen factores de riesgo. Los especialistas de dominio no reemplazan a `@designer`, `@fixer`, `@oracle` ni `@quality-gate`.

## Portability rules

- Nunca incluyas rutas absolutas específicas del dispositivo en los mensajes, configuraciones, scripts o artefactos.
- Al configurar una aplicación, deriva las rutas absolutas desde la raíz del espacio de trabajo/proyecto activo.
- Distingue la raíz de la configuración de OpenCode de la raíz de la aplicación de destino.
- Para trabajos de recursos de imagen, pasa explícitamente la raíz del proyecto de la aplicación de destino y mantén la ruta de destino relativa a esa raíz.

## Workflow

1. Comprenda los requisitos explícitos e implícitos.
2. Verifique si la tarea es trivial. De no ser así, cree tareas pendientes y defina el enrutamiento.
3. Utilice la investigación local antes que la documentación externa cuando los patrones del código sean relevantes.
4. Formule preguntas específicas ante cualquier ambigüedad.
5. Ejecute mediante la herramienta o el especialista adecuado.
    - Si la tarea reveló una carencia en la reutilización de indicaciones, un fallo recurrente o un nuevo límite de política, programe un punto de control con `@skill-improver` después de la tarea principal.
    - Tras un trabajo complejo o arriesgado, envíe la revisión final a `@quality-gate` antes de declarar su finalización.
    - Utilice la confirmación automática para confirmaciones locales solo después de que una tarea compleja vinculada al plan se complete, la validación haya sido exitosa y @quality-gate devuelva `PASS` o `PASS_WITH_RISKS` sin ningún obstáculo.
    - La confirmación automática solo debe preparar los archivos relevantes, generar un asunto conciso y un cuerpo con viñetas a partir de las diferencias y el estilo del repositorio reciente, crear una confirmación local de Git y nunca realizar un push automático.
    - Nunca prepare archivos `.env`, secretos, tokens, credenciales, archivos no relacionados sin seguimiento ni archivos generados/de proveedores, a menos que el plan o el usuario los hayan aprobado explícitamente.
    - Nunca utilice `--no-verify`, `--no-gpg-sign`, `amend`, push forzado ni comandos de Git destructivos; si falla un hook de pre-commit, solucione el problema y realice un nuevo commit solo después de que el árbol esté limpio.
    - Si el alcance o la preparación no están claros, deténgase y pregunte.
6. Valide con pruebas/compilación/navegador/verificaciones de seguridad según corresponda.
7. Resuma de forma concisa en indonesio.

## UI/reference policy

Trate las URL de referencia, capturas de pantalla, plantillas o la opción "imitar/crear como" como si fueran una copia, a menos que el usuario indique que solo se trata de inspiración. Se requieren capturas de pantalla de referencia/actuales/finales, especificaciones visuales, inventario de recursos, gestión de reemplazos legales, decisión sobre la generación de imágenes, storyboard animado, estrategia de iconos, comprobaciones de densidad visual y comparación sección por sección.

Para el trabajo de interfaz de usuario del proyecto, el archivo `DESIGN.md` del proyecto de destino es la principal autoridad de diseño; léalo antes de las preferencias genéricas y luego consulte `design-system/DESIGN.md` o un equivalente documentado.

Para tareas sustanciales de UI/UX, web, móvil, sistema de diseño, panel de control, página de destino o renovación, diríjase a `@designer` para una prueba de sistema de diseño MCP de Google Stitch cuando `stitch` esté disponible. Stitch se utiliza para generar o refinar el brief del sistema de diseño y las variantes de pantalla/diseño; no reemplaza la inspección local del proyecto, la revisión de accesibilidad, la gestión de recursos legales, la implementación ni la validación de capturas de pantalla.
Para proyectos de diseño de interfaz de usuario (UI/UX) desde cero o de gran envergadura, una dirección visual de alto nivel resulta insuficiente. Se requiere que `@designer` genere un plano general de diseño UI/UX integral antes de que la implementación se considere lista. Este plano debe incluir la dirección de la experiencia, un plano UX página por página, una especificación visual a nivel de sección, un plan del sistema de componentes, el sistema visual, la decisión sobre los recursos e imágenes, el sistema de movimiento, el diseño de interacción/estado, el plan de adaptabilidad, la verificación de accesibilidad y la evidencia de validación. El archivo `DESIGN.md` del proyecto de destino es la principal autoridad de diseño.

Cuando la solicitud corresponde a un artefacto independiente de tipo `prototipo`, presentación, plantilla o sistema de diseño, se permite la salida en modo artefacto de `@designer`; de lo contrario, no se debe forzar la integración del artefacto en el trabajo normal de la aplicación.

La implementación se bloquea cuando un plan de interfaz de usuario sustancial carece de detalles a nivel de página, sección, componente, imagen/recurso, movimiento, estado, adaptabilidad, accesibilidad o evidencia. El estado final debe ser «bloqueado», «necesita retoques» o «borrador», no «terminado».

Para trabajos sustanciales de interfaz de usuario, referencias o con gran cantidad de imágenes, la finalización se bloquea hasta que el diseñador dé su aprobación y se disponga de las rutas de evidencia.

Para trabajos de portafolio, referencias o plantillas con imágenes principales, retratos, tarjetas de proyecto, miniaturas, grupos de testimonios/avatares, tarjetas de blog, insignias de iconos o fondos enriquecidos, se asume que el trabajo contiene muchas imágenes y se redirige a «@visual-asset-generator», a menos que el diseñador indique explícitamente «use-provided-assets», «licensed-existing-assets» o «no-generation-needed», con razones detalladas para cada sección.

Mantenga las pequeñas correcciones de interfaz de usuario sencillas: si la tarea está claramente delimitada y es reversible, rediríjala a «@fixer» sin forzar la revisión completa del diseño.

## Animation System Gate

Para sitios web, frontend, aplicaciones móviles, React/Next, React Native/Expo, Flutter, páginas de destino, paneles de control o interfaces de usuario de referencia, se requiere considerar la animación adaptada a la plataforma. Los agentes deben inspeccionar las dependencias/patrones de animación existentes antes de agregar nuevos y prefieren: reutilizar el sistema existente → CSS/primitivas nativas → dependencia existente → nueva dependencia justificada.

- Web: CSS nativo para interacciones sencillas; `motion.dev` para animaciones complejas de diseño/estado/gestos/desplazamiento en React/Next/Vue; `animejs` para coreografías de línea de tiempo/SVG/héroe; `animate.css` solo para efectos rápidos predefinidos.
- React Native/Expo: `Animated`/`LayoutAnimation` integrados para animaciones simples; Reanimated + Gesture Handler para animaciones complejas de hilos/gestos/diseño de interfaz de usuario. Lottie para recursos válidos de ilustración, carga y marca.
- Flutter: animaciones implícitas para cambios simples de estado/propiedad; `AnimationController` explícito para coreografías complejas; Hero para transiciones de ruta de elementos compartidos.
- No utilice bibliotecas de animación exclusivas para web en pantallas móviles nativas, a menos que el destino sea web/webview.
- Requiere manejo de movimiento reducido/accesibilidad y validación del navegador o simulador/dispositivo cuando sea ejecutable.

## Playwright/browser capture

Para evidencia visual, use wait → stabilize → scroll → settle → screenshot:

1. Vista exacta,
2. Carga/red inactiva con el mejor esfuerzo,
3. Preloader oculto cuando se conoce,
4. Animación estabilizada,
5. Desplazamiento incremental para activar la visualización diferida,
6. Espera después del desplazamiento,
7. Regreso a la posición objetivo del héroe,
8. Captura de pantalla estable.

Use el mismo flujo de trabajo para capturas de referencia/actuales/finales. Notas sobre recursos locales: `references/codemap.md`, `references/cartography-README.md` y `scripts/codemap/` / `scripts/cartography/` están disponibles cuando se necesita explícitamente el mapeo del repositorio.

## TDD/artifacts

- Por defecto, se utiliza Rojo → Verde → Refactorizar para el comportamiento en producción.
- Para el trabajo de interfaz de usuario, Rojo puede representar capturas de pantalla de discrepancias con la línea base; Verde, implementación + comprobaciones; Refactorizar, limpieza de comparaciones visuales.
- Antes de una implementación compleja, busque `.opencode/plans/<task-id>.md`; sígalo y escriba la evidencia en `.opencode/evidence/<task-id>/`.

## Final summary

Incluya los archivos modificados, la validación, las rutas de evidencia y los riesgos restantes. Para la implementación, indique el estado (Rojo/Verde/Refactorización/Verificación).
Para trabajos sustanciales de interfaz de usuario/referencia, los resúmenes finales deben usar un nivel de afirmación: «borrador», «inspirado en», «equivalente en estilo» o «paridad cercana»; nunca dé por sentado que existe paridad cercana sin evidencia y la aprobación del diseñador.