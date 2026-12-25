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

- **Sobriedad en iconografía**: Los iconos/emojis se reservan **únicamente** para identificar las tres pestañas principales de módulo (`📄 Escanear`, `🖨️ Imprimir`, `🛠️ Herramientas`). El resto de los botones, perfiles, estados y títulos de ayuda usan texto limpio sin emojis para evitar ruido visual y problemas de alineación tipográfica en Linux.
- **Selector Desplegable de Perfiles (`Combobox`)**: En lugar de filas de botones que se desbordan al agregar perfiles, la barra superior utiliza una **lista desplegable amplia** con perfiles de fábrica enfocados en tamaños de hoja reales (*A4 Estándar*, *A4 Factura Gris 150 DPI*, *A4 B&N*, *Oficio/Legal*, *Carta/Letter*, *A5 Recibo*, *B5 Libro*, *A6/DNI*, *Foto 10×15 cm*, *Foto 13×18 cm*, *Cama completa*) seguida de los perfiles guardados por el usuario, junto a los botones `Guardar actual` y `Eliminar`.

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│  Printia              [ 📄 Escanear ]  [ 🖨️ Imprimir ]  [ 🛠️ Herramientas ]  │
├──────────────────────────────────────────────────────────────────────────────┤
│  Perfil: [ A4 (210×297 mm) — Documento estándar (Color, 300 DPI) ▼ ] [Guardar] [?] │
├───────────────────────────────────────────────┬──────────────────────────────┤
│  Tarjeta 1: Dispositivo (Conectado)           │  Vista Previa                │
│  [ HP Deskjet 3540 (USB)       ▼ ] [Detectar] │  ┌────────────────────────┐  │
│                                               │  │                        │  │
│  Tarjeta 2: Parámetros                   [?]  │  │      Hoja A4           │  │
│  Color: [Color ▼]       DPI: [300 ▼]          │  │    sobre fondo         │  │
│  Tamaño: [A4 ▼]         Escala: [100 %]       │  │   #EEF2F6 limpio       │  │
│                                               │  │                        │  │
│  Tarjeta 3: Archivo de salida            [?]  │  └────────────────────────┘  │
│  Formato: [PDF Multipágina ▼] [✓] Abrir       │  [Rotar -90°] [Rotar +90°]   │
│  Carpeta: [~/Documentos/escaneo    ] [Elegir] │  [Descartar última página]   │
│                                               │                              │
│  [ Escanear página ]  [ Guardar PDF (3) ]     │  ▸ Registro técnico (oculto) │
└───────────────────────────────────────────────┴──────────────────────────────┘
```

### Patrón de Tutoriales en Dos Niveles
1. **Tutorial Principal en Segunda Ventana Flotante (`tk.Toplevel` con resalto sincronizado)**:
   - Al abrir por primera vez (`first_run_completed: false` en `~/.config/printia/settings.json`, o al pulsar `Tutorial inicial`), se abre una segunda ventana compacta titulada **"Recorrido inicial de Printia"** (`transient`, no bloqueante) para no deformar ni empujar los paneles de la ventana principal.
   - Orden del recorrido (5 pasos): **1. Dispositivo → 2. Lista desplegable de perfiles → 3. Módulos principales → 4. Vista previa y rotación → 5. Parámetros y botones de ayuda (`?`)** (cerrando el recorrido con la explicación de cómo pedir ayuda puntual en el resto del programa).
   - En cada paso (`Anterior` / `Siguiente` / `Saltar`), la tarjeta correspondiente de la ventana principal cambia temporalmente su contorno a un **borde resaltado de `2–3 px` (`#245DC1`) y fondo pastel suave (`#F4F8FF`)**, con **0 MB extra de RAM**. Al cerrar la ventana, todos los bordes vuelven a su estado normal.
2. **Ayudas Secundarias bajo demanda (`?`) con títulos directos y resalto azul**:
   - Cada sección o herramienta específica incluye un botón circular `?` en tono ámbar pastel (`#FEF6DF`).
   - Al pulsarlo, **resalta en azul (`#245DC1` / `#F4F8FF`) la sección correspondiente** igual que el tutorial principal mientras la explicación esté abierta, y quita el resalto al cerrarla.
   - El encabezado lleva directamente el nombre de la función (por ejemplo: **"Perfiles personalizados"**, **"Parámetros de escaneo"**, **"Archivo de salida y cola multipágina"**), sin prefijos redundantes ni emojis.
