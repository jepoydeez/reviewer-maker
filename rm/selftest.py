"""Checks that an installed copy has all its parts. Used when the app is built, before it is published:  "Reviewer Maker.exe" --selftest result.txt
Works in a temporary folder, so your decks are not touched."""
import io, os, sys, tempfile, time, traceback
from pathlib import Path


def parts(tmp):
    os.environ["REVIEWER_DATA"] = str(tmp)
    from rm import __version__, ai, cards, cloud, equations, maths, reader, trial, updates
    from rm.server import make_app
    yield "version", __version__
    app = make_app()
    c, h = app.test_client(), {"X-Token": app.token}
    assert c.get("/").status_code == 200 or c.get("/?k=" + app.token).status_code == 200
    for f in ("app.js", "style.css", "katex/katex.min.js", "katex/katex.min.css", "katex/mhchem.min.js"):
        assert c.get("/static/" + f).status_code == 200, f
    assert c.get("/api/setup", headers=h).json["advice"]["models"]
    yield "server", "pages and settings"
    assert c.get("/api/online", headers=h).json["url"] == "" and c.post("/api/online/save", headers=h, json={}).status_code == 400
    yield "online page", "present"

    a, words = reader.test_picture()
    t0 = time.time()
    got = " ".join(reader.ocr.cpu(a).txts)
    assert reader.agreement(words, got) > 0.9, got
    yield "scan reader", f"{time.time() - t0:.1f} s"
    yield "graphics card reader", "present" if reader.ocr.card_ready() else "not on this computer"

    import docx, pptx, pi_heif, pypdfium2
    from PIL import Image
    pi_heif.register_heif_opener()
    d = docx.Document(); d.add_paragraph("Osmosis moves water through a membrane."); d.save(tmp / "a.docx")
    p = pptx.Presentation(); s = p.slides.add_slide(p.slide_layouts[1]); s.shapes.title.text = "Osmosis"; s.placeholders[1].text = "Water moves through a membrane."; p.save(tmp / "a.pptx")
    Image.open(trial.FOLDER / "page1.jpg").convert("RGB").save(tmp / "a.pdf")
    (tmp / "a.txt").write_text("Osmosis moves water through a membrane.", encoding="utf-8")
    for name in ("a.txt", "a.docx", "a.pptx", "a.pdf"):
        out = list(reader.read_file(str(tmp / name), tmp / "pages", "t", use_office=False))
        assert out and ("smosis" in out[0]["text"] or name == "a.pdf" and "amping" in out[0]["text"]), (name, out and out[0]["text"][:200])
    yield "files", "text, Word, PowerPoint, PDF"

    s = trial.samples()
    assert all((trial.FOLDER / x["file"]).exists() for x in s["pictures"])
    said = [{"n": i + 1, "answer": q["answer"], "also": []} for i, q in enumerate(s["questions"])]
    assert not any(cards.second_check([{"accept": [], "choices": [], **q} for q in s["questions"]], said))
    yield "sample test", f"{len(s['questions'])} questions"

    if sys.platform == "win32":
        import keyring
        who = "selftest"
        keyring.set_password("ReviewerMakerTest", who, "x1"); assert keyring.get_password("ReviewerMakerTest", who) == "x1"; keyring.delete_password("ReviewerMakerTest", who)
        yield "Credential Manager", type(keyring.get_keyring()).__name__
        import clr, webview                                   # the app window
        from webview.platforms import winforms
        yield "app window", getattr(webview, "__version__", "present")
    app.db.con.close()


def run(args):
    log, ok = [], True
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        try:
            for name, what in parts(Path(tmp)):
                log.append(f"ok    {name}: {what}")
        except Exception:
            ok = False
            log.append("FAILED\n" + traceback.format_exc())
    text = "\n".join(log + ["PASSED" if ok else "FAILED"])
    if args:
        Path(args[0]).write_text(text, encoding="utf-8")
    print(text)
    return 0 if ok else 1
