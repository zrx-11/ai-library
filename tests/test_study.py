"""Verify the study desk on independent data, including PDF page provenance."""
import pytest
import pymupdf
import app
import db
import study


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.delenv("AILIB_PASSWORD",raising=False)
    monkeypatch.setattr(db, "DB", tmp_path / "library.db")
    db.init_db()
    with app.app.test_client() as client:
        yield client


def test_preserve_physical_pages(desk,tmp_path):
    path=tmp_path/"pages.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page()
        pdf.new_page().insert_text((45,60),"evidence")
        pdf.save(path)
    iid=db.add_item("book","test","pdf",str(path))
    data=desk.get(f"/api/study/item/{iid}").get_json()
    assert data["pages"]==[{"page":2,"text":"evidence"}]


def test_no_implicit_text_import(desk):
    db.add_item("link","unreadable","card","https://example.org",tags="微信读书")
    iid=db.add_item("note","notes","markdown","unused-path",content="body-private")
    assert desk.get("/api/study/items").get_json()==[{"id":iid,"title":"notes","fmt":"markdown"}]
    assert desk.get(f"/api/study/item/{iid}").get_json()["pages"][0]["text"]=="body-private"


def test_reject_invalid_source(desk):
    assert desk.get("/api/study/item/7788").status_code==422
    assert desk.post("/api/study/identify",json={"text":"a"}).status_code==400


def test_model_and_exact_match_are_independent(desk):
    res=desk.post("/api/study/identify",json={"text":"学而时习之，不亦说乎？有朋自远方来，不亦乐乎？"}).get_json()
    assert "论语" in res["exact_books"]
    assert len(res["candidates"])==3
    assert res["candidates"][0]["score"]>=res["candidates"][1]["score"]


def test_skip_scanned_pdf(tmp_path):
    path=tmp_path/"scan.pdf"
    with pymupdf.open() as pdf:
        pdf.new_page()
        pdf.save(path)
    with pytest.raises(ValueError,match="OCR"):
        study.from_shelf({"type":"book","fmt":"pdf","path":str(path)})
