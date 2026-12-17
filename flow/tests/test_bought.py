import os as _os; _os.environ.setdefault("SHAPE_REVIEW", "off"); _os.environ.setdefault("SHAPE_KEPT", "off")
import importlib.util
import shutil
import sys
import tempfile
from pathlib import Path

TOOL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(TOOL))
import aflow as AF  # noqa: E402
import run_interview as RI  # noqa: E402

spec = importlib.util.spec_from_file_location("check_cad", AF.CHECK_CAD)
CC = importlib.util.module_from_spec(spec)
spec.loader.exec_module(CC)
TMP = Path(tempfile.mkdtemp(prefix="cadtwin_bought_")).resolve()
ROOT = TOOL.parent
ok = []


def check(name, cond, extra=""):
    ok.append(bool(cond))
    print(("PASS " if cond else "FAIL ") + name + (f"  [{extra}]" if extra and not cond else ""))


OLD = ("id", "name", "source", "function", "maker", "product", "part_number", "model", "terms", "url", "method", "requirements", "reason", "reference")
OVEN = {"source": "buy", "maker": "MTI", "product": "Split tube furnace", "part_number": "OTF-1200X", "url": "https://maker.example/otf",
        "model": "generated", "terms": "sizes from the public page", "component": "C03", "piece_of": "furnace"}
PARTS = [
    {"id": "P01", "name": "furnace case", **OVEN, "function": "holds the heaters", "requirements": ["R01"], "share": True},
    {"id": "P02", "name": "plate", "source": "make", "model": "designed", "method": "machined plate", "function": "carries", "requirements": ["R02", "R03"]},
    {"id": "P03", "name": "furnace lid", **OVEN, "function": "opens the case", "requirements": ["R01", "R04"],
     "get": {"url": "https://maker.example/otf/cad", "why": "the maker's model needs a login"}},
    {"id": "P04", "name": "flange", **OVEN, "maker": "mti ", "part_number": "otf-1200x", "share": False},
    {"id": "P05", "name": "rail A", "source": "buy", "maker": "HIWIN", "part_number": "MGN12H", "model": "official", "terms": "maker's terms", "share": False},
    {"id": "P06", "name": "rail B", "source": "buy", "maker": "HIWIN", "part_number": "MGN12H", "model": "official", "terms": "maker's terms", "share": False},
    {"id": "P07", "name": "clip 1", "source": "buy", "maker": "X", "product": "cable clip", "component": "C05", "model": "generated"},
    {"id": "P08", "name": "clip 2", "source": "buy", "maker": "X", "product": "cable clip", "component": "C06", "model": "generated"},
    "not a part"]
rows = AF.bom_rows(PARTS)
row = {r[0]: dict(zip(AF.BOM, r, strict=True)) for r in rows}
check("bill of materials: the columns of before stay in their order and the new ones come at the end",
      AF.BOM[:len(OLD)] == OLD and AF.BOM[len(OLD):] == ("quantity", "pieces", "to_get", "share"), AF.BOM)
check("bill of materials: the CAD pieces of one bought product (same maker and part number, written apart) are one row with one unit, "
      "all its pieces, the link to get and no sharing when one piece may not be shared",
      [r[0] for r in rows] == ["P01", "P02", "P05", "P07", "P08"]
      and {k: row["P01"][k] for k in ("name", "source", "maker", "part_number", "requirements", "quantity", "pieces", "to_get", "share")}
      == {"name": "Split tube furnace", "source": "buy", "maker": "MTI", "part_number": "OTF-1200X", "requirements": "R01; R04", "quantity": 1,
          "pieces": "P01; P03; P04", "to_get": "https://maker.example/otf/cad", "share": "no"}, row.get("P01"))
check("bill of materials: two whole units of one product are one row of quantity 2; without a part number the product and its component decide",
      (row["P05"]["quantity"], row["P05"]["pieces"], row["P05"]["share"]) == (2, "P05; P06", "no")
      and (row["P07"]["quantity"], row["P07"]["pieces"], row["P08"]["pieces"]) == (1, "P07", "P08"), (row.get("P05"), row.get("P07")))
old = ["; ".join(map(str, v)) if isinstance(v, list) else ("" if v is None else v) for v in (PARTS[1].get(k) for k in OLD)]
check("bill of materials: a made part stays one row, as before, with quantity 1 and itself as its piece",
      rows[1][:len(OLD)] == old and rows[1][len(OLD):] == [1, "P02", "", ""], rows[1])

base = {"maker": "M", "part_number": "N-1", "url": "https://maker.example/n1", "source": "buy"}
trace = {"parts": [{"id": "P01", "name": "given", **base, "model": "supplied", "share": False},
                   {"id": "P02", "name": "drawn", **base, "model": "generated", "confirmed": ["40 mm wide"], "share": True,
                    "get": {"url": "https://maker.example/n1", "why": "the maker's CAD needs a login"}},
                   {"id": "P03", "name": "maker file", **base, "model": "official"},
                   {"id": "P04", "name": "box", **base, "model": "box"}]}
told = CC.told(trace, ["given", "drawn", "maker file", "box"], None)
check("CAD check: a person's file (supplied), sharing and a file to get pass; a maker's file still needs its terms, an unknown model its source",
      "supplied" in CC.MODELS and told["bought_without_source"] == ["box"] and told["official_without_terms"] == ["maker file"]
      and told["generated_without_confirmed_size"] == [], told)

prompts = sorted((ROOT / "2_cad" / "prompts").glob("*.md")) + sorted((ROOT / "1_concept" / "prompts").glob("*.md"))
text = {p.name: p.read_text(encoding="utf-8") for p in prompts}
create = text["round0_create.md"]
check("prompts: no prompt forbids tracing a maker's drawing or picture any more",
      prompts and not [n for n, t in text.items() if "do not trace" in t.lower() or "trace a maker" in t.lower()], [n for n in text])
check("CAD prompt: bought parts come as official, supplied, library or generated, with sharing and a file a person gets",
      all(w in create for w in ("`official`", "`supplied`", "`library`", "`generated`", "input/vendor/", '"share"', '"get"', '"piece_of"', "3Dfindit"))
      and create.index("`official`") < create.index("`supplied`") < create.index("`library`") < create.index("`generated`"))
g = (ROOT / "1_concept" / "guidelines.md").read_text(encoding="utf-8")
check("concept guidelines: a bought or existing device is listed with its own parts that move, open or connect", "flanges" in g and "purged" in g)

md = TMP / "proj" / "modules" / "M01_oven" / "gpt"
md.mkdir(parents=True)
src = TMP / "proj" / "input" / "vendor"
src.mkdir(parents=True)
(src / "otf.step").write_text("ISO-10303-21;", encoding="utf-8")
AF.supplied(md)
got = md / "input" / "vendor" / "otf.step"
first = got.exists() and got.read_text(encoding="utf-8") == "ISO-10303-21;"
(src / "otf.step").unlink()
(src / "rail.step").write_text("rail", encoding="utf-8")
AF.supplied(md)
lone = TMP / "other" / "modules" / "M01_x" / "gpt"
lone.mkdir(parents=True)
AF.supplied(lone)
check("supplied files: what the person puts in <project>/input/vendor/ is in input/vendor/ of every CAD session, also when it changes later",
      first and not got.exists() and (md / "input" / "vendor" / "rail.step").read_text(encoding="utf-8") == "rail"
      and not (lone / "input").exists())
shutil.rmtree(md / "input")
AF.cad_ready(md)
check("supplied files: the CAD session gets them before every session that changes the CAD", (md / "input" / "vendor" / "rail.step").is_file())

if all(ok):
    shutil.rmtree(TMP, ignore_errors=True)
else:
    print(f"fixture kept: {TMP}")
sys.exit(0 if all(ok) else 1)
