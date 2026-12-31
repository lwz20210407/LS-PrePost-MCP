"""M4 host-side DT edits. No LS-PrePost or solver is used."""
import asyncio
import csv
import json

import pytest

from examples.workflows import output_interval_sweep as client

MODEL = (b"*KEYWORD\n*CONTROL_TERMINATION\n  0.020000\n*DATABASE_BINARY_D3PLOT\n"
         b"$# dt/cycl\n  0.001000\n*END\n")
TABLE = b"id,dt\nfast,0.0008\nslow,0.0025\n"


@pytest.mark.parametrize("newline", [b"\n",b"\r\n"])
def test_ten_columns_only_and_exact_decimal(newline):
    original = MODEL.replace(b"\n",newline)
    field = client.locate(original)
    assert field["line"] == 6 and field["offset"] == original.index(b"  0.001000")
    edited = original.replace(b"  0.001000",b"    0.0025")
    assert client.verify_edit(original,edited,field,"25e-4") == "0.0025"
    for wrong in (edited+b" ", edited.replace(b"dt/cycl",b"dt/cyca"), edited.replace(b"0.020",b"0.022"),
                  edited.replace(b"0.0025",b"0.0024"),edited.replace(b"0.0025",b" 0.003")):
        with pytest.raises(ValueError):
            client.verify_edit(original,wrong,field,"0.0025")


@pytest.mark.parametrize(("before","after"), [
    (b"*KEYWORD",b"*KEYWORD I10"),(b"*KEYWORD",b"*KEYWORD\n*INCLUDE\noutside.k"),
    (b"*END",b"*DATABASE_BINARY_D3PLOT\n       1.0\n*END"),(b"*END",b""),
    (b"*END",b"*END\n*KEYWORD"), (b"*END",b"  0.0001\n*END"),
    (b"D3PLOT",b"D3PLOT_TITLE"), (b"  0.001000",b"  0.001000         8"),
    (b"  0.001000",b"0.001,0"), (b"  0.001000",b" -0.001000"),
    (b"  0.001000",b"        &T"), (b"  0.020000",b"  0.000000"),
])
def test_reject_schedules_includes_and_ambiguous_models(before,after):
    with pytest.raises(ValueError):
        client.locate(MODEL.replace(before,after))


@pytest.mark.parametrize("bad", [b"fast,1.0\n",b"FAST,1.0\n",b"bad,nan\n",b"bad,inf\n",b"bad,-1\n",
                                 b"bad,0\n",b"bad,+2\n",b"bad,1e999\n",b"../x,1\n",b"x,1,2\n",b"=x,1\n"])
def test_reject_unsafe_case_table(bad):
    with pytest.raises(ValueError):
        client.parameter_table(TABLE+bad)


def test_actual_host_edits_resume_and_drift(tmp_path,monkeypatch):
    pytest.importorskip("ansys.dyna.core")
    monkeypatch.delenv("LSPP_ALLOWED_ROOTS", raising=False)
    model,cases,output = tmp_path/"source.k",tmp_path/"study.csv",tmp_path/"study"
    model.write_bytes(MODEL)
    cases.write_bytes(TABLE+b"same,0.001\nout_of_range,0.1\n")

    def run(**kwargs):
        return asyncio.run(client.run(model,cases,output,units="model time",**kwargs))

    result = run()
    assert result["succeeded"] == 2 and result["failed"] == 2
    assert result["native_executed"] is False and result["status"] == "failed"
    assert result["recipe"].startswith("model:output-d3plot@")
    state = json.loads((output/"state.json").read_bytes())["state"]
    assert [s["status"] for s in state["rows"]] == ["succeeded","succeeded","failed","failed"]
    assert all("job_id" not in s for s in state["rows"][2:])
    with (output/"summary.csv").open(encoding="ascii",newline="") as stream:
        records = list(csv.DictReader(stream))
    assert [float(r["endtim_over_dt"]) for r in records[:2]] == [25,8]
    assert not records[2]["output"] and not records[3]["job_id"]
    assert model.read_bytes() == MODEL and len(list((output/"decks").glob("*.k"))) == 2
    for row in records[:2]:
        target = output / row["output"]
        assert target.read_bytes() == MODEL.replace(b"  0.001000",row["dt"].rjust(10).encode())
        assert row["output_sha256"] == client.digest(target)
    assert run(resume=True) == result
    assert len(list((output/"work/jobs").glob("*/recipe-result.json"))) == 2
    model.write_bytes(MODEL+b"\n")
    with pytest.raises(ValueError,match="Changed study"):
        run(resume=True)
    model.write_bytes(MODEL)
    (output/records[0]["output"]).write_bytes(MODEL)
    with pytest.raises(ValueError,match="Published deck"):
        run(resume=True)
