"""Legacy DataCenter title lookup through a checked internal-to-user Part ID round trip."""

from .fringe_validation import require

# Scripting manual Rev. 11, p. 8. SCLGetDataCenterString expects a zero-based internal ID.
# The fixed string buffer exceeds an LS-DYNA Part title. Halt on any impossible reverse mapping.
SCL = r'''/*LS-SCRIPT*/
define:
void main(void){
  Int i,n,pid,back,rc;
  char title[1024];
  FILE *fp;
  n=SCLGetDataCenterInt("num_validparts");
  if(n<1 || n>10000 || n!=SCLGetDataCenterInt("num_parts"))return;
  fp=fopen("titles.tsv","w");
  if(fp==NULL)return;
  for(i=0;i<n;i=i+1){
    pid=SCLGetUserId(i,PART);
    back=SCLGetInternalID(pid,PART);
    if(pid<=0 || back!=i)break;
    rc=SCLGetDataCenterString("part_name",i,title);
    if(rc!=0)break;
    fprintf(fp,"%d\t%d\t%d\t%d\t%s\n",i,pid,back,rc,title);
  }
  fclose(fp);
}
main();
'''

# Keep both files in the private job directory and in the evidence index. Never ask old
# Python bindings for part_name by a user ID. A wrong index there may return unrelated bytes.
READ_TITLES = f'''import os
if not os.path.samefile(os.getcwd(), os.path.dirname(os.path.abspath(__file__))) or os.path.lexists("titles.tsv"):
    raise ValueError("Expected a private working directory for native Part titles")
with open("titles.scl", "x", encoding="ascii", newline="\\n") as stream:
    stream.write({SCL!r})
lp.execute_command('runscript "titles.scl"')
out["part_registry"] = pids
'''


def legacy(version):
    return version in ("4.10.0.1", "4.11.0.1", "4.12.0.1")


def parse(raw, registry, count):
    """Use the independent DataCenter user registry. Never assign titles by registry position."""
    require(type(count) is int and 1 <= count <= 10000 and type(registry) is list
            and len(registry) == count and all(type(uid) is int and uid > 0 for uid in registry)
            and len(set(registry)) == count, "Invalid Python Part registry")
    require(raw.endswith(b"\n") and len(raw) <= 2 * 1024 * 1024, "Truncated or oversized native Part list")
    lines = raw.decode("utf-8").replace("\r\n", "\n")[:-1].split("\n")
    require(len(lines) == count, "Unexpected number of native Part titles")
    titles = {}
    for index, line in enumerate(lines):
        cells = line.split("\t")
        require(len(cells) == 5 and cells[0] == cells[2] == str(index) and cells[3] == "0"
                and cells[1].isascii() and cells[1].isdecimal() and len(cells[1]) <= 19
                and cells[1][0] != "0", "Invalid SCL Part ID round trip or title status")
        uid = int(cells[1])
        require(uid not in titles and cells[4].isprintable(), "Duplicate Part ID or invalid title")
        titles[uid] = cells[4]
    require(set(titles) == set(registry), "SCL and Python Part user IDs differ")
    return [{"id": uid, "title": titles[uid]} for uid in registry]
