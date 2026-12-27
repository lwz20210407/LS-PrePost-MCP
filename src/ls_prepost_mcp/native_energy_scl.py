"""Render the closed GLSTAT/MATSUM SCLBinout subset used by Q12."""

from .native import commands as nc

FIELDS = {
    "glstat": (
        "kinetic_energy",
        "internal_energy",
        "total_energy",
        "external_work",
        "hourglass_energy",
        "sliding_energy",
        "damping_energy",
        "spring_and_damper_energy",
        "eroded_kinetic_energy",
        "eroded_internal_energy",
        "eroded_hourglass_energy",
    ),
    "matsum": (
        "kinetic_energy",
        "internal_energy",
        "hourglass_energy",
        "eroded_kinetic_energy",
        "eroded_internal_energy",
    ),
}
# LS-PrePost Scripting R11, SCLBinout GLSTAT. The shared reader normalizes these two names.
GLSTAT_NAMES = {"sliding_energy": "SLIDING_INTERFACE_ENERGY", "damping_energy": "SYSTEM_DAMPING_ENERGY"}
HEADER = ("branch", "entity_id", "component", "state", "time", "value")


def _branch(branch, spec):
    """Read all returned IDs, never substitute a positional index for p.id."""
    enum = "BINOUT_" + branch.upper()
    is_part = branch == "matsum"
    count = len(spec.ids)
    initial = spec.ids[0]
    if not 0 <= initial <= 2_000_000_000 or type(initial) is not int:
        raise ValueError("Invalid branch entity ID")
    if not spec.components or any(key not in FIELDS[branch] for key in spec.components):
        raise ValueError("Unrecognized native energy channel")
    lines = [
        "SCLBinoutInit(&p);",
        f"p.id={initial};",
        f"ok=SCLBinoutReadInt(h,{enum}_NUM_TIMESTEP,&n,&p);",
        f"if(ok==0 || n!={len(spec.times)}){{fclose(fp);SCLBinoutClose(h);return;}}",
    ]
    if is_part:
        lines += [
            f"ok=SCLBinoutReadInt(h,{enum}_NUM_ID,&ni,&p);",
            f"if(ok==0 || ni!={count}){{fclose(fp);SCLBinoutClose(h);return;}}",
            "uids=malloc(ni*sizeof(Int));",
            f"ok=SCLBinoutReadIntArray(h,{enum}_IDS,&uids,&p);",
            "if(ok==0){free(uids);fclose(fp);SCLBinoutClose(h);return;}",
        ]
    lines += ["t=malloc(n*sizeof(Float));", "v=malloc(n*sizeof(Float));"]
    if is_part:
        lines += ["for(j=0;j<ni;j=j+1){", "p.id=uids[j];"]
    fail = (
        "if(ok==0){free(t);free(v);"
        + ("free(uids);" if is_part else "")
        + "fclose(fp);SCLBinoutClose(h);return;}"
    )
    lines += [f"ok=SCLBinoutReadFloatArray(h,{enum}_X,&t,&p);", fail]
    for key in spec.components:
        token = GLSTAT_NAMES.get(key, key.upper()) if branch == "glstat" else key.upper()
        lines += [
            f"ok=SCLBinoutReadFloatArray(h,{enum}_{token},&v,&p);",
            fail,
            "for(i=0;i<n;i=i+1){",
            f'fprintf(fp,"{branch},%d,{key},%d,%.17g,%.17g\\n",p.id,i+1,t[i],v[i]);',
            "}",
        ]
    if is_part:
        lines += ["}", "free(uids);"]
    return lines + ["free(t);", "free(v);"]


def write(directory, plan):
    """Generate one silent batch over a single, fully staged branch owner."""
    source = nc.scl_string(directory / "input_data", style="native")
    destination = nc.scl_string(directory / "energy-native.csv")
    lines = [
        "/*LS-SCRIPT*/",
        "define:",
        "void main(void){",
        "char *h;",
        "BINOUT_Parameter p;",
        "Int n,ok,i,j,ni;",
        "Int *uids=NULL;",
        "Float *t=NULL;",
        "Float *v=NULL;",
        "FILE *fp;",
        f"h=SCLBinoutOpen({source});",
        "if(h==NULL)return;",
        f'fp=fopen({destination},"w");',
        "if(fp==NULL){SCLBinoutClose(h);return;}",
        'fprintf(fp,"' + ",".join(HEADER) + '\\n");',
    ]
    for branch, spec in plan.items():
        lines.extend(_branch(branch, spec))
    lines += ["fclose(fp);", "SCLBinoutClose(h);", "}", "main();"]
    nc.write_scl(directory / "energy.scl", "\n".join(lines) + "\n")
    nc.write_cfile(directory / "commands.cfile", ["new", nc.run_script("energy.scl", "scl"), "exit"])
