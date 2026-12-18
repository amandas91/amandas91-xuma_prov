"""Parte de la aplicación que viaja cifrada en la entrega."""
def xas_run(env, records):
    for record in records:
        record.xas_total = record.xas_quantity * record.xas_unit_price
    return True
