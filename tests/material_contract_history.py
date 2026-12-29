"""Compare every archived model contract with its matching execution revision."""
import hashlib
import json
from pathlib import Path

from ls_prepost_mcp import model_recipes
from tests.assembly_source_evidence import check_assembly_source

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "docs/decisions/evidence/p02-p03-material-routing"
SOURCE = "426616d8770b2c9db0ccd2f9e13104891230b436"
INTERMEDIATE = "bbd99685d45173795822b1aff599f5c12858c045"
CURRENT = "ee5d35c810e1eec60c47a9795940f082dfe33741"


def digest(path):
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def intermediate_route():
    path = HERE / "d65.json"
    assert digest(path) == "83176073bf925278c329d92406a4ea70b1835d803fe099e305401a5ad02a5dac"
    data = json.loads(path.read_bytes())
    assert data["head"] == INTERMEDIATE
    assert data["snapshot"] == "aa815b9b3e6ef36ed2d0fc44779fd6686488d71b2b8cace1011f255a2a97de48"
    return data


def read_route():
    path = HERE / "d68.json"
    assert digest(path) == "039f8e42bb6816bf74887ce1bbf72a20f6df5370d83cab010b410f4a9acf42e0"
    data = json.loads(path.read_bytes())
    assert data["head"] == CURRENT
    assert data["snapshot"] == "ed28089a392dc5788946f3130206c792a36ac8d4b289a4563983f5d060fa86e1"
    assert data["intermediate_lf"] == digest(HERE / "d65.json")
    return data


def boundary_route():
    path = HERE / "d69.json"
    assert digest(path) == "476c0968310cd86ba4179c92332f70fdd9e23f11580415a2b39a48ad000daf00"
    data = json.loads(path.read_bytes())
    assert data["head"] == "ac0032ef9c150d93397ac839c71ffc1e3eca97bd"
    assert data["tree"] == "b77cbf08fe1f0ac16a634a42beba4bbe55911771"
    assert data["snapshot"] == "1e487e37ee5e92e11a436e41ffcedf6373bd71af8962f143fe9b47a6ddb82723"
    assert data["previous_route_lf"] == digest(HERE / "d68.json")
    assert data["intermediate_lf"] == digest(HERE / "d65.json")
    return data


def reference_route():
    path = HERE / "d69r.json"
    assert digest(path) == "4b1182cfe2e144fb7589265422a537f5d540fcf5ed92b370b8273981324551b0"
    data = json.loads(path.read_bytes())
    assert data["head"] == "b4574709761d16d133ba3e86a6c622023f97fef5"
    assert data["tree"] == "a65b482710788d1c2250d84d62d5384235b52ff0"
    assert data["snapshot"] == "bb9d725108414d83cd733c236b443380390426ddadc17d2e7907bbae0ee21496"
    assert data["previous_route_lf"] == digest(HERE / "d69.json")
    assert data["intermediate_lf"] == digest(HERE / "d65.json")
    return data


def property_route():
    path = HERE / "d72.json"
    assert digest(path) == "22d804cbe4fedac66c866f358f2d4e09a783de88abfadd090d2ce446d632946d"
    data = json.loads(path.read_bytes())
    assert data["head"] == "2d5d432e0bab94fb94d7b771a25aef5d08738874"
    assert data["tree"] == "256242729c50f184b4c1bdc64b631ebfb2a61b85"
    assert data["snapshot"] == "d80d00a2951fc179ad88442faa4878a2594b1b4d1c5c97dd47a239badc6c11d5"
    assert data["previous_route_lf"] == digest(HERE / "d69r.json")
    assert data["intermediate_lf"] == digest(HERE / "d65.json")
    return data


def control_route():
    path = HERE / "d74.json"
    assert digest(path) == "156504e3ce6b1798269268f78fcedd58720c7efc8e90ee3932707eca41f62895"
    data = json.loads(path.read_bytes())
    assert data["head"] == "5e3412a86e86a682b83b30334c798104d2e32ad5"
    assert data["tree"] == "75dc6a763e2188c69f6e2e7442d1053b79d3720c"
    assert data["snapshot"] == "d052d1b8054efedda0d7fae17d925ae77aa2d01fc28a3ccb81575c962405ae82"
    assert data["previous_route_lf"] == digest(HERE / "d72.json")
    assert data["intermediate_lf"] == digest(HERE / "d65.json")
    return data


def save_output_route():
    path = HERE / "d75.json"
    assert digest(path) == "c718cc7afaa115d50c29e23817813fdd5eea4ac2b45de079150b2759391f0925"
    data = json.loads(path.read_bytes())
    assert data["head"] == "a6dde2a55e0040b92b77af25596cbc47468134ff"
    assert data["tree"] == "be2ab9229f102e3fc7f9c220a7ad6f9c835c8a5b"
    assert data["snapshot"] == "29726996091591bd0f262cab244e1126d9ae3facea7c022f40c761a635c75734"
    assert data["previous_route_lf"] == digest(HERE / "d74.json")
    assert data["intermediate_lf"] == digest(HERE / "d65.json")
    return data


def contact_source(path):
    """Check the live source as well as the earlier contact replay's binding."""
    data = save_output_route()
    check_assembly_source(path, data["sources_lf"][path])
    return data["prior_sources_lf"][path]


def contact_contracts():
    """Only MAT_024 gained schema constraints. Compare all properties before using old pins."""
    path = HERE / "contracts-d62.json"
    assert digest(path) == "510ea4c9e6ddb069413e811a9a946f4b7244cff79323648325c12ac644e83ff8"
    snapshot = json.loads(path.read_bytes())
    recipes, types, provider, active = model_recipes.load_registry()
    assert snapshot["provider"] == provider and snapshot["head"] == SOURCE
    assert len(snapshot["source"]) == 6 and set(snapshot["source"]) <= set(active)
    assert len(snapshot["contracts"]) == 9
    for name, prior in snapshot["contracts"].items():
        schema = model_recipes.parameter_schema(recipes[name], types)
        if name == "model:mat-024-piecewise-linear-plasticity":
            for field in ("lcss", "lcsr"):
                assert schema["properties"]["params"]["properties"][field].pop("minimum") == 1
        assert prior == schema
    for row in snapshot["source"].values():
        assert row["sha256_lf"] == contact_source(row["locator"].removeprefix("repo://"))
    return recipes, snapshot["contracts"], provider, snapshot["source"]
