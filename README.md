# HardwareChat

A local Linux hardware assistant with a terminal chat, optional LLM tool selection and deterministic answers based on inspection results. Requires Python 3.10 or newer. No pip packages or API keys are required.

## Try it on Windows or Linux

Extract the ZIP and open the HardwareChat directory in a terminal.

```powershell
python chat.py --demo
```

Try these questions in order.

- How much RAM do I have?
- Can I add more?
- And what about the GPU?
- Is my SSD NVMe?
- Which processor do I have?

Type exit to finish. Demo mode reads fictional data from sample.json. It never inspects your computer.

## Inspect a Linux machine

Run as an ordinary user in a Linux terminal. For the physical laptop, use its native Linux installation. A virtual machine, WSL or container may report virtual hardware.

```bash
python3 chat.py
python3 chat.py --trace "Can I add more RAM?"
python3 chat.py "Is my SSD NVMe?"
```

The trace option prints normalized evidence before the answer. No elevated commands are run. If firmware access is restricted, check the manufacturer's service manual for upgrade limits. Do not run the assistant as root.

## Use a local LLM

With Ollama running and a local model supporting structured JSON output already installed, supply its exact name. For example

```bash
python3 chat.py --model qwen2.5:3b --trace
```

You can combine --model with --demo. Only the question and previous tool names are sent to the loopback endpoint on port 11434. Use a locally hosted model for offline operation. The program stores no chat log. The model service has its own settings.

## How a question becomes an answer

The model requests zero or more tool names from a fixed schema. Python checks every name, removes duplicates and chooses all executable paths and arguments itself. A missing or invalid model response triggers keyword matching. Without --model the keyword planner runs directly. The last selected tools provide context for short follow-ups. No user or model text is interpolated into a command. Only selected tools run, with a six-second timeout per subprocess. The answer formatter uses parsed facts and keeps command output out of the model prompt.

| Tool | Evidence | Scope |
| --- | --- | --- |
| ram | /proc/meminfo | Linux usable and available memory in GiB |
| slots | dmidecode --type memory | Installed modules, reported positions and firmware maximum when readable |
| cpu | lscpu, /proc/cpuinfo | CPU model, architecture and logical processors when available |
| gpu | lspci | PCI graphics controllers |
| storage | lsblk JSON | Disk capacity in decimal GB, transport and rotation flag |
| system | /sys/class/dmi/id | Manufacturer, product, board and BIOS |

Missing commands or restricted data produce partial answers. On Linux, lscpu and lsblk usually come from util-linux, lspci from pciutils, and dmidecode from the package of the same name. Display controllers outside PCI may be absent. A non-rotating device alone does not establish NVMe. Disk capacity does not indicate free filesystem space. RAM headroom is the difference between the firmware maximum and installed modules. It cannot establish per-slot limits, soldering or module compatibility. This assistant handles the listed hardware categories and does not diagnose faults or change settings.

## Tests

Run `python3 -m unittest -v` from this directory, or use python on Windows. Tests use fixtures and mocks for missing data, tool validation, permission failures, follow-ups and parsing. On Linux, compare --trace output with your local system utilities to validate the hardware readings.

# HardwareChat
