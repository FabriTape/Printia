---
name: ui-design-principles
description: >-
  Guía de diseño visual intencional, jerarquía tipográfica, microcopy claro y ergonomía UX
  para interfaces de escritorio limpias y sin plantillas genéricas. Importada y adaptada
  de anthropics/skills (frontend-design) y reglas de DPI de tkinter-desktop para Printia.
---

# Principios de Diseño UI/UX Intencional para Escritorio

Usar esta skill al diseñar pantallas, diálogos, componentes, iconos, tutoriales o flujos de usuario en **Printia**.

## 1. Identidad Visual Anclada al Producto ("Lienzo & Paleta Pastel")

Evitar tanto el aspecto gris crudo de X11/Motif de los años 90 como las plantillas SaaS recargadas de sombras y gradientes. Printia es una herramienta de escritorio honesta, silenciosa y rápida (*"Print, Scan & Tools. Nothing Else."*):

- **Anclaje al Logo**: Toda decisión cromática deriva de la paleta de madera y los 5 pocillos de pintura del logo oficial (consultá `DESIGN.md` en la raíz del repositorio).
- **Jerarquía por Superficie Limpia, no por Sombras Pesadas**:
  - Lienzo base claro (`#F8FAFC`) + tarjetas blancas (`#FFFFFF`) delimitadas por bordes suaves de `1px` (`#E4EAF1`) y esquinas redondeadas moderadas (`10–12px`).
  - Un solo acento protagonista por vista según la tarea activa: **Turquesa Pastel** en Escaneo, **Azul Cielo Pastel** en Impresión, **Ámbar Pastel** en Herramientas/Perfiles, y **Coral Pastel** exclusivamente para acciones destructivas o alertas.

## 2. Tipografía y Reglas de Escalado DPI en Linux (Tkinter / Qt)

- **Máximo dos familias tipográficas**:
  - Interfaz: Sans-serif limpia del sistema (`Inter`, `Cantarell`, `Noto Sans` o `DejaVu Sans`).
  - Registros técnicos (SANE/CUPS): Monoespaciada (`JetBrains Mono`, `DejaVu Sans Mono`, `Monospace` 9pt), colapsable para no intimidar a usuarios no técnicos.
- **Regla estricta de altura de fila (`rowheight`)**:
  - En `ttk.Treeview` o listas (colas de impresión, perfiles, páginas), nunca dejar el `rowheight=20` por defecto (diseñado para 96 DPI antiguos, corta texto en pantallas HiDPI).
  - Calcular dinámicamente con `tk.font.Font.metrics("linespace") + 12` para lograr respiración visual cómoda.
- **Prohibido en `ttk`**:
  - No pasar `bg=` o `fg=` directo a widgets `ttk.*` (falla con `unknown option`); centralizar absolutamente todos los estilos en una clase `PrintiaTheme(ttk.Style)` basada en el motor `"clam"`.

## 3. Microcopy Directo y Sin Vueltas

- **Verbos de acción concretos**: El botón debe decir exactamente qué ocurre al pulsarlo: *"Escanear página"*, *"Guardar PDF (3 págs)"*, *"Destrabar cola"*, *"Imprimir doble faz"* — nunca *"Enviar"*, *"Ejecutar"* o *"OK"*.
- **Consistencia nominal**: Si la función se llama *"Perfiles rápidos"*, mantener ese mismo nombre en botones, tooltips y tutoriales.
- **Estados vacíos y errores accionables**:
  - Los errores no piden disculpas vagas; indican qué pasó y qué botón tocar para resolverlo (ej.: *"No se encontró el escáner. Verificá el cable USB o pulsá 'Detectar'."*).
  - La vista previa vacía invita a la acción sobre un fondo piedra claro (`#EEF2F6`), nunca un recuadro negro intimidante.

## 4. Movimiento y Ayuda No Intrusiva

- Cero animaciones decorativas continuas que consuman ciclos de CPU o batería en segundo plano.
- Los tutoriales jamás deben bloquear al usuario experto: ofrecer siempre cierre inmediato (`Saltar` / `Esc`) en el onboarding inicial, y encapsular la ayuda de funciones secundarias detrás de botones `?` contextuales a demanda.
