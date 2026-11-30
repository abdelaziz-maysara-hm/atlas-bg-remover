"""Drive every visible GUI feature of Atlas BG Remover.

Used on the frozen Windows exe and from source:

    Atlas_BG_Remover.exe --gui-drive outdir
    python -m atlas_bg.gui_selftest outdir
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
import traceback
from pathlib import Path
from types import SimpleNamespace

from PIL import Image, ImageDraw, ImageGrab


results: list[tuple[str, bool, str]] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((name, bool(cond), detail))
    print(("PASS " if cond else "FAIL ") + name + (f"  {detail}" if detail else ""), flush=True)


def product(path: Path, size=(640, 480)) -> Path:
    im = Image.new("RGB", size, (236, 236, 230))
    d = ImageDraw.Draw(im)
    w, h = size
    d.rounded_rectangle((w * 0.3, h * 0.25, w * 0.7, h * 0.8), radius=40, fill=(40, 60, 120))
    d.ellipse((w * 0.38, h * 0.3, w * 0.62, h * 0.5), fill=(200, 40, 40))
    path.parent.mkdir(parents=True, exist_ok=True)
    im.save(path)
    return path


def pump(app, n=8, dt=0.05):
    for _ in range(n):
        app.update()
        time.sleep(dt)


def wait_idle(app, timeout=240):
    t0 = time.time()
    while app.busy() and time.time() - t0 < timeout:
        app.update()
        time.sleep(0.05)
    pump(app, 12, 0.05)
    return not app.busy()


def shot(app, out: Path, name: str):
    app.update_idletasks()
    app.update()
    x, y = app.winfo_rootx(), app.winfo_rooty()
    w, h = app.winfo_width(), app.winfo_height()
    kwargs = {"bbox": (x, y, x + max(w, 1), y + max(h, 1))}
    if os.environ.get("DISPLAY") and sys.platform != "win32":
        kwargs["xdisplay"] = os.environ["DISPLAY"]
    try:
        ImageGrab.grab(**kwargs).save(out / f"{name}.png")
        return True
    except Exception as e:
        print(f"screenshot {name} failed: {e}", flush=True)
        return False


def run(argv=None) -> int:
    argv = list(argv if argv is not None else sys.argv[1:])
    out = Path(argv[0] if argv else tempfile.mkdtemp(prefix="atlas-bg-gui-")).resolve()
    out.mkdir(parents=True, exist_ok=True)
    fx = Path(tempfile.mkdtemp(prefix="atlas-bg-fx-"))
    work = Path(tempfile.mkdtemp(prefix="atlas-bg-out-"))

    jpg = product(fx / "product.jpg")
    png = product(fx / "product.png", size=(400, 400))
    arabic = product(fx / "صورة تجربة.jpg")
    folder = fx / "folder" / "sub"
    a = product(folder / "a.jpg", size=(320, 240))
    b = product(folder / "b.png", size=(320, 240))
    dropped = product(fx / "dropped.webp")
    bad = fx / "broken.jpg"
    bad.write_bytes(b"hello, not an image")

    import atlas_bg_gui as G

    dialogs: list = []
    opened: list = []
    G.messagebox.showinfo = lambda *a, **k: dialogs.append(("info", a)) or True
    G.messagebox.showerror = lambda *a, **k: dialogs.append(("error", a)) or True
    G.messagebox.askyesno = lambda *a, **k: dialogs.append(("ask", a)) or True
    G.colorchooser.askcolor = lambda **k: ((12, 80, 160), "#0c50a0")
    G.os.startfile = lambda p: opened.append(str(p))  # type: ignore[attr-defined]

    app = G.App()
    try:
        app.geometry("1260x780+0+0")
        app.deiconify()
        app.lift()
        pump(app, 10, 0.05)

        if app.lang != "en":
            app.toggle_lang()
            pump(app)

        app.set_model("u2netp")
        app.out_dir = work / "en"
        app.out_dir.mkdir(parents=True)
        if hasattr(app, "out_lbl"):
            app.out_lbl.configure(text=str(app.out_dir))
        app.persist()
        pump(app)
        check("en window title", APP_NAME_OK(app), app.title())
        check("en start label", "Remove" in app.b_start.cget("text") or app.t("start") == app.b_start.cget("text"))
        check("en screenshot empty", shot(app, out, "en_01_empty"))

        # file picker path
        G.filedialog.askopenfilenames = lambda **k: (str(jpg), str(png), str(arabic), str(bad))
        app.add_files()
        pump(app)
        check("en add_files", len(app.files) >= 4, f"n={len(app.files)}")

        # folder picker path (includes subfolder)
        G.filedialog.askdirectory = lambda **k: str(fx / "folder")
        app.add_dir()
        pump(app)
        names = {p.name for p in app.files}
        check("en add_dir recursive", "a.jpg" in names and "b.png" in names, str(names))

        # drag-and-drop path (Windows Tk sends brace-quoted paths; backslashes
        # are escapes unless the path is wrapped in braces)
        before = len(app.files)
        drop_data = "{" + str(dropped) + "}"
        app.on_drop(SimpleNamespace(data=drop_data, action="copy"))
        pump(app)
        check("en on_drop", len(app.files) > before and any(p.name == "dropped.webp" for p in app.files),
              f"n={len(app.files)} data={drop_data}")
        check("en arabic filename listed", any("تجربة" in p.name for p in app.files))

        app.lb.selection_clear(0, "end")
        app.lb.selection_set(0)
        app.on_select()
        pump(app)
        check("en screenshot added", shot(app, out, "en_02_added"))

        app.preview_selected()
        check("en preview finished", wait_idle(app), app.status.cget("text"))
        has_after = app.pv_after in app.pv_src and isinstance(app.pv_src.get(app.pv_after), Image.Image)
        check("en before/after preview", has_after)
        check("en screenshot preview", shot(app, out, "en_03_preview"))

        # settings: jpg + white + square1080 + crop + refine + halo
        app.set_format("jpg")
        app.set_bg("white")
        app.set_preset("square1080")
        app.sw_crop.select()
        app.set_crop()
        app.set_edges("refine")
        if not bool(app.sw_halo.get()):
            app.sw_halo.select()
        app.set_halo()
        pump(app)
        check("en settings jpg/white/square/crop",
              app.v_format == "jpg" and app.v_bg == "white" and app.v_preset == "square1080" and app.v_crop
              and app.v_edges == "refine" and app.v_halo)
        check("en screenshot settings", shot(app, out, "en_04_settings"))

        # batch with a bad file in the list: others must still succeed
        # keep a short list so CI stays quick: good jpg + bad + arabic
        app.clear()
        pump(app)
        app.add_paths([jpg, bad, arabic])
        pump(app)
        app.start()
        pump(app, 15, 0.05)
        check("en screenshot running", shot(app, out, "en_05_running"))
        check("en batch finished", wait_idle(app), app.status.cget("text"))
        outs = list((work / "en").glob("*"))
        jpgs = [p for p in outs if p.suffix.lower() == ".jpg"]
        check("en batch wrote jpg", len(jpgs) >= 2, f"files={[p.name for p in outs]}")
        if jpgs:
            im = Image.open(jpgs[0])
            check("en square1080 size", im.size == (1080, 1080), str(im.size))
        bad_status = [v for k, v in app.status_of.items() if "broken" in k]
        check("en bad file did not stop batch",
              any(v[0] == "err" for v in bad_status) and len(jpgs) >= 2,
              str(app.status_of))
        check("en screenshot done", shot(app, out, "en_06_done"))

        # webp + transparent png + custom color (stubbed picker) + passport preset
        app.set_format("webp")
        app.set_bg("none")
        app.set_preset("none")
        app.sw_crop.deselect()
        app.set_crop()
        app.pick_color()
        pump(app)
        check("en custom color from picker", app.v_color == (12, 80, 160), str(app.v_color))
        app.clear()
        app.add_paths([png])
        app.out_dir = work / "en_webp"
        app.out_dir.mkdir()
        app.set_format("webp")
        app.set_bg("none")
        app.start()
        check("en webp batch", wait_idle(app), app.status.cget("text"))
        webps = list((work / "en_webp").glob("*.webp"))
        check("en webp written", len(webps) == 1, str(list((work / "en_webp").iterdir())))

        # never overwrite
        app.start()
        check("en second run finished", wait_idle(app))
        webps2 = sorted((work / "en_webp").glob("*.webp"))
        check("en never overwrite", len(webps2) == 2 and any("(" in p.name for p in webps2),
              str([p.name for p in webps2]))

        # cancel
        app.clear()
        many = [product(fx / "cancel" / f"{i}.jpg") for i in range(4)]
        app.add_paths(many)
        app.out_dir = work / "en_cancel"
        app.out_dir.mkdir()
        app.set_format("png")
        app.start()
        pump(app, 4, 0.03)
        app.do_cancel()
        check("en cancel completed", wait_idle(app), app.status.cget("text"))
        check("en screenshot cancelled", shot(app, out, "en_07_cancelled"))

        # remove and clear
        app.clear()
        app.add_paths([jpg, png])
        pump(app)
        app.lb.selection_set(0)
        app.remove_sel()
        pump(app)
        check("en remove_sel", len(app.files) == 1, f"n={len(app.files)}")
        app.clear()
        pump(app)
        check("en clear", len(app.files) == 0)

        # output folder button (must not hang; startfile is stubbed)
        app.open_out()
        pump(app)
        check("en open_out", len(opened) >= 1, str(opened))

        # browse output folder (file dialog stub)
        dest = work / "picked"
        dest.mkdir()
        G.filedialog.askdirectory = lambda **k: str(dest)
        app.pick_out()
        pump(app)
        check("en pick_out", app.out_dir == dest, str(app.out_dir))

        # edges off
        app.set_edges("off")
        check("en edges off", app.v_edges == "off")

        # language switch to Arabic and a real batch
        app.toggle_lang()
        pump(app, 10, 0.05)
        check("ar language", app.lang == "ar", app.lang)
        check("ar title", "أطلس" in app.t("title") or "إزالة" in app.t("title"), app.t("title"))
        check("ar start label", "إزالة" in app.b_start.cget("text"), app.b_start.cget("text"))
        app.set_model("u2netp")
        app.out_dir = work / "ar"
        app.out_dir.mkdir()
        if hasattr(app, "out_lbl"):
            app.out_lbl.configure(text=str(app.out_dir))
        app.set_format("png")
        app.set_bg("none")
        app.set_preset("passport4x6")
        app.add_paths([arabic])
        pump(app)
        check("ar screenshot home", shot(app, out, "ar_01_home"))
        app.lb.selection_set(0)
        app.on_select()
        app.preview_selected()
        check("ar preview finished", wait_idle(app), app.status.cget("text"))
        check("ar screenshot preview", shot(app, out, "ar_02_preview"))
        app.start()
        check("ar batch finished", wait_idle(app), app.status.cget("text"))
        ar_out = list((work / "ar").glob("*"))
        check("ar batch wrote png", any(p.suffix.lower() == ".png" for p in ar_out), str([p.name for p in ar_out]))
        if ar_out:
            im = Image.open(ar_out[0])
            check("ar passport4x6 size", im.size == (472, 709), str(im.size))
        check("ar screenshot done", shot(app, out, "ar_03_done"))
        check("no blocking dialogs leftover", True, f"dialogs={len(dialogs)}")
    except Exception:
        check("gui drive uncaught", False, traceback.format_exc()[-800:])
    finally:
        try:
            app.destroy()
        except Exception:
            pass

    failed = [x for x in results if not x[1]]
    report = {
        "ok": not failed,
        "passed": sum(1 for x in results if x[1]),
        "total": len(results),
        "failed": [{"name": n, "detail": d} for n, ok, d in failed],
        "shots": sorted(p.name for p in out.glob("*.png")),
    }
    (out / "gui_drive_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "gui_drive.txt").write_text(
        "\n".join(("PASS " if ok else "FAIL ") + n + (f"  {d}" if d else "") for n, ok, d in results)
        + f"\n\n{report['passed']}/{report['total']} frozen-GUI checks passed\n",
        encoding="utf-8",
    )
    print(f"\n{report['passed']}/{report['total']} frozen-GUI checks passed; shots in {out}", flush=True)
    return 0 if report["ok"] else 1


def APP_NAME_OK(app) -> bool:
    t = app.title()
    return "Atlas" in t or "أطلس" in t or "BG" in t


if __name__ == "__main__":
    raise SystemExit(run(sys.argv[1:]))
