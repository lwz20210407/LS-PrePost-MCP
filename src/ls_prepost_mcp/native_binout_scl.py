"""Finite, named SCLBinout requests for Q06. Tokens follow LS-PrePost Scripting Rev. 11."""

from .native import commands as nc
from .native_energy_scl import FIELDS as ENERGY
from .native_energy_scl import GLSTAT_NAMES

AXES = ("x", "y", "z")
FORCES = {f"{a}_{kind}": f"{kind}_{a}".upper() for a in AXES for kind in ("force", "moment")}
COMPONENTS = {
    ("glstat", None): {
        GLSTAT_NAMES.get(k, k).lower(): GLSTAT_NAMES.get(k, k.upper()) for k in ENERGY["glstat"]
    },
    ("matsum", None): {
        **{k: k.upper() for k in (*ENERGY["matsum"], "mass")},
        **{a + "_momentum": "MOMENTUM_" + a.upper() for a in AXES},
        **{a + "_rbvelocity": "RBVELOCITY_" + a.upper() for a in AXES},
    },
    ("nodout", None): {
        f"{a}_{kind}": f"{kind}_{a}".upper()
        for kind in ("displacement", "velocity", "acceleration", "coordinate")
        for a in (*AXES, "rx", "ry", "rz")
        if kind != "coordinate" or a in AXES
    },
    ("sleout", None): {"friction_energy": "FRICTION_ENERGY", "slave": "SLAVE", "master": "MASTER"},
    ("rcforc", None): FORCES,
    ("spcforc", None): FORCES,
    ("elout", "beam"): {
        k: k.upper() for k in ("axial", "shear_s", "shear_t", "moment_s", "moment_t", "torsion")
    },
}
HEADER = ("entity_id", "side", "state", "time", "value")


def symbol(database, branch, component):
    token = COMPONENTS.get((database, branch), {}).get(component)
    if not token:
        raise ValueError("This binout branch and stored column have no supported native comparison")
    return "BINOUT_" + database.upper() + "_" + token


def _registry(db, side, component):
    if db == "spcforc":
        field = "FORCE" if component.endswith("_force") else "MOMENT"
        return "NUM_" + field + "ID", field + "_IDS", "BINOUT_SPCFORC_ID"
    if db == "rcforc":
        return "NUM_ID", "IDS", ("BINOUT_RCFORC_ID_SLAVE" if side == 0 else "BINOUT_RCFORC_ID_MASTER")
    return "NUM_ID", "IDS", "BINOUT_ELOUT_ID_BEAM" if db == "elout" else None


def _read_array(token, target, cleanup):
    # Some SCL bindings return success while leaving the caller's buffer
    # untouched. Re-read into a differently initialized buffer. A real
    # value matching either initializer remains admissible.
    return [
        f"for(i=0;i<n;i=i+1){{{target}[i]=-987.125;probe[i]=654.25;}}",
        f"ok=SCLBinoutReadFloatArray(h,{token},&{target},&p);",
        f"if(ok==0){{{cleanup}return;}}",
        f"ok=SCLBinoutReadFloatArray(h,{token},&probe,&p);",
        f"if(ok==0){{{cleanup}return;}}",
        f"for(i=0;i<n;i=i+1)if({target}[i]!=probe[i]){{",
        'fprintf(fp,"ERROR,unwritten_or_unstable_array\\n");',
        cleanup + "return;}",
    ]


def write(directory, db, branch, component, columns, states):
    """Only controlled enum names and checked integer IDs enter this script."""
    token = symbol(db, branch, component)
    enum = "BINOUT_" + db.upper()
    if type(states) is not int or not 1 <= states <= 1_000_000 or not 1 <= len(columns) <= 1000:
        raise ValueError("Invalid binout state or curve count")
    groups = {}
    for uid, side in columns:
        if type(uid) is not int or not (0 <= uid <= 2_000_000_000) or (uid == 0) != (db == "glstat"):
            raise ValueError("Invalid entity ID for SCLBinout")
        if type(side) is not int or side not in ((0, 1) if db == "rcforc" else (-1,)):
            raise ValueError("Invalid side for SCLBinout")
        groups.setdefault(side, []).append(uid)
    lines = [
        "/*LS-SCRIPT*/",
        "define:",
        "void main(void){",
        "char *h;",
        "BINOUT_Parameter p;",
        "Int n,ok,i,j,k,ni,found;",
        "Int *uids=NULL;",
        "Int *wanted=NULL;",
        "Float *t=NULL;",
        "Float *v=NULL;",
        "Float *probe=NULL;",
        "FILE *fp;",
        f"h=SCLBinoutOpen({nc.scl_string(directory / 'input_data', style='native')});",
        "if(h==NULL)return;",
        f'fp=fopen({nc.scl_string(directory / "database-native.csv")},"w");',
        "if(fp==NULL){SCLBinoutClose(h);return;}",
        'fprintf(fp,"' + ",".join(HEADER) + '\\n");',
        f"t=malloc({states}*sizeof(Float));",
        f"v=malloc({states}*sizeof(Float));",
        f"probe=malloc({states}*sizeof(Float));",
        f"wanted=malloc({len(columns)}*sizeof(Int));",
    ]
    close = "free(wanted);free(t);free(v);free(probe);fclose(fp);SCLBinoutClose(h);"
    for side, ids in groups.items():
        count, registry, idtype = _registry(db, side, component)
        lines += ["SCLBinoutInit(&p);", f"p.id={ids[0]};"]
        if idtype:
            # Test the binding itself before trusting a contact side, SPC ID
            # kind or element type. Some builds leave p.idtype unchanged.
            lines.extend(
                [
                    f"p.idtype={idtype};",
                    "SCLBinoutInit(&p);",
                    "if(p.idtype!=BINOUT_IDTYPE_NONE){",
                    'fprintf(fp,"ERROR,idtype_not_reset\\n");',
                    close + "return;}",
                    f"p.id={ids[0]};",
                    f"p.idtype={idtype};",
                ]
            )
        lines += [f"wanted[{i}]={uid};" for i, uid in enumerate(ids)]
        cleanup = close
        if db != "glstat":
            cleanup = "free(uids);" + close
            lines += [
                "ni=0;",
                f"ok=SCLBinoutReadInt(h,{enum}_{count},&ni,&p);",
                f"if(ok==0 || ni<=0 || ni>10000000){{{close}return;}}",
                "uids=malloc(ni*sizeof(Int));",
                "for(j=0;j<ni;j=j+1)uids[j]=-1;",
                f"ok=SCLBinoutReadIntArray(h,{enum}_{registry},&uids,&p);",
                f"if(ok==0){{{cleanup}return;}}",
            ]
        lines += [f"for(k=0;k<{len(ids)};k=k+1){{", "p.id=wanted[k];"]
        if db != "glstat":
            lines += [
                "found=0;",
                "for(j=0;j<ni;j=j+1)if(uids[j]==p.id)found=1;",
                f"if(found==0){{{cleanup}return;}}",
            ]
        lines += [
            "n=0;",
            f"ok=SCLBinoutReadInt(h,{enum}_NUM_TIMESTEP,&n,&p);",
            f"if(ok==0 || n!={states}){{{cleanup}return;}}",
            *_read_array(enum + "_X", "t", cleanup),
            *_read_array(token, "v", cleanup),
            "for(i=0;i<n;i=i+1){",
            f'fprintf(fp,"%d,{side},%d,%.17g,%.17g\\n",p.id,i+1,t[i],v[i]);',
            "}",
            "}",
        ]
        if db != "glstat":
            lines.append("free(uids);")
    lines += [close, "}", "main();"]
    nc.write_scl(directory / "database.scl", "\n".join(lines) + "\n")
    nc.write_cfile(directory / "commands.cfile", ["new", nc.run_script("database.scl", "scl"), "exit"])
