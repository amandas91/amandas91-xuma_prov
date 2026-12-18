"""Inserta el control de licencia en el paquete; no depende de Git ni de GitHub."""

# Transforma el manifiesto y el Python del módulo protegido para vincularlos
# con el validador cliente y con la política del producto.
import ast
import json
import io
import tokenize
from pathlib import Path
from urllib.parse import urlsplit
xas_skip_methods = {'__init__', '__new__', '__init_subclass__', '_register_hook', '_unregister_hook', '_auto_init', '_auto_end', 'init', '_valid_field_parameter', '_build_model'}

def xas_validate_policy(xas_policy):
    """Valida y normaliza la política pública que acompañará a los módulos."""
    # Valida los datos que el cliente usará para contactar al administrador y verificar su firma.
    import base64
    import re
    if not isinstance(xas_policy, dict) or set(xas_policy) - {'xas_product', 'xas_server_url', 'xas_public_key', 'xas_test_local_http', 'xas_probe_module', 'xas_integrity_required'}:
        raise ValueError('Política inválida: no se incluyen claves privadas ni credenciales de cliente')
    # Solo el booleano enviado por ADMIN activa el inventario obligatorio.
    if 'xas_integrity_required' in xas_policy and type(xas_policy['xas_integrity_required']) is not bool:
        raise ValueError('La comprobación de integridad debe ser booleana.')
    if not re.fullmatch('[A-Za-z0-9_.-]{1,80}', xas_policy.get('xas_product', '')):
        raise ValueError('Producto de licencia inválido')
    xas_url = urlsplit(xas_policy.get('xas_server_url', ''))
    if xas_url.scheme != 'https' and (not (xas_policy.get('xas_test_local_http') is True and xas_url.hostname in ('localhost', '127.0.0.1'))):
        raise ValueError('El servidor de licencias debe usar HTTPS')
    if not xas_url.hostname or xas_url.username or xas_url.password or xas_url.query or xas_url.fragment:
        raise ValueError('URL de licencias inválida')
    try:
        xas_value = xas_policy['xas_public_key']
        xas_key = base64.b64decode(xas_value + '=' * (-len(xas_value) % 4), altchars=b'-_', validate=True)
        if len(xas_key) != 32:
            raise ValueError()
    except (KeyError, ValueError, TypeError) as exc:
        raise ValueError('Clave pública Ed25519 inválida') from exc
    return dict(xas_policy)

def xas_instrument(xas_source, xas_module, xas_policy, xas_filename):
    """Preserva firmas y decoradores; intercepta métodos de modelos y controladores Odoo."""
    # Lee la estructura del código fuente sin importar el módulo.
    xas_tree = ast.parse(xas_source, filename=xas_filename)
    xas_changed = False
    xas_model_classes = set()
    xas_controller_classes = set()
    # Odoo admite tanto http.Controller como imports directos y alias.
    xas_controller_imports = set()
    for xas_node in xas_tree.body:
        if isinstance(xas_node, ast.ImportFrom) and xas_node.module == 'odoo.http':
            xas_controller_imports.update(xas_alias.asname or xas_alias.name
                                          for xas_alias in xas_node.names
                                          if xas_alias.name == 'Controller')
    for xas_node in xas_tree.body:
        if not isinstance(xas_node, ast.ClassDef):
            continue
        # Revisa las clases base para reconocer modelos y controladores, incluso por herencia.
        xas_bases = {xas_base.attr for xas_base in xas_node.bases if isinstance(xas_base, ast.Attribute)}
        xas_model = bool(xas_bases & {'Model', 'TransientModel', 'AbstractModel'}) or any((isinstance(xas_base, ast.Name) and xas_base.id in xas_model_classes for xas_base in xas_node.bases))
        xas_controller = 'Controller' in xas_bases or any(
            isinstance(xas_base, ast.Name) and xas_base.id in (xas_controller_imports | xas_controller_classes)
            for xas_base in xas_node.bases)
        if xas_controller:
            xas_controller_classes.add(xas_node.name)
        if xas_model:
            xas_model_classes.add(xas_node.name)
            xas_own_name = None
            for xas_statement in xas_node.body:
                if isinstance(xas_statement, ast.Assign) and any((isinstance(xas_t, ast.Name) and xas_t.id == '_name' for xas_t in xas_statement.targets)) and isinstance(xas_statement.value, ast.Constant):
                    xas_own_name = xas_statement.value.value
            # La política de clase también protege operaciones ORM en modelos declarativos.
            xas_descriptor = {'xas_module': xas_module, 'xas_policy': xas_policy, 'xas_model_name': xas_own_name}
            xas_position = 1 if xas_node.body and isinstance(xas_node.body[0], ast.Expr) and isinstance(xas_node.body[0].value, ast.Constant) and isinstance(xas_node.body[0].value.value, str) else 0
            xas_node.body.insert(xas_position, ast.parse('_xas_as_shield_license_policy = ' + repr(xas_descriptor)).body[0])
            xas_changed = True
        if not (xas_model or xas_controller):
            continue
        # Busca los métodos de instancia que pueden ejecutar lógica del módulo.
        for xas_method in xas_node.body:
            if not isinstance(xas_method, (ast.FunctionDef, ast.AsyncFunctionDef)) or xas_method.name in xas_skip_methods or xas_method.name.startswith(('_setup_', '__')):
                continue
            if not xas_method.args.args or xas_method.args.args[0].arg != 'self':
                continue
            xas_call = f'from odoo.addons.xas_as_shield_license.guard import xas_ensure_authorized as _xas_as_shield_check\n_xas_as_shield_check(self.env, {xas_policy!r}, {xas_module!r})' if xas_model else f'from odoo.addons.xas_as_shield_license.guard import xas_ensure_request as _xas_as_shield_check\n_xas_as_shield_check({xas_policy!r}, {xas_module!r})'
            # Modelos y controladores obtienen la base por vías distintas.
            xas_guard = ast.parse(xas_call).body
            offset = 1 if xas_method.body and isinstance(xas_method.body[0], ast.Expr) and isinstance(xas_method.body[0].value, ast.Constant) and isinstance(xas_method.body[0].value.value, str) else 0
            # Coloca la verificación antes de la lógica original, después de su resumen.
            xas_method.body[offset:offset] = xas_guard
            xas_changed = True
    if not xas_changed:
        return xas_source
    xas_data = xas_source if isinstance(xas_source, bytes) else xas_source.encode('utf-8')
    xas_encoding, xas__ = tokenize.detect_encoding(io.BytesIO(xas_data).readline)
    xas_header = []
    for xas_line in xas_data.decode(xas_encoding).splitlines():
        if xas_line.lstrip().startswith('#') or not xas_line.strip():
            if 'coding' not in xas_line:
                xas_header.append(xas_line)
        else:
            break
    return ('\n'.join(xas_header) + '\n' + ast.unparse(ast.fix_missing_locations(xas_tree))).encode('utf-8')

def xas_manifest_and_hook(xas_source, xas_module, xas_policy):
    """Agrega el validador al manifiesto y encadena el gancho original de instalación."""
    # Lee el manifiesto como datos. Conserva las dependencias existentes y
    # añade el validador para que Odoo lo cargue antes del módulo protegido.
    xas_info = ast.literal_eval(xas_source)
    xas_dependencies = list(xas_info.get('depends', []))
    if 'xas_as_shield_license' not in xas_dependencies:
        xas_dependencies.append('xas_as_shield_license')
    # El gancho del módulo original se ejecuta después de preparar la validación.
    xas_original = xas_info.get('pre_init_hook')
    if xas_original == '_xas_as_shield_pre_init':
        raise ValueError('Nombre de hook reservado en el módulo de entrada')
    # El hook generado delega en el validador. Este distingue la preparación
    # interna del registro de Odoo del uso posterior, que requiere autorización.
    xas_info.update(depends=xas_dependencies, pre_init_hook='_xas_as_shield_pre_init')
    xas_hook = f'\n\ndef _xas_as_shield_pre_init(env):\n    from odoo.addons.xas_as_shield_license.guard import xas_ensure_authorized\n    xas_ensure_authorized(env, {xas_policy!r}, {xas_module!r}, xas_install=True)\n'
    if xas_original:
        xas_hook += f'    return globals()[{xas_original!r}](env)\n'
    return ((repr(xas_info) + '\n').encode('utf-8'), xas_hook.encode('utf-8'))

def xas_runtime_source():
    """Localiza la plantilla del validador que se copia al cliente."""
    return Path(__file__).resolve().parent / 'odoo_client' / 'xas_as_shield_license'
