@AGENTS.md

# Delta · Seguimiento de contenido — reglas para Claude

App de Fer para seguir el contenido que produce para su cliente **Grupo Delta**. Qué hace la app: `Brief.md`. Cómo se publica: `PUBLICAR.md`.

Fer no es programadora: explícale en español, en lenguaje sencillo, sin jerga.

## Dónde vive cada cosa

- **Código:** este repositorio (Next.js 16, App Router, Drizzle ORM, Tailwind 4).
- **App en internet:** Vercel → `https://deltatracking-six.vercel.app`. Cada merge a `main` se publica solo.
- **Datos:** Supabase (Postgres), proyecto `delta-tracking`. Fer puede conectar Claude con el conector de Supabase.

## Reglas para cambiar datos directo en Supabase

La app aplica reglas al guardar. Si cambias los datos con SQL, sáltate la app pero **no sus reglas**: reprodúcelas tú.

### Antes de escribir

1. **Consultas (`select`)**: hazlas libremente.
2. **Cambios (`insert`, `update`, `delete`)**: primero dile a Fer en una lista corta qué vas a cambiar (qué piezas, qué valores) y **espera su "sí"**. Después muéstrale cómo quedó.
3. Si un cambio toca varias tablas, hazlo en **una sola instrucción** (con `with … as`) o dentro de `begin; … commit;`.
4. **Nunca** cambies la estructura (`create`, `alter`, `drop`, tipos, índices). Eso se hace con migraciones en este repositorio (`npm run db:generate`), que corren solas al publicar. No toques el esquema `drizzle` ni su tabla de migraciones.
5. **Nunca borres** comentarios (`feedback`) ni historial (`status_events`): el brief pide que se conserven. Borrar una pieza solo si Fer lo pide explícitamente (se borran en cascada su historial y sus comentarios; avísale).

### Datos fijos

- **Cliente:** por ahora solo Delta. Búscalo siempre por `slug`: `select id from clients where slug = 'delta'`. Toda pieza nueva lleva ese `client_id`.
- **No cambies `clients.share_token`** salvo que Fer lo pida: es el link del cliente y el anterior deja de funcionar al instante.
- **Hora de Monterrey** (`America/Monterrey`). "Hoy" en SQL: `(now() at time zone 'America/Monterrey')::date`. `due_date` y `publish_date` son fechas sin hora (`date`).
- **Semana laboral:** lunes a sábado.

### Valores permitidos

| Campo | Valores (como se guardan → como se ven) |
|---|---|
| `pieces.type` | `reel`, `carrusel`, `post`, `story` |
| `pieces.status` | `por_editar` → Por editar · `en_edicion` → En edición · `enviado_aprobacion` → Enviado a aprobación · `cambios_solicitados` → Cambios solicitados · `aprobado` → Aprobado |
| `feedback.tag` | `copy`, `color`, `ritmo`, `musica`, `tipografia`, `branding`, `otro` (o `null`) |
| `summaries.kind` | `editores`, `cliente` |
| `summaries.status` | `borrador`, `publicado` |

El cliente ve otros nombres de estado: Programada, En edición, Lista para tu revisión, Aplicando tus cambios, Aprobada.

### Tablas

- `editors`: `name`, `active`. Si alguien deja de trabajar con Fer, pon `active = false`; **no lo borres** (se perderían sus métricas).
- `pieces`: una fila por pieza. `brief` es JSON `{guion, referencias: [links], copy, musica, indicaciones}`. `checklist` es JSON `[{label, done}]`. `client_note` la ve el cliente.
- `status_events`: historial de cambios de estado. Lo usan las métricas y los resúmenes de los viernes.
- `feedback`: comentarios del cliente que captura Fer. **Internos: nunca deben llegar al cliente.**
- `settings`: `checklist_template` (lista de textos para piezas nuevas) y `max_rounds` (rondas incluidas por pieza; por default 3).
- `summaries`: resúmenes semanales. `share_token` es un texto aleatorio único (no lo reutilices). Solo los `publicado` se ven en los links y en la vista del cliente.

### Reglas que la app aplica (y tú debes repetir)

1. **Pieza nueva**: `status = 'por_editar'`, `round = 0`, `checklist` copiado de `settings.checklist_template` con `done = false`, fecha límite por default = hoy (Monterrey). Además, una fila en `status_events` con `from_status = null`.
2. **Cambio de estado**: inserta una fila en `status_events` (`from_status`, `to_status`, `round`) y actualiza `updated_at`. Si el nuevo estado es `cambios_solicitados` (y antes no lo era), **`round` sube 1**.
3. **Entregado**: `delivered = true` y `delivered_at = now()` (si ya tenía fecha, consérvala). Al desmarcar: `delivered = false`, `delivered_at = null`.
4. **Comentario del cliente**: `round` = la ronda actual de la pieza, salvo que Fer diga otra.
5. **Duplicar**: copia `type`, `editor_id`, `brief` y `checklist` (con `done = false`); título "… (copia)"; estado y ronda desde cero; fecha límite hoy.
6. Al editar cualquier campo de una pieza, actualiza `updated_at = now()`.

### Plantillas SQL (probadas)

Cambia lo que está entre `< >`.

**Crear una pieza**
```sql
with c as (select id from clients where slug = 'delta'),
tpl as (
  select coalesce(
    (select jsonb_agg(jsonb_build_object('label', x, 'done', false))
       from settings s, jsonb_array_elements_text(s.value) x
      where s.key = 'checklist_template'),
    '[]'::jsonb) as checklist
),
ins as (
  insert into pieces (client_id, title, type, editor_id, due_date, publish_date, checklist)
  select c.id, '<Título>', '<reel>',
         (select id from editors where name = '<Mónica>' and active),
         date '<2026-12-24>', <date '2026-12-26' o null>, tpl.checklist
    from c, tpl
  returning id, status, round
)
insert into status_events (piece_id, from_status, to_status, round)
select id, null, status, round from ins;
```

**Cambiar el estado** (sube la ronda sola si pasa a `cambios_solicitados`)
```sql
with datos as (select '<id de la pieza>'::uuid as id, '<cambios_solicitados>'::piece_status as nuevo),
p as (select pieces.id, pieces.status, pieces.round, datos.nuevo from pieces join datos on pieces.id = datos.id),
upd as (
  update pieces
     set status = p.nuevo,
         round = case when p.nuevo = 'cambios_solicitados' and p.status <> 'cambios_solicitados' then p.round + 1 else p.round end,
         updated_at = now()
    from p
   where pieces.id = p.id and p.status <> p.nuevo
  returning pieces.id, p.status as from_status, pieces.status as to_status, pieces.round
)
insert into status_events (piece_id, from_status, to_status, round)
select id, from_status, to_status, round from upd;
```

**Agregar un comentario del cliente**
```sql
insert into feedback (piece_id, round, tag, body)
select id, round, '<musica>', '<texto del comentario>' from pieces where id = '<id de la pieza>';
```

**Marcar como entregada**
```sql
update pieces
   set delivered = true, delivered_at = coalesce(delivered_at, now()), updated_at = now()
 where id = '<id de la pieza>';
```

**Consultas útiles**
```sql
-- Piezas activas con su editor
select p.title, p.type, p.status, p.round, p.due_date, p.publish_date, e.name as editor
  from pieces p left join editors e on e.id = p.editor_id
 where not p.delivered order by p.due_date;

-- Atrasadas: vencidas y todavía sin enviar a aprobación
select title, due_date, status from pieces
 where not delivered and status in ('por_editar','en_edicion','cambios_solicitados')
   and due_date < (now() at time zone 'America/Monterrey')::date;
```

Antes de cambiar una pieza, búscala por título (`where title ilike '%…%'`) y confirma con Fer cuál es si hay varias.

## Reglas para cambiar el código

- Lee `AGENTS.md`: esta versión de Next.js trae cambios; consulta `node_modules/next/dist/docs/`.
- La vista del cliente (`app/c/[token]`, `lib/client-view.ts`) solo debe recibir campos seguros: nunca editores, brief, checklist, comentarios internos, alertas ni métricas.
- Toda acción de admin empieza con `requireAdmin()`.
- Cambios de esquema: edita `lib/db/schema.ts` y corre `npm run db:generate`; la migración se aplica sola al publicar.
- Toda tabla nueva necesita `ALTER TABLE … ENABLE ROW LEVEL SECURITY` en su migración (ver `drizzle/0001_proteger_api_supabase.sql`), para que la API automática de Supabase no la exponga. La app no usa esa API.
- Antes de subir: `npx tsc --noEmit`, `npx eslint .` y `npm run build`.
- Trabaja en una rama y propón un pull request; Fer lo une con "Merge" en GitHub.
