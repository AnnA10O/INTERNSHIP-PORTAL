import sys
import os

# Allow running from repo root or utils/
CURRENT_DIR = os.path.dirname(__file__)
PROJECT_ROOT = os.path.abspath(os.path.join(CURRENT_DIR, os.pardir))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from app import app  # noqa: E402


def list_routes():
    routes = []
    for rule in app.url_map.iter_rules():
        methods = sorted([m for m in rule.methods if m not in ('HEAD', 'OPTIONS')])
        routes.append({
            'endpoint': rule.endpoint,
            'rule': str(rule),
            'methods': ",".join(methods)
        })
    routes.sort(key=lambda r: r['rule'])
    return routes


def main():
    print("Endpoint, Methods, Rule")
    for r in list_routes():
        print(f"{r['endpoint']}, {r['methods']}, {r['rule']}")


if __name__ == "__main__":
    main()


