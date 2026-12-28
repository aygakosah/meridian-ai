"""Import every module under services/. Run INSIDE the image (see .github/workflows/ci.yml):

    docker run --rm -i -e ERP_DB_USER=none -e ERP_AUTH_TENANT_ID=none -e ERP_AUTH_CLIENT_ID=none \\
        <image> python - < scripts/import_services.py

Fails if the image lacks a package, or if a service imports code the image doesn't contain.
"""

import importlib
import pkgutil
import sys

sys.path.insert(0, ".")
import services  # noqa: E402

failed = []
names = [m.name for m in pkgutil.walk_packages(services.__path__, "services.")]
for name in names:
    try:
        importlib.import_module(name)
    except Exception as err:
        failed.append(f"{name}: {type(err).__name__}: {err}")
print(f"{len(names) - len(failed)} of {len(names)} modules import")
sys.exit("\n".join(failed) if failed else 0)
