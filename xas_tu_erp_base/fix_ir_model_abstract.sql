-- Fix Odoo 19: columnas faltantes en ir_model (modelos manuales / Studio)
-- Ejecutar contra la BD pre_productivo si el servidor no arranca:
--   psql -d pre_productivo -f fix_ir_model_abstract.sql

ALTER TABLE ir_model
    ADD COLUMN IF NOT EXISTS abstract boolean DEFAULT false;

ALTER TABLE ir_model
    ADD COLUMN IF NOT EXISTS fold_name varchar;

UPDATE ir_model SET abstract = false WHERE abstract IS NULL;
