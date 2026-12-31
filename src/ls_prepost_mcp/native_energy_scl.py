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
    # The shared binout emitter imports FIELDS above for its channel list.
    from .native_binout_scl import _read_array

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
        "n=0;",
        f"ok=SCLBinoutReadInt(h,{enum}_NUM_TIMESTEP,&n,&p);",
        f"if(ok==0 || n!={len(spec.times)}){{fclose(fp);SCLBinoutClose(h);return;}}",
    ]
    if is_part:
        lines += [
            "ni=0;",
            f"ok=SCLBinoutReadInt(h,{enum}_NUM_ID,&ni,&p);",
            f"if(ok==0 || ni!={count}){{fclose(fp);SCLBinoutClose(h);return;}}",
            "uids=malloc(ni*sizeof(Int));",
            "for(i=0;i<ni;i=i+1)uids[i]=-1;",
            f"ok=SCLBinoutReadIntArray(h,{enum}_IDS,&uids,&p);",
            "if(ok==0){free(uids);fclose(fp);SCLBinoutClose(h);return;}",
        ]
    lines += ["t=malloc(n*sizeof(Float));", "v=malloc(n*sizeof(Float));", "probe=malloc(n*sizeof(Float));"]
    if is_part:
        lines += ["for(j=0;j<ni;j=j+1){", "p.id=uids[j];"]
    clean = "free(t);free(v);free(probe);" + ("free(uids);" if is_part else "") + "fclose(fp);SCLBinoutClose(h);"
    lines += _read_array(enum + "_X", "t", clean)
    for key in spec.components:
        token = GLSTAT_NAMES.get(key, key.upper()) if branch == "glstat" else key.upper()
        lines += [
            *_read_array(f"{enum}_{token}", "v", clean),
            ("if(p.id!=uids[j])" if is_part else "if(p.id!=0)") + "{" + clean + "return;}",
            "for(i=0;i<n;i=i+1){",
            f'fprintf(fp,"{branch},%d,{key},%d,%.17g,%.17g\\n",p.id,i+1,t[i],v[i]);',
            "}",
        ]
    if is_part:
        lines += ["}", "free(uids);"]
    return lines + ["free(t);", "free(v);", "free(probe);"]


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
        "Float *probe=NULL;",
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
