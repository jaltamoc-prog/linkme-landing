from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
INDEX = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
BASE = (ROOT / "templates" / "base.html").read_text(encoding="utf-8")
CSS = (ROOT / "static" / "css" / "style.css").read_text(encoding="utf-8")
SQL = (ROOT / "sql" / "FIN2026_buen_fin.sql").read_text(encoding="utf-8")


assert 'id="buenFinBanner"' in INDEX
assert "Haz que te recuerden." in INDEX
assert "Crea tu CONVERTE con 25% de descuento." in INDEX
assert INDEX.count("FIN2026") >= 4
assert 'data-visible-until="2026-11-18T05:59:59Z"' in INDEX
assert "navigator.clipboard.writeText" in INDEX
assert 'href="{{ create_url }}"' in INDEX
assert ".buen-fin-banner" in CSS
assert "position:sticky" in CSS
assert "top:88px" in CSS
assert "v1.107" in BASE
assert "date '2026-11-30'" in SQL
assert "'FIN2026'" in SQL
assert "'percent'" in SQL
assert "25" in SQL
assert "'all'" in SQL
assert "'bearer'" in SQL
assert "stripe_coupon_id" in SQL

print("VALIDACION LANDING v1.107 BUEN FIN: CORRECTA")
