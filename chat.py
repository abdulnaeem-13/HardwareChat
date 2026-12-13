"""Read-only Linux hardware chat. Python 3.10+."""
import argparse
import json
import os
import platform
import re
import subprocess
from pathlib import Path

from local_model import generate

COMMANDS = {
    "cpu": ("lscpu",),
    "storage": ("lsblk","-J","-b","-d","-o","NAME,TYPE,SIZE,MODEL,TRAN,ROTA"),
    "basic": ("lsblk","-J","-b","-d","-o","NAME,TYPE,SIZE"),
    "gpu": ("lspci",),
    "slots": ("dmidecode","--type","memory"),
}
FILES = {"ram":"/proc/meminfo","cpuinfo":"/proc/cpuinfo",
         "product":"/sys/class/dmi/id/product_name","vendor":"/sys/class/dmi/id/sys_vendor",
         "board":"/sys/class/dmi/id/board_name","bios":"/sys/class/dmi/id/bios_version"}
INTENTS = {
    "slots":r"\b(slot\w*|upgrade\w*|expand\w*|add|more|maximum|max|stick\w*|dimm\w*|soldered|ddr\w*)\b",
    "ram":r"\b(ram|memory|mem|gib|gb)\b",
    "cpu":r"\b(cpu\w*|processor\w*|cores?|threads?|architecture|intel|amd)\b",
    "storage":r"\b(storage|drives?|disks?|ssd\w*|hdd\w*|nvme|sata|space)\b",
    "gpu":r"\b(gpu\w*|graphics|video|nvidia|geforce|radeon|vram)\b",
    "system":r"\b(laptop|motherboard|board|bios|manufacturer|computer|machine|model)\b",
}
TOOLS = list(INTENTS)


def read(key, sample):
    if sample is not None:
        return sample.get(key,"")
    try:
        if key in FILES:
            return Path(FILES[key]).read_text(errors="replace").strip()
        program,*args = COMMANDS[key]
        for directory in ("/usr/bin","/usr/sbin","/bin","/sbin"):
            path = Path(directory)/program
            if path.is_file():
                proc = subprocess.run([str(path),*args],shell=False,timeout=6,
                    env={"LC_ALL":"C","PATH":"/usr/bin:/usr/sbin:/bin:/sbin"},
                    stdin=subprocess.DEVNULL,capture_output=True,text=True,errors="replace")
                return proc.stdout if proc.returncode==0 else ""
    except (OSError,subprocess.TimeoutExpired):
        pass
    return ""


def fields(text):
    return {k.strip():v.strip() for line in text.splitlines() if ":" in line
            for k,v in [line.split(":",1)] if v.strip()}


def capacity(value):
    m = re.fullmatch(r"(\d+)\s*(KB|MB|GB|TB)",value)
    if m:
        return int(m[1])*1024**(["KB","MB","GB","TB"].index(m[2])-2)


def memory_layout(raw):
    blocks = re.split(r"(?m)^Handle .*",raw)
    arrays, devices = [], []
    for block in blocks:
        f = fields(block)
        if "Physical Memory Array" in block and f.get("Use")=="System Memory":
            arrays.append(f)
        if re.search(r"(?m)^Memory Device\s*$",block):
            devices.append(f.get("Size",""))
    if len(arrays)!=1:
        return {}
    array = arrays[0]
    max_gb = capacity(array.get("Maximum Capacity",""))
    sizes = [0 if x=="No Module Installed" else capacity(x) for x in devices]
    if not sizes or str(len(sizes))!=array.get("Number Of Devices") or None in sizes:
        return {"maximum":max_gb}
    return {"maximum":max_gb,"installed":sum(sizes),"used":sum(s>0 for s in sizes),"total":len(sizes)}


def collect(tool, sample=None):
    get = lambda key: read(key,sample)
    if tool=="ram":
        return {k:int(n)/1048576 for k,n in re.findall(
            r"(?m)^(MemTotal|MemAvailable):\s+(\d+)\s+kB",get("ram"))}
    if tool=="slots":
        return memory_layout(get("slots"))
    if tool=="cpu":
        f = fields(get("cpu"))
        model = f.get("Model name") or fields(get("cpuinfo")).get("model name")
        return {k:v for k,v in [("processor",model),("architecture",f.get("Architecture")),
                                ("logical CPUs",f.get("CPU(s)")),("cores per socket",f.get("Core(s) per socket"))] if v}
    if tool=="gpu":
        return [line.split(": ",1)[-1] for line in get("gpu").splitlines()
                if re.search("VGA compatible controller|3D controller|Display controller",line,re.I)]
    if tool=="storage":
        disks = []
        for key in ("storage","basic"):
            try:
                devices = json.loads(get(key))["blockdevices"]
                for d in devices:
                    if d.get("type")!="disk":
                        continue
                    name = d["name"]
                    bus = d.get("tran") or ("nvme" if re.fullmatch("nvme[0-9]+n[0-9]+",name) else "unknown")
                    rota = str(d.get("rota")).lower()
                    disks.append({"device":name,"model":d.get("model") or "",
                                  "GB":int(d["size"])/1e9,"bus":bus.upper(),
                                  "media":{"0":"non-rotating","false":"non-rotating",
                                           "1":"rotating","true":"rotating"}.get(rota,"unknown")})
                break
            except (ValueError,TypeError,KeyError,AttributeError):
                disks.clear()
        return disks
    if tool=="system":
        return {k:v for k in ("vendor","product","board","bios") if (v:=get(k))}
    raise ValueError("Unknown tool")


def describe(tool, data):
    if tool=="slots":
        if not data:
            return ("I don't know your RAM upgrade limit. Firmware data is unavailable. "
                    "dmidecode may be missing or require permission. Check your laptop manual.")
        parts = []
        if "used" in data:
            parts.append(f"{data['installed']:g} GiB installed in {data['used']} of {data['total']} reported memory positions.")
        else:
            parts.append("I couldn't verify the installed modules or free positions.")
        limit = data["maximum"]
        if limit:
            parts.append(f"Firmware reports a {limit:g} GiB maximum.")
            if "installed" in data and limit>=data["installed"]:
                parts.append(f"That leaves {limit-data['installed']:g} GiB of total headroom.")
                if data["used"]==data["total"]:
                    parts.append("No empty position is reported. Upgrading may require replacing modules.")
        else:
            parts.append("The maximum is unknown.")
        return " ".join(parts)+" Check the manual for soldered RAM and per-slot limits."
    if not data:
        return f"I couldn't read {tool.upper()} details. The tool or hardware information may be unavailable."
    if tool=="ram":
        return "Linux reports "+", ".join(f"{v:.2f} GiB {label}" for k,label in
            [("MemTotal","usable RAM"),("MemAvailable","currently available")] if (v:=data.get(k)) is not None)+"."
    if tool=="storage":
        return "\n".join(f"{d['device']} {d['model']}: {d['GB']:.1f} GB capacity, interface {d['bus']}, {d['media']}." for d in data)
    if tool=="gpu":
        return "Graphics controllers: "+", ".join(data)+"."
    return ", ".join(f"{k}: {v}" for k,v in data.items())+"."


def plan(question, previous, model):
    q = question.lower()
    if model:
        try:
            result = generate(model,
                "Select relevant inspection tools for the user's hardware question. "
                "slots checks RAM upgrades only. system checks machine identity. "
                "Return an empty list for unrelated requests. Previous tools: "
                +json.dumps(previous)+" Question: "+json.dumps(question),
                {"type":"object","properties":{"tools":{"type":"array","items":
                 {"type":"string","enum":TOOLS}}},"required":["tools"]})
            selected = result.get("tools")
            if isinstance(selected,list) and all(t in TOOLS for t in selected):
                return list(dict.fromkeys(selected))
        except RuntimeError:
            pass
        print("Local planner unavailable or invalid. Using keyword matching.")
    selected = [t for t,pattern in INTENTS.items() if re.search(pattern,q)]
    if "slots" in selected and "ram" not in selected and (
            any(t in selected for t in ("gpu","storage","cpu")) or
            not ({"ram","slots"} & set(previous) or re.search(r"slot|dimm|ddr|stick|solder",q))):
        selected.remove("slots")
    if len(selected)>1 and "system" in selected and not re.search("bios|board|manufacturer",q):
        selected.remove("system")
    if re.search(r"\b(specs|overview|hardware summary)\b",q):
        return ["system","cpu","ram","gpu","storage"]
    if not selected and re.search(r"\b(it|that|its|available|free|which one|how much)\b",q):
        return previous
    return selected


def answer(question, previous, model="", sample=None, trace=False):
    selected = plan(question,previous,model)
    if "slots" in selected and "ram" not in selected:
        selected = ["ram",*selected]
    lines = []
    for tool in selected:
        data = collect(tool,sample)
        if trace:
            lines.append(json.dumps({tool:data},ensure_ascii=False))
        lines.append(describe(tool,data))
    if not lines:
        lines.append("Try asking about RAM, upgrades, CPU, GPU, storage or your laptop model.")
    return "\n".join(lines), selected or previous


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--demo",action="store_true")
    parser.add_argument("--trace",action="store_true")
    parser.add_argument("--model",default="")
    parser.add_argument("question",nargs="*")
    args = parser.parse_args()
    sample = None
    if args.demo:
        sample = json.loads(Path(__file__).with_name("sample.json").read_text())
        print("DEMO | Fictional hardware only")
    elif platform.system()!="Linux":
        parser.error("Live inspection requires Linux. Use --demo on other systems.")
    elif os.geteuid()==0:
        parser.error("Please run as a regular user. No elevated permissions required.")
    previous = []
    if args.question:
        print(answer(" ".join(args.question),previous,args.model,sample,args.trace)[0])
        return
    print("HardwareChat | Ask about your laptop. Type exit to finish.")
    while True:
        try:
            question = input("You > ").strip()
        except (KeyboardInterrupt,EOFError):
            break
        if question.lower() in ("quit","exit","/exit"):
            break
        if question:
            reply,previous = answer(question,previous,args.model,sample,args.trace)
            print(reply)


if __name__=="__main__":
    main()

