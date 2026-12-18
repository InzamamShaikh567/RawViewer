"""Model, ratings and metadata tests (GUI-level where needed)."""

from __future__ import annotations

from pathlib import Path

from rawviewer import ratings
from rawviewer.metadata import read_metadata
from rawviewer.model import PhotoItem, PhotoListModel, scan_folder


class Item:
    def __init__(self, name, rating=0, flag=""):
        self.name = name
        self.rating = rating
        self.flag = flag


def test_ratings_roundtrip(tmp_path):
    items = [Item("a.nef", 4, "pick"), Item("b.dng", 0, ""), Item("c.nef", 0, "reject")]
    assert ratings.save_ratings(str(tmp_path), items)
    loaded = ratings.load_ratings(str(tmp_path))
    assert loaded == {"a.nef": {"rating": 4, "flag": "pick"}, "c.nef": {"rating": 0, "flag": "reject"}}


def test_scan_applies_sidecar(tmp_path, dng_sample):
    import shutil
    shutil.copy(dng_sample, tmp_path / dng_sample.name)
    ratings.save_ratings(str(tmp_path), [Item(dng_sample.name, 5, "pick")])
    items = scan_folder(str(tmp_path))
    assert len(items) == 1
    assert items[0].rating == 5 and items[0].flag == "pick"


def test_model_filter_sort_and_rerate(dng_sample):
    a = PhotoItem(path=str(dng_sample), name="b_002.dng", size=10, mtime=100.0, rating=2)
    b = PhotoItem(path=str(dng_sample) + "x", name="a_001.dng", size=20, mtime=200.0, rating=5, flag="pick")
    m = PhotoListModel()
    m.set_items([a, b])
    assert [i.name for i in (m.item_at(0), m.item_at(1))] == ["a_001.dng", "b_002.dng"]
    m.set_filter("stars3")
    assert m.visible_count() == 1 and m.item_at(0).name == "a_001.dng"
    # rating the hidden item below the filter threshold removes it from view
    vis = m.set_rating(b.path, 1)
    assert vis is False and m.visible_count() == 0
    m.set_filter("all")
    assert m.visible_count() == 2


def test_model_raw_only_filter_includes_tiff():
    def item(name):
        return PhotoItem(path=f"/photos/{name}", name=name, size=10, mtime=100.0)

    m = PhotoListModel()
    m.set_items([item("a.dng"), item("b.nef"), item("c.jpg"),
                 item("d.tiff"), item("e.tif"), item("f.png")])
    m.set_filter("raw")
    assert [m.item_at(i).name for i in range(m.visible_count())] == [
        "a.dng", "b.nef", "d.tiff", "e.tif",
    ]
    # Rating a visible RAW file keeps it visible under the RAW filter.
    assert m.set_rating("/photos/a.dng", 3) is True
    assert m.visible_count() == 4


def test_metadata_dng(dng_sample):
    meta = read_metadata(str(dng_sample))
    assert meta.make == "Xiaomi"
    assert meta.model == "M2101K6G"
    assert meta.taken.startswith("2026:12:14")


def test_metadata_nef(nef_sample):
    meta = read_metadata(str(nef_sample))
    assert meta.model  # some camera model string
