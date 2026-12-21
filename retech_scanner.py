"""ReTech Scanner: reads this laptop's hardware (read only) and opens the ReTech website with the results."""
import base64, glob, json, locale, os, platform, re, subprocess, sys, time, webbrowser
import psutil

OS = platform.system()


def q(cmd):
    """Run one fixed read-only command. No shell, 15 s limit, never raises."""
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=15, stdin=subprocess.DEVNULL,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
    except Exception:
        return ""


def ps(expr):
    return q(["powershell", "-NoProfile", "-NonInteractive", "-Command", expr])


def num(text):
    m = re.search(r"-?\d+(\.\d+)?", text or "")
    return float(m.group()) if m else None


def product():
    """(manufacturer, model)"""
    if OS == "Linux":
        rd = lambda f: open(f"/sys/class/dmi/id/{f}").read().strip() if os.path.exists(f"/sys/class/dmi/id/{f}") else ""
        return rd("sys_vendor"), rd("product_name")
    if OS == "Windows":
        return (ps("(Get-CimInstance Win32_ComputerSystem).Manufacturer"),
                ps("(Get-CimInstance Win32_ComputerSystem).Model"))
    out = q(["system_profiler", "SPHardwareDataType"])
    m = re.search(r"Model Name:\s*(.+)", out)
    return "Apple", m.group(1).strip() if m else ""


def cpu_name():
    if OS == "Linux":
        m = re.search(r"model name\s*:\s*(.+)", open("/proc/cpuinfo").read())
        return m.group(1).strip() if m else platform.processor()
    if OS == "Darwin":
        return q(["sysctl", "-n", "machdep.cpu.brand_string"])
    return ps("(Get-CimInstance Win32_Processor).Name") or platform.processor()


def gpu_name():
    if OS == "Windows":
        return " / ".join(ps("(Get-CimInstance Win32_VideoController).Name").splitlines())
    if OS == "Darwin":
        m = re.search(r"Chipset Model:\s*(.+)", q(["system_profiler", "SPDisplaysDataType"]))
        return m.group(1).strip() if m else ""
    return " / ".join(l.split(": ", 1)[-1] for l in q(["lspci"]).splitlines()
                      if re.search(r"VGA|3D", l))


def battery():
    """(design_mAh_or_mWh, full, cycles) -> health computed by caller."""
    design = full = cycles = None
    if OS == "Linux":
        for b in glob.glob("/sys/class/power_supply/BAT*"):
            for f, d in (("energy_full", "energy_full_design"), ("charge_full", "charge_full_design")):
                try:
                    full, design = int(open(f"{b}/{f}").read()), int(open(f"{b}/{d}").read())
                except Exception:
                    continue
                if os.path.exists(f"{b}/cycle_count"):
                    cycles = int(open(f"{b}/cycle_count").read())
                return design, full, cycles
    elif OS == "Windows":
        design = num(ps("(Get-CimInstance -Namespace root\\wmi -ClassName BatteryStaticData).DesignedCapacity"))
        full = num(ps("(Get-CimInstance -Namespace root\\wmi -ClassName BatteryFullChargedCapacity).FullChargedCapacity"))
        cycles = num(ps("(Get-CimInstance -Namespace root\\wmi -ClassName BatteryCycleCount).CycleCount"))
    elif OS == "Darwin":
        out = q(["system_profiler", "SPPowerDataType"])
        m, c = re.search(r"Maximum Capacity:\s*(\d+)%", out), re.search(r"Cycle Count:\s*(\d+)", out)
        design, full = (100, float(m.group(1))) if m else (None, None)
        cycles = int(c.group(1)) if c else None
    return design, full, cycles


def smart():
    if OS == "Darwin":
        m = re.search(r"SMART Status:\s*(\w+)", q(["diskutil", "info", "disk0"]))
        if not m or m.group(1) == "Not":
            return "UNKNOWN"
        return "OK" if m.group(1) == "Verified" else "FAIL"
    dev = (q(["smartctl", "--scan"]).split() or [""])[0]
    if not dev:
        return "UNKNOWN"
    out = q(["smartctl", "-H", dev])
    m = re.search(r"(test result|Health Status):\s*(\w+)", out)
    if not m:
        return "UNKNOWN"
    return "OK" if m.group(2).upper() in ("PASSED", "OK") else "FAIL"


def temp_c():
    try:
        t = psutil.sensors_temperatures()
        return max(s.current for v in t.values() for s in v)
    except Exception:
        return None


def storage_type():
    try:
        if OS == "Darwin":
            return "SSD" if re.search(r"Solid State:\s*Yes", q(["diskutil", "info", "/"])) else ""
        if OS == "Linux":
            for p in sorted(glob.glob("/sys/block/*/queue/rotational")):
                if "/loop" in p or "/ram" in p:
                    continue
                return "HDD" if open(p).read().strip() == "1" else "SSD"
        if OS == "Windows":
            return ps("(Get-PhysicalDisk | Select-Object -First 1).MediaType")
    except Exception:
        pass
    return ""


def resolution():
    # native screen resolution as (width, height), or None
    try:
        if OS == "Darwin":
            m = re.search(r"Resolution:\s*(\d+)\s*x\s*(\d+)", q(["system_profiler", "SPDisplaysDataType"]))
        elif OS == "Windows":
            out = ps("$v=Get-CimInstance Win32_VideoController | Select-Object -First 1; \"$($v.CurrentHorizontalResolution)x$($v.CurrentVerticalResolution)\"")
            m = re.search(r"(\d+)x(\d+)", out)
        else:
            m = re.search(r"current (\d+) x (\d+)", q(["xrandr", "--current"]))
        return (int(m.group(1)), int(m.group(2))) if m else None
    except Exception:
        return None


def collect():
    maker, model = product()
    vm, root = psutil.virtual_memory(), os.path.abspath(os.sep)
    du = psutil.disk_usage(root)
    load, temp = psutil.cpu_percent(interval=1), temp_c()
    design, full, cycles = battery()
    health = round(100 * full / design, 1) if design and full else None
    smart_s, free = smart(), round(100 * du.free / du.total, 1)
    bat_s = "UNKNOWN" if health is None else "OK" if health >= 80 else "WARN" if health >= 60 else "FAIL"
    cpu_s = "UNKNOWN" if temp is None else "WARN" if temp >= 85 else "OK"
    disk_s = "FAIL" if smart_s == "FAIL" else "WARN" if free < 10 else smart_s
    return {
        "manufacturer": maker, "model": model, "os": f"{OS} {platform.release()}",
        "cpu_model": cpu_name(), "cpu_cores": psutil.cpu_count(logical=False),
        "ram_total_gb": round(vm.total / 1024**3), "storage_total_gb": round(du.total / 1e9),
        "storage_type": storage_type(), "gpu": gpu_name(), "res": resolution(),
        "battery_health_pct": health, "battery_cycles": int(cycles) if cycles is not None else None,
        "cpu_temp_c": round(temp, 1) if temp is not None else None, "cpu_load_pct": load,
        "disk_free_pct": free, "disk_smart": smart_s,
        "battery_status": bat_s, "cpu_status": cpu_s, "disk_status": disk_s,
    }


def company(m):
    s = (m or "").lower()
    for key, val in [("apple", "Apple"), ("lenovo", "Lenovo"), ("asus", "Asus"), ("hewlett", "HP"),
                     ("dell", "Dell"), ("micro-star", "MSI"), ("msi", "MSI"), ("acer", "Acer"),
                     ("microsoft", "Microsoft"), ("gigabyte", "Gigabyte"), ("walton", "Walton"),
                     ("tecno", "Tecno"), ("chuwi", "Chuwi")]:
        if key in s: return val
    return "HP" if re.search(r"\bhp\b", s) else "Other"


def cpu_tier(name):
    n = (name or "").lower()
    if m := re.search(r"apple m(\d)(?:\s*(pro|max))?", n):
        return f"Apple M{m.group(1)}" + (f" {m.group(2).title()}" if m.group(2) else "")
    if m := re.search(r"ultra\s*([579])", n): return f"Intel Core Ultra {m.group(1)}"
    if m := re.search(r"core(?:\(tm\))?\s*i([3579])", n): return f"Intel Core i{m.group(1)}"
    if m := re.search(r"core(?:\(tm\))?\s*([357])\b", n): return f"Intel Core {m.group(1)}"
    if m := re.search(r"ryzen ai\s*([579])", n): return f"Ryzen AI {m.group(1)}"
    if m := re.search(r"ryzen\s*([3579])", n): return f"Ryzen {m.group(1)}"
    if "snapdragon" in n: return "Snapdragon X Elite" if "elite" in n else "Snapdragon"
    if re.search(r"celeron|pentium|\bn\d{3}\b", n): return "Intel Entry (Celeron/Pentium/N-series)"
    return "Other"


def processor_brand(name):
    n = (name or "").lower()
    for key, val in [("apple", "Apple"), ("snapdragon", "Snapdragon"), ("qualcomm", "Qualcomm"),
                     ("intel", "Intel"), ("amd", "AMD"), ("ryzen", "AMD")]:
        if key in n: return val
    return "Unknown"


def gpu_brand(name):
    n = (name or "").lower()
    for keys, val in [(("nvidia", "geforce", "rtx", "gtx"), "NVIDIA"), (("apple",), "Apple"),
                      (("radeon", "amd"), "AMD"), (("qualcomm", "adreno"), "Qualcomm"),
                      (("intel", "uhd", "iris", "arc"), "Intel")]:
        if any(k in n for k in keys): return val
    return "Other"


def nominal_storage(gb):
    return min([128, 256, 512, 1024, 2048, 4096], key=lambda s: abs(s - gb))


def os_label(t):
    t = (t or "").lower()
    return "macOS" if "darwin" in t or "mac" in t else "Windows 11 Home" if "windows" in t else "FreeDOS"

def scan():
    d = collect()
    res = d.get("res")
    bad = {"FAIL": 25, "WARN": 10}
    return {"Company": company(d["manufacturer"]), "CpuTier": cpu_tier(d["cpu_model"]),
            "GpuBrand": gpu_brand(d["gpu"]), "OpSys": os_label(d["os"]),
            "Ram": d["ram_total_gb"], "SSDStorage": nominal_storage(d["storage_total_gb"]),
            "Pixels_M": res[0] * res[1] / 1e6 if res else None,
            "bat": d["battery_health_pct"],
            "pen": bad.get(d["cpu_status"], 0) + bad.get(d["disk_status"], 0),
            "text": f'{d["manufacturer"]} {d["model"]}, {d["cpu_model"]}'}


SITE = "__SITE__"


def main():
    if not SITE.startswith(("https://", "http://")):
        print("Download the scanner from the ReTech website, so it knows where to show results.")
        return
    print("ReTech reads your laptop model, processor, graphics, memory, storage, screen,")
    print("operating system, battery and drive health, and temperature. No files or serial numbers.")
    if input("Allow this scan? [y/N] ").strip().lower() != "y":
        print("Nothing was read.")
        return
    print("Scanning...")
    data = base64.urlsafe_b64encode(json.dumps(scan()).encode()).decode().rstrip("=")
    url = SITE + "#scan=" + data
    webbrowser.open(url)
    print("If your browser did not open, copy this address into it:")
    print(url)


if __name__ == "__main__":
    try:
        main()
    except Exception as e:
        print("The scan failed:", e)
    input("Press Enter to close.")
