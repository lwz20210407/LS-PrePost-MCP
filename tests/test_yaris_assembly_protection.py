"""The public suspension model must not receive a template-space mesh edit."""
import hashlib
import json
import re
from pathlib import Path


def test_two_transformed_yaris_decks_remain_unmodified():
    evidence = Path(__file__).resolve().parents[1] / "docs/decisions/evidence/p08-suspension/observed.json"
    data = evidence.read_bytes().replace(b"\r\n", b"\n")
    assert hashlib.sha256(data).hexdigest() == "726e121d01c79771dfbdecf9c68f3cb9a9bab83fd0c12c52a5066e6525cec9c5"
    report = json.loads(data)
    assert report["head"] == "3b497c6068c2c70b976ac9592892546dedab384b"
    assert report["snapshot"] == "3e04c8da4e7e6fe5f10268387ee2007a600004e847fa8d65664a8868dc4dacf1"
    assert report["source_tree"] == "c0249e961f191439a0828f3024805efe10c9c88a"
    main = "000_yaris_stat_shock_absorber_loading_01.k"
    assert report["files"][main]["blob"] == "dd1292a6206f22b019116aa0a3ff90ccfdb92e2d"
    assert len(report["files"]) == 5 and report["transform_lines"] == [33, 40]
    rows = report["checks"]
    assert [row["profile"] for row in rows] == ["full", "compact"]
    for key, length in (("job", 32), ("sha256", 64)):
        assert len({row[key] for row in rows}) == 2
        assert all(re.fullmatch(f"[a-f0-9]{{{length}}}", row[key]) for row in rows)
    for row in rows:
        assert row["status"] == "failed" and row["operation"] == "mesh_ops"
        assert not row["deck_exists"] and row["artifacts"] == 0
        assert "*INCLUDE_TRANSFORM" in row["reason"] and main + ":33" in row["reason"]
        assert row["edit"] == dict(op="transform_nodes", translate=[0, 0, .25], selector=dict(
            entity_type="node", predicate=dict(kind="box", minimum=[-.01] * 3, maximum=[.01] * 3)))
