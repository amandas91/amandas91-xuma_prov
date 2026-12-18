-- La cuenta SFTP solamente puede consultar las llaves que habilita la licencia.
CREATE OR REPLACE VIEW xas_sftp_authorized_keys AS
SELECT project.xas_code AS project, client.xas_public_key AS public_key
FROM xas_as_shield_sftp_client client
JOIN xas_as_shield_license_activation activation ON activation.id = client.xas_activation_id
JOIN xas_as_shield_license_contract contract ON contract.id = activation.xas_contract_id
JOIN xas_as_shield_project project ON project.id = client.xas_project_id
WHERE client.xas_public_key IS NOT NULL
  AND client.active AND client.xas_state != 'revoked'
  AND activation.xas_enabled AND activation.xas_installation_id != 'legacy'
  AND contract.xas_enabled AND contract.xas_project_id = project.id
  AND contract.xas_product = project.xas_code AND project.active;

GRANT SELECT ON xas_sftp_authorized_keys TO as_shield_sftp;
