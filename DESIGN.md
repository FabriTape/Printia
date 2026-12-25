# Sistema de Diseño de Printia — *"Lienzo & Paleta Pastel"*

> **"PRINT, SCAN & TOOLS. NOTHING ELSE."**
> Estética luminosa, amable y silenciosa inspirada directamente en el logo oficial de Printia, diseñada para consumir **menos de 45 MB de RAM** en escritorio Linux.

---

## 1. Filosofía Visual y Presupuesto de Memoria

Las utilidades de impresoras tradicionales sufren de dos extremos: o son interfaces grises y crípticas de los años 90 (`xsane`, diálogos CUPS crudos), o son suites propietarias de 600 MB llenas de telemetría, cuentas obligatorias y procesos residentes.

**Printia** adopta una identidad de **atelier limpio**:
- **Fondo claro tipo papel/lienzo** con tarjetas blancas de **bordes suaves redondeados (`10–12px`)** y trazos finos (`1px`), eliminando sombras difusas pesadas.
- **Codificación pastel funcional**: los **4 colores de pintura** de la paleta de madera del logo identifican cada módulo de un vistazo sin cansar la vista.
- **Ultra bajo consumo de RAM (~32–45 MB RSS)**:
  - Sin navegadores embebidos (cero Electron / WebEngine).
  - Implementable directamente sobre **`tkinter.ttk` (motor `"clam"`) + primitivas redondeadas 9-slice en caché con `Pillow`** (~15 KB de texturas reutilizables en memoria), o bien con `QtWidgets` puro + QSS si en el futuro se requiere renderizado vectorial avanzado.

---

## 2. Paleta de Colores (Extraída del Logo Oficial)

### Superficies y Tinta Base
| Token | Hex | Origen / Uso |
| :--- | :--- | :--- |
| `bg.canvas` | `#F8FAFC` | Fondo general de la ventana (blanco alabastro fresco, separa las tarjetas blancas). |
| `bg.card` | `#FFFFFF` | Tarjetas de controles, barra superior y paneles principales. |
| `bg.preview` | `#EEF2F6` | Mesa de vista previa de hojas (reemplaza el `#222222` oscuro por un gris piedra pastel donde la hoja blanca resalta como papel real). |
| `bg.wood_soft` | `#F7F1E8` | Crema madera pastel (inspirado en la madera de la paleta del logo) para la barra de **Perfiles Rápidos** y popovers de **Tutorial**. |
| `border.subtle` | `#E2E8F0` | Bordes suaves de `1px` para contenedores y tarjetas. |
| `border.wood` | `#E3D2BE` | Borde cálido suave para tarjetas de perfiles o ayuda. |
| `text.primary` | `#131F3A` | **Azul Marino Pincel** (tomado exacto de las letras *"Printia"* y el mango del pincel). Máxima legibilidad sin la dureza del negro puro. |
| `text.secondary` | `#5A6B82` | Etiquetas secundarias, rangos de hardware y metadatos de resolución. |

### Acentos Pasteles por Módulo (Los 4 Pocillos del Logo)
| Módulo / Rol | Fondo Pastel | Borde Suave | Acento / Texto Activo | Uso en la Interfaz |
| :--- | :--- | :--- | :--- | :--- |
| **Escaneo** *(Turquesa)* | `#E3F6F5` | `#9FE0DD` | `#148585` | Pestaña *Escanear*, botón principal de escaneo, indicador de conexión SANE activa. |
| **Impresión** *(Azul Cielo)* | `#E6F0FD` | `#A9C8F7` | `#245DC1` | Pestaña *Imprimir*, botón de envío a CUPS, vista de paginado/dúplex. |
| **Herramientas & Perfiles** *(Ámbar/Ocre)* | `#FEF6DF` | `#F2D488` | `#B78112` | Pestaña *Herramientas*, chips de perfiles favoritos y botones `?` de tutoriales. |
| **Alertas / Destructivo** *(Coral)* | `#FDECE9` | `#F4B6AD` | `#D44D42` | *Cancelar escaneo*, *Descartar página*, *Purgar cola trabada* o avisos de falta de papel/tinta. |
| **Estado Conectado** *(Verde Salvia)* | `#E6F7ED` | `#A3DFBE` | `#238649` | Píldora de estado `"● Conectado (sesión persistente)"`. |

---

## 3. Tipografía y Espaciado

- **Fuente de Interfaz**: `Inter`, `Cantarell` o `Noto Sans` (fallback automático a `Sans` del sistema Linux).
  - Título de sección: `11 pt Bold` en `#131F3A`.
  - Controles y botones: `10 pt Regular / Medium`.
  - Micro-etiquetas y ayudas: `9 pt Regular` en `#5A6B82`.
- **Fuente de Registro Técnico**: `JetBrains Mono` / `DejaVu Sans Mono` `9 pt` dentro de un acordeón colapsable (`▸ Registro técnico SANE / CUPS`) para mantener la pantalla despejada por defecto.
- **Geometría**:
  - Radio de borde en tarjetas: `12 px`.
  - Radio de borde en botones, entradas y chips de perfil: `8 px`.
  - Padding interno de tarjetas: `14–16 px`; separación entre tarjetas: `10–12 px`.

---

## 4. Arquitectura de Navegación y UX

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ [🎨 Printia]   [ 🖨️ Imprimir ]  [ 📄 Escanear ]  [ 🛠️ Herramientas ]   [🎓 Tour] │
├──────────────────────────────────────────────────────────────────────────────┤
│ ⭐ Perfiles: [🪪 DNI 300dpi] [🧾 Factura B&N] [🖼️ Foto 600dpi] [+ Guardar perfil]│
├───────────────────────────────────────────────┬──────────────────────────────┤
│   Tarjeta 1: Dispositivo (Píldora Conectado)   │  Mesa de Luz / Vista Previa  │
│  [ HP Deskjet 3540 (USB)       ▼ ] [Detectar] │  ┌────────────────────────┐  │
│                                               │  │                        │  │
│  Tarjeta 2: Parámetros                   [?]  │  │      Hoja A4           │  │
│  Color: [Color ▼]       DPI: [300 ▼]          │  │    sobre fondo         │  │
│  Tamaño: [A4 ▼]         Escala: [100 %]       │  │   #EEF2F6 limpio       │  │
│                                               │  │                        │  │
│  Tarjeta 3: Salida                       [?]  │  └────────────────────────┘  │
│  Formato: [PDF Multipágina ▼] [✓] Abrir       │   [↺ -90°] [↻ +90°] [🗑️]     │
│  Carpeta: [~/Documentos/escaneo    ] [Elegir] │   Páginas: [1] [2] [3]       │
│                                               │                              │
│  [   📄 Escanear página   ] [💾 Guardar (3)]  │  ▸ Registro técnico (oculto) │
└───────────────────────────────────────────────┴──────────────────────────────┘
```

### Patrón de Tutoriales en Dos Niveles
1. **Onboarding Inicial (4 pasos al abrir por primera vez)**:
   - Se muestra automáticamente solo cuando `first_run_completed` es `false` en `~/.config/printia/settings.json`.
   - Explica únicamente los 4 pilares principales (Equipo persistente → Perfiles de 1 clic → Módulos Escanear/Imprimir/Herramientas → Vista previa y guardado) con botón **"Saltar tour"** siempre accesible.
2. **Micro-Tutoriales Secundarios bajo demanda (`?`)**:
   - Cada tarjeta o herramienta específica (ej. *Fotocopia DNI doble cara*, *Impresión Folleto/N-up*, *Área personalizada en mm*, *Destrabar cola CUPS*) incluye un pequeño botón circular `?` en tono ámbar pastel (`#FEF6DF`).
   - Al hacer clic, despliega un popover liviano con 2 o 3 pasos concretos para esa herramienta puntual y se destruye al cerrarse (`0 KB` retenidos en RAM).
