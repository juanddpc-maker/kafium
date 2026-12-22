# Changelog

## Unreleased — Phase 1: local foundation

- Monorepo: FastAPI API, Next.js web, branding package, Playwright e2e, pnpm workspaces.
- Local stack: PostgreSQL 17 + Mailpit in Docker Compose, local file storage with signed private URLs.
- Migration runner with checksum ledger; migrations 0001–0003 (schemas, RLS context functions, tenants, settings, branding, branches) with forced RLS.
- Runtime role `kafium_app` (no BYPASSRLS, owns nothing), migrations as `kafium_owner`.
- Idempotent dev seed: Casa Café (Centro, Otay) and Café Origen (Principal).
- Windows PowerShell scripts + cross-platform `scripts/kafium_dev.py`.
- Phase 0 planning docs (approved) and ADR-011…016.
- Kafium Identity, minimal slice (ADR-016): staff login per cafeteria, Kafium Control login, refresh rotation with reuse detection, path-scoped HttpOnly cookies, CSRF + Origin checks, lockout, roles and permissions enforced in the API, demo accounts.
- Web: customer view (menu, Club) separated from the staff area; staff area and Control require a session.
- Entrega 1 (ADR-017): categories and products with CRUD (optimistic versioning, archive instead of delete, per-cafeteria RLS), public customer menu with MXN prices, demo catalogs for both cafeterias.
- Entrega 2: POS sale with cash (change computed by the API) or card (reference only, card numbers refused), Idempotency-Key, name/price snapshots; kitchen board with forward-only statuses; today's sales, payment split and latest orders on the dashboard; each role lands on its own screen after login; demo `barista`.
- Entrega 3: Club customers per cafeteria, card with QR and secret phone link, stamps earned per eligible item at the POS, reward redemption (dearest eligible item free), manual adjustments with reason, editable Club rules, Club members on the dashboard.
- Sizes and extras: option groups per product (e.g. Tamaño, Leche, Extras) that change the price; the API validates choices and prices them, orders keep a snapshot; kitchen and dashboard show them, the customer menu lists them.
- POS: a note per drink ("sin canela") with quick buttons, shown in the kitchen; customer search by code (or its start), name and last name in any order without accents, or phone, with suggestions while typing.
- Configuración: the owner edits the café's name, taglines, time zone and colours (with preview), adds, renames and closes branches, and manages staff accounts (roles, password resets, disable); changes to someone's access sign them out everywhere.
- Reportes: sales by day, hour, product, payment method and sizes/extras for a period and branch; corte de caja per branch (opening float, expected cash, counted cash, difference, history).
- Inventario básico: supplies, receipts (with cost), waste (with reason) and physical counts per branch, low-stock warnings, movement history; nothing is ever deleted.
- Unfinished sections stay visible with a badge and a page that says what they will do and in which delivery they arrive.
- Reportes: "Productos más vendidos" shows the reward discounts line, so product amounts reconcile with Ventas.
- POS: customer panel with stamps, stats, favourites and last orders; "Repetir" refills the cart at current prices.
- Tests: `kafium_dev.py test` runs Playwright against a fresh `kafium_e2e_test` database, so the owner's data (renamed cafeterias, colours, sales) neither breaks nor gets polluted by e2e.
- Catálogo: cada producto tiene sus propios tamaños con precio (12 oz $55 / 16 oz $65); vacío = no se vende en ese tamaño. Caja, menú, cocina, reportes y repetir pedido lo usan.
- Productos: cada grupo de leche/jarabes/extras elige sus bebidas de una vez (por bebida, por categoría o todas) y avisa si no sale en caja.
- Reportes: sección Clientes (los que más consumen, promedio mensual, nuevos vs. regresan, inactivos 30+ días, exportar CSV).
- Pedidos: buscar un pedido ya cobrado o entregado (número, monto, cliente) y ver su detalle: productos, pago, recibido, cambio, quién cobró y qué pasó con él.
- Reportes: "Productos más vendidos" con vista de gráfica (top 10, más vendido, piezas, % de los 3 primeros) o tabla. El CSV de clientes ya no deja pasar fórmulas de Excel.
- Club: cuántas tarjetas llenas ha canjeado cada cliente (caja, Clientes, su tarjeta y Reportes → Clientes). Pedidos muestra la sucursal cuando ves todas.
- Clientes: "Cuándo viene" con pedidos por día de la semana, por horario y por mes, y un resumen ("Suele venir los sábados por la mañana") también en caja.
- "Cuándo viene" se abre en una ventana (doble clic o botón), con tarjetas canjeadas, pedidos, gasto y ticket promedio, y un selector de año (Todo, 2026, 2025…).
- Reportes de Ventas y Clientes: "Año pasado" y "Elegir fechas" (hasta un año por consulta).
- Reportes: "Cortes de caja anteriores" con periodo, sucursal, filtro "solo con diferencia", totales, CSV y detalle de cada corte con sus pedidos. Un corte cerrado es de solo lectura.
- Correcciones a un corte cerrado (migración 0014, permiso `cash.correct` para propietario y administrador): monto + motivo, con quién y cuándo; el corte no cambia y se muestra la diferencia corregida.
- Pedidos desde el link del cliente (ADR-019, migración 0015): el cliente pide desde el menú (tamaño, opciones, nota, hora para recoger), paga al recoger y sigue su pedido con un link privado. Caja cobra o cancela los pedidos en línea; Cocina no entrega uno sin cobrar; se enciende en Configuración. Las ventas cuentan al cobrarse.
- Kafium Control: crear cafetería (sucursal, dueño con contraseña temporal mostrada una vez, roles), cambiar nombre, suspender con motivo, reactivar, archivar escribiendo la dirección y restaurar; nunca se borra. Restablecer contraseña de dueños y administradores. Cada cambio queda en un registro de solo agregar (migración 0016).
- Kafium Control: cambiar la dirección (slug) de una cafetería escribiendo la actual; la dirección vieja queda como alias y lleva a la misma página bajo la nueva; nadie más puede tomarla (migración 0017). El seed reconoce una cafetería demo por su dirección vieja.
- Kafium Control: agregar dueños y administradores (contraseña temporal mostrada una vez), cambiar su nombre y su rol, desactivar y reactivar; siempre queda al menos un dueño activo.
