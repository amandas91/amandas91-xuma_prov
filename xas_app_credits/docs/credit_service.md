## Integración de nuevas aplicaciones (API de servidor)
Los métodos son privados para evitar invocaciones RPC con bases o cantidades arbitrarias. La aplicación cliente debe resolver base, empresa y usuario desde su sesión y usar un cursor central propio, como el intermediario de timbrado. No exponga estos métodos mediante un endpoint público sin validar ese contexto.

```python
service = central_env['xas.app.credit.use']
# Crear previamente la tarifa qa.export con costo de 2 créditos por unidad.
quote = service._quote(database, environment, 'qa.export', 'export:42',
                       actor='Usuario (login)', company='Empresa', quantity=2)
# Mostrar quote['units'] y confirmar con el usuario. Consultar no cambia el saldo.
reservation = service._reserve_confirmed(
    database, environment, 'qa.export', 'export:42', quote['token'],
    actor='Usuario (login)', company='Empresa', note='Exportación solicitada.')
# Guardar reservation.id en el registro de origen y hacerlo durable antes del proveedor.
# Éxito confirmado: idempotente, reserved disminuye y consumed aumenta.
reservation._consume('ID-resultado')
# En una operación distinta, rechazada con evidencia antes de completarse:
# reservation._release('Motivo y evidencia de no ejecución')
```

`reference` debe ser estable y única por acción. Una confirmación usada no sirve para otra referencia. Reintentar una reserva/consumo devuelve el resultado previo sin duplicar el gasto. Un resultado incierto conserva la reserva; no liberar sólo por timeout. Los métodos no hacen commit por su cuenta: el intermediario debe confirmar la reserva y el ID de la solicitud antes del efecto externo, y conciliar por esa identidad. La cantidad y tarifa aplicadas quedan congeladas en la reserva.

Cada movimiento agrega notas con acción, cantidad, costo y efecto sobre disponible/reservado/consumido. Las notas de integración de cada tarifa explican el contrato; no sustituyen la integración del modelo consumidor.
