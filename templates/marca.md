# Marca: <Nombre> (`<id>`)

> Copiar a `<perfil>/marcas/<id>/marca.md` (`id` en kebab-case). Una por marca. Ver `references/marca.md` § Varias
> marcas. Los valores de abajo son de una marca inventada.

## Identidad
- **Nombre:** Programa X
- **Nombre corto o monograma:** `px` (sin logo, la firma es el nombre en texto)
- **Tipo:** programa | productora | marca personal | otra
- **Persona dueña (si es marca personal):** id de hablante, p. ej. `ana` (el mismo de `multicam.speakers[].id`)
- **Cuentas:** `@programax` (Instagram, TikTok), `@ProgramaX` (YouTube)

## Fuente de verdad
- **Manual o tokens:** (link o ruta; «ninguna» si este archivo es la fuente)
- **Última sincronización:** AAAA-MM-DD

## Logos
| Archivo | Uso |
|---|---|
| `assets/logo-color.png` | Apertura y cierre cuando la marca es principal |
| `assets/logo-mono.svg` | Cuando la marca entra como `presenta` o `apoyo` (se tiñe con un color de la principal) |

## Tokens de video
| Rol | Valor | Uso en video |
|---|---|---|
| Superficie / papel | `#F4F1EA` | Burbuja de subtítulos, paneles, tarjetas |
| Texto / tinta | `#1C1B22` | Texto principal |
| Texto secundario | `#6A6873` | Cargos, kickers |
| Línea | `rgba(28,27,34,0.14)` | Bordes |
| Acento | `#2F6BD8` | Énfasis, títulos |
| Acción | `#F2B705` | SOLO el CTA |

Cómo se obtuvieron: (p. ej. «medidos sobre `assets/logo-color.png`, 2026-01-10, aprobados por el creador»).

## Tipografía
| Voz | Familia | Uso |
|---|---|---|
| Sans | Inter 500–800 | Subtítulos, nombres, kickers |
| Serif (opcional) | — | — |
| Mono (opcional) | — | — |

## Reglas propias
- (p. ej. «el logo nunca sobre fondo oscuro», «el acento nunca en bloques grandes»)

## Remotion
- **Tokens:** `remotion/src/marcas/<id>.ts` de la copia del perfil.
