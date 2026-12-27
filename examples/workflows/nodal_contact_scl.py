"""Bounded DataCenter-independent SCLBinout observation of the two NCFORC node sets."""

import csv

import numpy as np

from examples.workflows.nodal_contact import COMPONENTS, SIDES
from examples.workflows.registered_readback import verify_program
from ls_prepost_mcp.fringe_validation import require
from ls_prepost_mcp.native import commands as nc
from ls_prepost_mcp.native_binout_database import compare
from ls_prepost_mcp.native_binout_scl import HEADER, _read_array

SIDE = {"master": 1, "slave": 0}


def program(staged, contact, component, records):
    states = len(records["master"]["time"])
    symbol = COMPONENTS.get(component)
    require(symbol and type(contact) is int and 1 <= contact <= 2_000_000_000, "Invalid NCFORC selector")
    require(1 <= states <= 1000000 and set(records) == set(SIDES), "Invalid NCFORC state or side selection")
    width = sum(len(item["ids"]) for item in records.values())
    require(width <= 1000 and width * states <= 1000000, "Oversized NCFORC selection")
    path = nc.scl_string(staged, style="native")
    require(len(path.encode("utf8")) <= 200 and all(ord(c) >= 32 for c in str(staged)), "Unsafe SCL file path")
    close = "free(wanted);free(t);free(v);free(probe);fclose(reg);fclose(fp);SCLBinoutClose(h);"
    lines = [
        "/*LS-SCRIPT*/", "define:", "void main(void){", "char *h;",
        "BINOUT_Parameter p;", "Int i,j,k,n,ok,ni,found;", "Int *uids=NULL;", "Int *wanted=NULL;",
        "Float *t=NULL;", "Float *v=NULL;", "Float *probe=NULL;", "FILE *fp;", "FILE *reg;",
        f"h=SCLBinoutOpen({path});", "if(h==NULL)return;",
        'fp=fopen("samples.csv","w");', "if(fp==NULL){SCLBinoutClose(h);return;}",
        'reg=fopen("registry.csv","w");', "if(reg==NULL){fclose(fp);SCLBinoutClose(h);return;}",
        'fprintf(fp,"' + ",".join(HEADER) + '\\n");', 'fprintf(reg,"contact,side,node_id\\n");',
        f"wanted=malloc({width}*sizeof(Int));", f"t=malloc({states}*sizeof(Float));",
        f"v=malloc({states}*sizeof(Float));", f"probe=malloc({states}*sizeof(Float));",
    ]
    for side in SIDES:
        ids = records[side]["ids"]
        size = len(records[side]["registry"])
        require(ids and all(type(uid) is int and 1 <= uid <= 2_000_000_000 for uid in ids)
                and len(set(ids)) == len(ids) and len(ids) <= size <= 500000, "Invalid NCFORC node selection")
        tag = SIDE[side]
        field = "BINOUT_NCFORC_" + side.upper()
        clean = "free(uids);" + close
        lines += [
            "SCLBinoutInit(&p);", f"p.cid={contact};", f"p.id={ids[0]};", "ni=0;",
            f"ok=SCLBinoutReadInt(h,BINOUT_NCFORC_NUM_{side.upper()}ID,&ni,&p);",
            f"if(ok==0 || ni!={size} || p.cid!={contact})" + "{" + close + "return;}",
            "uids=malloc(ni*sizeof(Int));", "for(i=0;i<ni;i=i+1)uids[i]=-1;",
            f"ok=SCLBinoutReadIntArray(h,{field}_IDS,&uids,&p);",
            "if(ok==0){" + clean + "return;}",
            f'for(i=0;i<ni;i=i+1)fprintf(reg,"%d,{tag},%d\\n",p.cid,uids[i]);',
            *[f"wanted[{k}]={uid};" for k, uid in enumerate(ids)],
            f"for(k=0;k<{len(ids)};k=k+1)" + "{",
            "p.id=wanted[k];", "found=0;", "for(j=0;j<ni;j=j+1)if(uids[j]==p.id)found=found+1;",
            "if(found!=1){" + clean + "return;}", "n=0;",
            "ok=SCLBinoutReadInt(h,BINOUT_NCFORC_NUM_TIMESTEP,&n,&p);",
            f"if(ok==0 || n!={states})" + "{" + clean + "return;}",
            *_read_array("BINOUT_NCFORC_X", "t", clean), *_read_array("BINOUT_NCFORC_" + symbol, "v", clean),
            f"if(p.cid!={contact} || p.id!=wanted[k])" + "{" + clean + "return;}",
            f'for(i=0;i<n;i=i+1)fprintf(fp,"%d,{tag},%d,%.17g,%.17g\\n",p.id,i+1,t[i],v[i]);',
            "}", "free(uids);",
        ]
    lines += [close, "}", "main();"]
    require(all(len(line.encode("utf8")) <= 240 for line in lines), "SCL line too long")
    return "\n".join(lines) + "\n"


def verify_registry(path, contact, records):
    expected = {(str(contact), str(SIDE[side]), str(uid)) for side in SIDES for uid in records[side]["registry"]}
    with path.open("r", encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, strict=True)
        require(next(rows, None) == ["contact", "side", "node_id"], "NCFORC node list lacks column names")
        for row in rows:
            require(tuple(row) in expected, "Unexpected or repeated contact, side or node")
            expected.remove(tuple(row))
    require(not expected, "Incomplete native NCFORC node list")


def verify(job, work, executable, config, contact, code, records):
    def check(paths):
        verify_registry(paths["registry.csv"], contact, records)
        columns = [(uid, SIDE[side]) for side in SIDES for uid in records[side]["ids"]]
        reference = np.vstack([records[side]["values"] for side in SIDES])
        return compare(paths["samples.csv"], columns, records["master"]["time"], reference)

    return verify_program(job, work, executable, config, code, check)
