"""Observe registered discrete elements or sections via the SCLBinout API."""

import csv

from examples.workflows.discrete_section import selector
from examples.workflows.registered_readback import verify_program
from ls_prepost_mcp.fringe_validation import require
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native_binout_database import compare
from ls_prepost_mcp.native_binout_scl import HEADER, _read_array

REGISTRIES = {
    "deforc": {
        "translation": ("NUM_TRANSLATION_ID", "TRANSLATION_IDS"),
        "rotation": ("NUM_ROTATION_ID", "ROTATION_IDS"),
    },
    "secforc": {"section": ("NUM_ID", "IDS")},
}
# run_script CSV artifacts require finite numbers in every body cell.
# These are local output labels, never LS-PrePost UI or keyword selectors.
GROUP_CODES = {"translation": 1, "rotation": 2, "section": 3}


def program(staged, database, component, record):
    group, _, token = selector(database, component)
    enum = "BINOUT_" + database.upper() + "_"
    states = len(record["time"])
    ids = record["ids"]
    groups = record["groups"]
    require(set(groups) == set(REGISTRIES[database]), "Unexpected SCL registry type")
    all_ids = [uid for values in groups.values() for uid in values]
    require(1 <= len(all_ids) <= 500_000 and all(type(i) is int and 1 <= i <= 2_000_000_000 for i in all_ids)
            and len(set(all_ids)) == len(all_ids), "Invalid discrete or section registry")
    require(1 <= len(ids) <= 1000 and all(type(i) is int for i in ids) and len(set(ids)) == len(ids)
            and set(ids) <= set(groups[group]) and 1 <= states * len(ids) <= 1_000_000,
            "Invalid SCL selection or size")
    path = nc.scl_string(staged, style="native")
    require(len(path.encode("utf8")) <= 200 and all(ord(c) >= 32 for c in str(staged)), "Unsafe SCL file path")
    close = "free(wanted);free(t);free(v);free(probe);fclose(reg);fclose(fp);SCLBinoutClose(h);"
    clean = "free(uids);" + close
    lines = [
        "/*LS-SCRIPT*/", "define:", "void main(void){", "char *h;",
        "BINOUT_Parameter p;", "Int i,j,k,n,ok,ni,found;", "Int *uids=NULL;", "Int *wanted=NULL;",
        "Float *t=NULL;", "Float *v=NULL;", "Float *probe=NULL;", "FILE *fp;", "FILE *reg;",
        f"h=SCLBinoutOpen({path});", "if(h==NULL)return;",
        'fp=fopen("samples.csv","w");', "if(fp==NULL){SCLBinoutClose(h);return;}",
        'reg=fopen("registry.csv","w");', "if(reg==NULL){fclose(fp);SCLBinoutClose(h);return;}",
        'fprintf(fp,"' + ",".join(HEADER) + '\\n");', 'fprintf(reg,"group_code,entity_id\\n");',
        f"wanted=malloc({len(ids)}*sizeof(Int));", f"t=malloc({states}*sizeof(Float));",
        f"v=malloc({states}*sizeof(Float));", f"probe=malloc({states}*sizeof(Float));",
        *[f"wanted[{k}]={uid};" for k, uid in enumerate(ids)],
    ]
    for kind, (number, names) in REGISTRIES[database].items():
        size = len(groups[kind])
        lines += [
            "SCLBinoutInit(&p);", "ni=-1;",
            f"ok=SCLBinoutReadInt(h,{enum}{number},&ni,&p);",
            f"if(ok==0 || ni!={size})" + "{" + close + "return;}",
        ]
        if not size:
            continue
        lines += [
            "uids=malloc(ni*sizeof(Int));", "for(i=0;i<ni;i=i+1)uids[i]=-1;",
            f"ok=SCLBinoutReadIntArray(h,{enum}{names},&uids,&p);",
            "if(ok==0){" + clean + "return;}",
            f'for(i=0;i<ni;i=i+1)fprintf(reg,"{GROUP_CODES[kind]},%d\\n",uids[i]);',
        ]
        if kind == group:
            lines += [
                f"for(k=0;k<{len(ids)};k=k+1)" + "{",
                "SCLBinoutInit(&p);", "p.id=wanted[k];", "found=0;",
                "for(j=0;j<ni;j=j+1)if(uids[j]==p.id)found=found+1;",
                "if(found!=1){" + clean + "return;}", "n=0;",
                f"ok=SCLBinoutReadInt(h,{enum}NUM_TIMESTEP,&n,&p);",
                f"if(ok==0 || n!={states})" + "{" + clean + "return;}",
                *_read_array(enum + "X", "t", clean), *_read_array(enum + token, "v", clean),
                "if(p.id!=wanted[k]){" + clean + "return;}",
                'for(i=0;i<n;i=i+1)fprintf(fp,"%d,-1,%d,%.17g,%.17g\\n",p.id,i+1,t[i],v[i]);', "}",
            ]
        lines.append("free(uids);")
    lines += [close, "}", "main();"]
    require(all(len(line.encode("utf8")) <= 240 for line in lines), "SCL line too long")
    return "\n".join(lines) + "\n"


def verify_registry(path, groups):
    expected = {(str(GROUP_CODES[group]), str(uid)) for group, ids in groups.items() for uid in ids}
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        require(next(rows, None) == ["group_code", "entity_id"], "Missing native entity registry header")
        for row in rows:
            require(tuple(row) in expected, "Wrong native group, unknown ID or repeated registry row")
            expected.remove(tuple(row))
    require(not expected, "Incomplete native entity registry")


def verify(job, work, executable, config, code, record):
    def check(paths):
        verify_registry(paths["registry.csv"], record["groups"])
        columns = [(uid, -1) for uid in record["ids"]]
        result = compare(paths["samples.csv"], columns, record["time"], record["values"])
        result["registry_group_codes"] = {kind: GROUP_CODES[kind] for kind in record["groups"]}
        return result

    return verify_program(job, work, executable, config, code, check)
