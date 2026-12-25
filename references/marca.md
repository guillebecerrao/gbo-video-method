# Marca — design tokens para video (plantilla)

La marca de cada creador vive en su **perfil local** (`<perfil>/marca.md`), no aquí. Este archivo
explica qué tokens necesita el video y cómo mantenerlos sincronizados. Si el perfil no tiene
`marca.md`, proponer crearlo copiando la tabla de abajo (⏸ el creador completa o aprueba los valores).

## Fuente de verdad
Lo ideal es que la marca tenga un manual propio (un artifact, un PDF, un archivo CSS de tokens,
un design system). El `marca.md` del perfil es una **copia de trabajo para video** y
`remotion/src/theme.ts` es la copia que usa el render. El perfil indica dónde está la fuente.

## Sincronizar (inicio de la fase 7, o cuando el creador diga que cambió la marca)
1. Leer la fuente de verdad que indica el perfil.
2. Comparar con el `marca.md` del perfil. Si nada cambió, seguir.
3. Si cambió: mostrar el diff (⏸), y con el OK actualizar `marca.md` del perfil y
   `remotion/src/theme.ts`.

## Tokens que usa el video

| Rol | Uso en video | Valor neutro de la plantilla |
|---|---|---|
| Superficie / papel | Burbuja de subtítulos (~95%), paneles, tarjetas | `#F8F9FA` |
| Texto / tinta | Texto principal. Evitar negro puro | `#18181B` |
| Texto secundario | Cargo del lower third, kickers | `#6B7280` |
| Línea | Bordes de tarjetas inactivas | `rgba(24,24,27,0.14)` |
| Acento | Énfasis en subtítulos, íconos, borde activo, títulos | `#3B5BDB` |
| Acción | SOLO el CTA. Nada más lo usa | `#F5A524` |
| Acentos extra (opcional) | Reservados; usar con moderación | los que defina tu marca |

| Voz tipográfica | Uso en video | Ejemplo |
|---|---|---|
| Sans (el sistema) | Subtítulos (700), nombres (800), kickers (600, espaciado, mayúsculas) | Inter |
| Serif (la voz) | Tarjetas de título, citas | Source Serif 4 itálica |
| Mono (lo técnico) | Monograma | JetBrains Mono |

**Monograma:** marca corta que aparece como `/<monograma>` en lower thirds, tarjetas y
thumbnails (`theme.monogram` en Remotion). La plantilla trae `xyz` como relleno.

La plantilla no trae la marca de nadie: **reemplazar estos valores por los del perfil antes de publicar un video**, y
usar solo marcas propias o con permiso.

## Reglas de marca que conviene declarar
Escribirlas en el perfil para que el agente las respete. Ejemplos:
un solo CTA en el color de acción, qué color domina, qué tipografías no se mezclan, si se permiten
gradientes o negro y blanco puros.

## Varias marcas

Un creador puede producir con varias marcas que se refuerzan con jerarquía según el proyecto (p. ej. un programa, la
productora que lo presenta y las marcas personales de quienes hablan). Los datos viven en el perfil, nunca en la skill.
Si el perfil no tiene `marcas/`, todo funciona como antes: `<perfil>/marca.md` es la única marca.

### Dónde viven
- `<perfil>/marca.md` — sigue siendo la marca personal del creador. En `proyecto.json` y `combinaciones.md` se nombra
  `personal`, salvo que también tenga carpeta propia en `marcas/` (entonces manda esa carpeta y su id).
- `<perfil>/marcas/<id>/marca.md` — una por marca (`id` en kebab-case, p. ej. `programa-x`). Plantilla en
  `templates/marca.md`: tokens de video (las tablas de arriba), tipografía, logos (rutas a
  `<perfil>/marcas/<id>/assets/`), monograma o nombre corto, cuentas, persona dueña si es marca personal, reglas propias
  y fuente de verdad si hay manual. Sin logo, la firma de la marca es su nombre en texto.
- `<perfil>/marcas/combinaciones.md` — reglas de combinación por contexto: qué marca tiene cada papel y qué recibe
  cada papel. Plantilla en `templates/combinaciones.md`.

### Papeles
| Papel | Cuántas | Qué recibe |
|---|---|---|
| `principal` | Exactamente una | Paleta, tipografía, subtítulos, portada, apertura y cierre, cortinas |
| `presenta` | Cero o una | Tarjeta «presentado por» y logo o nombre pequeño en la apertura o el cierre |
| `apoyo` | Cero o más | Rótulo con nombre y cuenta de la persona, en la tipografía y los colores de la principal |

**Armonía por defecto:** solo la principal pone color. Las demás entran por nombre, cuenta o logo monocromo en un color
de la principal. Excepciones: por pieza en `edit/reglas.md` (destino `proyecto`) o por contexto en `combinaciones.md`.

### Marcas de un proyecto
`proyecto.json` las declara en orden de aparición:

```json
"marcas": [
  {"id": "programa-x", "papel": "principal"},
  {"id": "estudio-y", "papel": "presenta"},
  {"id": "ana-ruiz", "papel": "apoyo", "persona": "ana"}
]
```

- `persona` solo va en `apoyo` y es el **mismo id** que `multicam.speakers[].id` y que `meta.speaker` del timeline:
  Frameback asocia las cuentas de publicación a ese id en su propia configuración. El manifiesto no lleva cuentas.
- La skill lo valida al escribir (exactamente una `principal`; Frameback solo avisa). `deliver.py` advierte si no.
- **Elegirlas:** al arrancar, deducir el contexto (tipo de proyecto, formato, brief) y proponer las marcas según
  `combinaciones.md`, en una línea. ⏸ El creador confirma una vez; luego se escriben en `proyecto.json`. Sin contexto
  que calce, preguntar cuál es la principal.

### Crear una marca con poco material
1. Reunir lo que haya: logos, fondos, capturas, nombre y cuentas. Copiarlo a `<perfil>/marcas/<id>/assets/`.
2. Medir la paleta de los logos (no adivinarla): colores dominantes con ffmpeg o PIL sobre el archivo, con su hex y su
   proporción. Asignar papeles (superficie, tinta, acento, acción) y comprobar contraste del texto sobre la superficie.
3. Sin tipografía declarada, proponer una libre parecida (Google Fonts, por la forma de las letras del logo) para sans
   y, si hace falta, serif o mono.
4. Sin logo, la firma es el nombre en texto, en la tipografía propuesta.
5. ⏸ El creador aprueba paleta, tipografía y firma (un cuadro de muestra ayuda). Con el OK, escribir
   `marcas/<id>/marca.md` desde `templates/marca.md` y, si cambia una combinación, `combinaciones.md`.

### Mantenerla
- Si la marca tiene fuente de verdad, sincronizar como arriba (§ Sincronizar), marca por marca, solo las que usa el
  proyecto.
- Si no tiene, su `marca.md` es la fuente; los cambios los aprueba el creador (⏸) y se anotan con fecha.
- Una regla nueva de una marca va a su `marca.md`; una de combinación, a `combinaciones.md`; una de una sola pieza, a
  `edit/reglas.md` con destino `proyecto`.

### Remotion con varias marcas
- La copia de Remotion del perfil tiene un archivo de tokens por marca (p. ej. `remotion/src/marcas/<id>.ts`, con la
  misma forma que `theme.ts`). Al sincronizar (fase 7), se actualiza el de cada marca del proyecto.
- El tema del render sale de la marca **principal**: `theme.ts` la reexporta o los componentes la reciben como prop.
- Los componentes reciben la principal y las de `presenta` y `apoyo` como props (nombre, cuenta, logo monocromo), y
  pintan a las secundarias con los colores de la principal, salvo excepción declarada.
