/*
  ============================================================
   Catálogo de ESTADOS DE PEDIDO (order_db)
  ============================================================
  Aquí viven los textos que ve el usuario para cada estado: nombre, descripción,
  color e ícono. Si cambias un texto aquí, el front lo muestra sin tocar código
  ni volver a desplegar.

  El script se puede correr varias veces sin problema:
    - Crea la tabla solo si no existe.
    - MERGE inserta SOLO los estados que falten: no pisa los textos que ya
      hayas editado en la base.

  Columnas:
    code        -> el valor que se guarda en orders.status (no se traduce).
    label       -> nombre visible ("Procesando", "Enviado"...).
    description -> explicación para el cliente.
    severity    -> color del chip en PrimeNG: success | info | warn | danger | secondary | contrast.
    icon        -> ícono de PrimeIcons (pi pi-...).
    sort_order  -> orden en listas y filtros.
    step_order  -> posición en la línea de progreso del pedido (NULL = no es un paso).
*/

IF OBJECT_ID('dbo.order_statuses', 'U') IS NULL
BEGIN
    CREATE TABLE dbo.order_statuses (
        code         VARCHAR(20)    NOT NULL CONSTRAINT pk_order_statuses PRIMARY KEY,
        label        NVARCHAR(50)   NOT NULL,
        description  NVARCHAR(200)  NOT NULL,
        severity     VARCHAR(20)    NOT NULL
            CONSTRAINT ck_order_statuses_severity
            CHECK (severity IN ('success', 'info', 'warn', 'danger', 'secondary', 'contrast')),
        icon         VARCHAR(50)    NOT NULL,
        sort_order   INT            NOT NULL,
        step_order   INT            NULL
    );
END;

MERGE dbo.order_statuses AS target
USING (VALUES
    ('PENDIENTE',  N'Procesando', N'Estamos procesando tu compra.',                        'secondary', 'pi pi-spinner',      1, NULL),
    ('CONFIRMADO', N'Confirmado', N'Pagado. Lo estamos preparando para enviar.',           'info',      'pi pi-check',        2, 1),
    ('ENVIADO',    N'Enviado',    N'Tu pedido va en camino.',                              'warn',      'pi pi-truck',        3, 2),
    ('ENTREGADO',  N'Entregado',  N'¡Tu pedido fue entregado!',                            'success',   'pi pi-check-circle', 4, 3),
    ('CANCELADO',  N'Cancelado',  N'Cancelaste este pedido. Te devolvimos el dinero.',     'contrast',  'pi pi-ban',          5, NULL),
    ('RECHAZADO',  N'Rechazado',  N'No se pudo completar la compra. No se te cobró nada.', 'danger',    'pi pi-times-circle', 6, NULL)
) AS source (code, label, description, severity, icon, sort_order, step_order)
ON target.code = source.code
WHEN NOT MATCHED THEN INSERT (code, label, description, severity, icon, sort_order, step_order)
    VALUES (source.code, source.label, source.description, source.severity, source.icon, source.sort_order, source.step_order);
