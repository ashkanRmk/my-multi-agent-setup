import argparse
import json
import sys

from . import ProjectRegistry, RegistryError


def main(argv=None):
    parser = argparse.ArgumentParser(description="Manage Session Composer projects")
    commands = parser.add_subparsers(dest="command", required=True)
    for action in ("add", "list", "discover", "update", "remove"):
        sub = commands.add_parser(action)
        sub.add_argument("--json", action="store_true")
        if action == "add":
            sub.add_argument("path")
        if action in ("update", "remove"):
            sub.add_argument("id")
        if action in ("add", "update"):
            sub.add_argument("--name")
        if action == "update":
            sub.add_argument("--path")
        if action == "discover":
            sub.add_argument("--root", default="~/projects")
    args = parser.parse_args(argv)
    try:
        registry = ProjectRegistry()
        if args.command == "discover":
            rows = [{"name": c.name, "path": str(c.path), "registered": c.registered}
                    for c in registry.discover(args.root)]
        elif args.command == "list":
            rows = [dict(p.record(), exists=p.exists) for p in registry.list_projects()]
        elif args.command == "add":
            rows = registry.register(args.path, args.name).record()
        elif args.command == "update":
            if args.name is None and args.path is None:
                parser.error("update requires --name or --path")
            rows = registry.update(args.id, name=args.name, path=args.path).record()
        else:
            rows = registry.remove(args.id).record()
    except RegistryError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1

    if args.json:
        print(json.dumps(rows, ensure_ascii=False))
    elif not rows:
        print("No projects found.")
    else:
        for row in rows if isinstance(rows, list) else [rows]:
            status = row.get("id")
            if "registered" in row:
                status = "registered" if row["registered"] else "available"
            if row.get("exists") is False:
                status += " (missing)"
            print(status, row["name"], row["path"], sep="\t")
    return 0
