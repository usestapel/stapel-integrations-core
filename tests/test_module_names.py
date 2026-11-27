"""Our own modules are named ``stpl_<library>_<module>``.

The package has a flat layout: with the repository root on ``sys.path`` a
module called ``markdown`` or ``http`` would shadow the real one. Only the
names Django and the Stapel tools look for stay bare.
"""
from pathlib import Path

CONVENTIONAL = {
    "__init__", "actions", "admin", "apps", "checks", "conf", "conftest", "dto", "errors",
    "functions", "gdpr", "models", "presenters", "serializers", "services", "urls", "urls_v1",
    "views", "_capabilities", "_codegen", "_codegen_settings", "codegen_urls",
}
PREFIX = "stpl_integrations_"


def test_every_other_module_is_prefixed():
    root = Path(__file__).resolve().parent.parent
    bare = sorted(
        p.stem for p in root.glob("*.py")
        if p.stem not in CONVENTIONAL and not p.stem.startswith(PREFIX)
    )
    assert bare == []
