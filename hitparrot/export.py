"""Exportación de eventos a JSON y CSV."""
import csv
import json

from .parser import plain


def to_json(path, events, package):
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"package": package, "events": [e.to_dict() for e in events]}, f, ensure_ascii=False, indent=2)


def to_csv(path, events):
    """Una fila por parámetro, cómodo para filtrar o cargar en BigQuery."""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["event_id", "time", "event_name", "origin", "uploaded", "scope", "key", "value"])
        for e in events:
            head = [e.id, e.when, e.name, e.origin, e.uploaded]
            rows = [("event_param", k, v) for k, v in plain(e.params).items()]
            rows += [("user_property", k, p.value) for k, p in e.user_props.items()]
            for scope, k, v in rows or [("", "", "")]:
                w.writerow(head + [scope, k, json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v])
