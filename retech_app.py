"""ReTech desktop app: scan this laptop with permission and estimate its value."""
import json, math, os, sys, threading
import tkinter as tk
from tkinter import ttk, messagebox
import retech_scanner as sc

NAVY, BLUE, BG, GREEN = "#0b1f3a", "#2563eb", "#f7f9fc", "#0f7a4f"
BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
with open(os.path.join(BASE, "index.html"), encoding="utf-8") as f:
    page = f.read()
D = json.JSONDecoder().raw_decode(page, page.index("const D=") + 8)[0]

FIELDS = [("Company", "Brand"), ("CpuTier", "Processor"), ("GpuBrand", "Graphics brand"),
          ("OpSys", "Operating system"), ("Ram", "RAM (GB)"), ("SSDStorage", "SSD storage (GB)"),
          ("Pixels_M", "Screen resolution")]
CONDITION = {"Like new": 100, "Good, light marks": 80, "Fair, visible wear": 55, "Poor, damaged": 25}
RES = {name: value for name, value in D["res"]}


def taka(v):
    s = str(int(round(v / 100) * 100))
    head, tail = s[:-3], s[-3:]
    parts = []
    while head:
        parts.insert(0, head[-2:])
        head = head[:-2]
    return "৳" + ",".join(parts + [tail])


def choices(key):
    if key == "Pixels_M":
        return list(RES)
    vals = sorted({r[key] for r in D["rows"]})
    return [str(int(v)) if key in ("Ram", "SSDStorage") else v for v in vals]


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("ReTech")
        self.configure(bg=BG)
        self.minsize(520, 640)
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure(".", background=BG, foreground=NAVY)
        s.configure("TButton", background=BLUE, foreground="white", padding=10)
        s.map("TButton", background=[("active", NAVY)])
        tk.Label(self, text="ReTech", bg=NAVY, fg="white", font=("Helvetica", 22, "bold"), pady=16).pack(fill="x")
        self.body = ttk.Frame(self, padding=24)
        self.body.pack(fill="both", expand=True)
        ttk.Label(self.body, text="What is your laptop worth?", font=("Helvetica", 18, "bold")).pack(pady=(80, 12))
        self.status = ttk.Label(self.body, text="Scan it to get an estimate in taka.", wraplength=440)
        self.status.pack()
        self.button = ttk.Button(self.body, text="Scan my laptop", command=self.ask)
        self.button.pack(pady=24)

    def ask(self):
        if not messagebox.askyesno("Allow scan?", "ReTech will read your laptop model, processor, graphics, "
                                   "memory, storage, screen, operating system, battery, drive health and "
                                   "temperature.\n\nIt does not read your files or serial numbers, and sends "
                                   "nothing online.\n\nAllow the scan?"):
            return
        self.button.state(["disabled"])
        self.status.config(text="Scanning. This can take a minute...")
        self.data = self.error = None

        def work():
            try:
                self.data = sc.scan()
            except Exception as e:
                self.error = str(e)

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()
        self.after(200, self.wait)

    def wait(self):
        if self.worker.is_alive():
            self.after(200, self.wait)
        elif self.data is None:
            self.button.state(["!disabled"])
            self.status.config(text="The scan failed: " + str(self.error))
        else:
            self.results()

    def results(self):
        for w in self.body.winfo_children():
            w.destroy()
        d, form = self.data, ttk.Frame(self.body)
        ttk.Label(self.body, text=d["text"].strip(" ,"), wraplength=460).pack(anchor="w")
        form.pack(fill="x", pady=12)
        form.columnconfigure(1, weight=1)
        self.vars = {}

        def row(key, label, values, value):
            i = len(self.vars)
            ttk.Label(form, text=label).grid(row=i, column=0, sticky="w", padx=(0, 16), pady=3)
            var = self.vars[key] = tk.StringVar(value=value)
            box = ttk.Combobox(form, textvariable=var, values=values, state="readonly") if values \
                else ttk.Entry(form, textvariable=var)
            box.grid(row=i, column=1, sticky="ew", pady=3)

        for key, label in FIELDS:
            vals, v = choices(key), d.get(key)
            if key == "Pixels_M":
                found = next((n for n, x in RES.items() if v and abs(x - v) < 1e-4), "")
                if v and not found:
                    found = min(RES, key=lambda n: abs(RES[n] - v))
            else:
                found = str(v) if str(v) in vals else ""  # never guess: the user chooses
            row(key, label, vals, found)
        row("age", "Age in years", None, "1")
        row("bat", "Battery health (%)", None, str(d["bat"] or ""))
        row("phys", "Physical condition", list(CONDITION), "Good, light marks")
        self.note = ttk.Label(self.body, wraplength=460)
        self.note.pack(anchor="w")
        self.price = tk.Label(self.body, bg=BG, fg=GREEN, font=("Helvetica", 34, "bold"))
        self.price.pack(anchor="w")
        self.detail = ttk.Label(self.body, wraplength=460)
        self.detail.pack(anchor="w")
        for var in self.vars.values():
            var.trace_add("write", lambda *_: self.estimate())
        self.estimate()

    def estimate(self):
        x = {k: self.vars[k].get() for k, _ in FIELDS}
        missing = [label for k, label in FIELDS if not x[k]]
        self.price.config(text="")
        self.detail.config(text="")
        if missing:
            self.note.config(text="Please choose: " + ", ".join(missing))
            return
        try:
            age = max(0.0, float(self.vars["age"].get()))
            text = self.vars["bat"].get().strip()
            bat = min(100.0, max(1.0, float(text or 100)))
        except ValueError:
            self.note.config(text="Enter age and battery health as numbers.")
            return
        x["Ram"], x["SSDStorage"], x["Pixels_M"] = float(x["Ram"]), float(x["SSDStorage"]), RES[x["Pixels_M"]]
        same = [r for r in D["rows"] if r["Company"] == x["Company"] and r["CpuTier"] == x["CpuTier"]]
        same = same or [r for r in D["rows"] if r["CpuTier"] == x["CpuTier"]]
        x["ProcessorBrand"] = same[0]["ProcessorBrand"]
        y = D["b0"] + sum(D["cat"][k].get(x[k], 0) for k in D["cat"]) + sum(D["num"][k] * x[k] for k in D["num"])
        new = math.exp(y)
        hw = 100 - min(30, (100 - bat) * 0.5) - (25 if bat < 60 else 10 if bat < 80 else 0) - self.data["pen"]
        factor = 0.82 ** age * (1 - (1 - hw / 100) * 0.5) * (1 - (1 - CONDITION[self.vars["phys"].get()] / 100) * 0.32)
        resale = new * factor
        self.note.config(text="Suggested resale price" + ("" if text else " (battery assumed 100%)"))
        self.price.config(text=taka(resale))
        self.detail.config(text=f"Likely range {taka(resale * D['lo'])} to {taka(resale * D['hi'])}. "
                                f"Estimated new price {taka(new)}.\nA guide only: age and condition deductions are assumed.")


if __name__ == "__main__":
    App().mainloop()
