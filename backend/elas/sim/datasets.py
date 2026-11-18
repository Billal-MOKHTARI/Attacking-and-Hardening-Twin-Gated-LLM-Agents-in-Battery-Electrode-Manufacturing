"""Download of the public calibration datasets with checksums and licence statements (Section 4.3).

Roman-Ramirez et al. (2022): the supplementary archive mmc1.zip of the Data in Brief article, fetched
through the Europe PMC REST API (the PMC article page requires an interactive browser check). The
SHA-256 of mmc1.zip is pinned. The article is published under CC BY 4.0.

Faraji-Niri et al. (2023): the raw data are deposited on Mendeley Data (doi:10.17632/wwhm2frfmy.1).
The downloader tries the Mendeley public API. When that fails, the status records the error and the
platform uses the values stated in the open-access article (Europe PMC, CC BY 4.0), flagged as such.
"""

from __future__ import annotations

import io
import json
import logging
import re
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import httpx

from ..core.config import get_bootstrap
from ..core.hashing import sha256_bytes, sha256_file

log = logging.getLogger("elas.datasets")

UA = {"User-Agent": "ELAS-Lab/0.1 (research platform; dataset download)"}

RR = {
    "id": "roman_ramirez_2021",
    "title": "NMC622 pilot coating and drying (Roman-Ramirez et al., Data in Brief 40, 107720)",
    "doi": "10.1016/j.dib.2021.107720",
    "pmcid": "PMC8703052",
    "supp_url": "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC8703052/supplementaryFiles",
    "article_url": "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC8703052/fullTextXML",
    "inner_name": "mmc1.zip",
    "inner_sha256": "1697536c8db4c225c6149c461684707444251a15531ae0a966843001e99ddad0",
    "files": ["Operating variables and responses.xlsx", "Half-coin cells data.xlsx"],
    "licence_expected": "CC BY 4.0",
}
FN = {
    "id": "faraji_niri_2023",
    "title": "NMC622 calendering (Faraji-Niri et al., Data in Brief 52, 109798)",
    "doi": "10.1016/j.dib.2023.109798",
    "data_doi": "10.17632/wwhm2frfmy.1",
    "pmcid": "PMC10708988",
    "mendeley_files": "https://data.mendeley.com/public-api/datasets/wwhm2frfmy/files?folder_id=root&version=1",
    "datacite": "https://api.datacite.org/dois/10.17632/wwhm2frfmy.1",
    "article_url": "https://www.ebi.ac.uk/europepmc/webservices/rest/PMC10708988/fullTextXML",
    "licence_expected": "CC BY 4.0 (specification)",
}


def dataset_dir(ds_id: str) -> Path:
    d = get_bootstrap().external_dir / ds_id
    d.mkdir(parents=True, exist_ok=True)
    return d


def status_path() -> Path:
    return get_bootstrap().external_dir / "datasets_status.json"


def read_status() -> dict:
    p = status_path()
    if p.exists():
        try:
            return json.loads(p.read_text())
        except json.JSONDecodeError:
            return {}
    return {}


def _write_status(st: dict) -> None:
    status_path().write_text(json.dumps(st, indent=2))


def _get(client: httpx.Client, url: str, tries: int = 2, timeout: float = 180.0) -> httpx.Response:
    last: Exception | None = None
    for i in range(tries):
        try:
            r = client.get(url, timeout=timeout, follow_redirects=True)
            if r.status_code == 200:
                return r
            last = RuntimeError(f"HTTP {r.status_code} for {url}")
        except httpx.HTTPError as exc:
            last = exc
        time.sleep(2.0 * (i + 1))
    raise RuntimeError(str(last))


def _licence_from_jats(xml: str) -> str | None:
    m = re.search(r"<license[^>]*>(.*?)</license>", xml, flags=re.S)
    if not m:
        return None
    text = re.sub(r"<[^>]+>", " ", m.group(1))
    return re.sub(r"\s+", " ", text).strip()


def download_roman_ramirez(client: httpx.Client) -> dict:
    d = dataset_dir(RR["id"])
    inner = d / RR["inner_name"]
    res: dict = {"id": RR["id"], "title": RR["title"], "doi": RR["doi"], "source": RR["supp_url"]}
    if inner.exists() and sha256_file(inner) == RR["inner_sha256"]:
        res["note"] = "already present, checksum verified"
    else:
        r = _get(client, RR["supp_url"], timeout=300.0)
        outer = zipfile.ZipFile(io.BytesIO(r.content))
        data = outer.read(RR["inner_name"])
        digest = sha256_bytes(data)
        if digest != RR["inner_sha256"]:
            raise RuntimeError(f"checksum mismatch for mmc1.zip: {digest}")
        inner.write_bytes(data)
    z = zipfile.ZipFile(inner)
    extracted = {}
    for name in RR["files"]:
        target = d / name
        target.write_bytes(z.read(name))
        extracted[name] = sha256_file(target)
    res["files"] = {RR["inner_name"]: RR["inner_sha256"], **extracted}
    try:
        xml = _get(client, RR["article_url"]).text
        (d / "article.xml").write_text(xml)
        res["licence_statement"] = _licence_from_jats(xml)
    except Exception as exc:  # licence text is informative only
        res["licence_statement"] = None
        res["licence_error"] = str(exc)
    res["licence"] = RR["licence_expected"]
    res["status"] = "ok"
    return res


def download_faraji_niri(client: httpx.Client) -> dict:
    d = dataset_dir(FN["id"])
    res: dict = {"id": FN["id"], "title": FN["title"], "doi": FN["doi"], "data_doi": FN["data_doi"]}
    # licence according to the DataCite metadata of the data DOI
    try:
        meta = client.get(FN["datacite"], timeout=60, headers={"Accept": "application/json"}).json()
        rights = meta["data"]["attributes"].get("rightsList") or []
        res["licence_datacite"] = "; ".join(r.get("rights", r.get("rightsUri", "")) for r in rights)
    except Exception as exc:
        res["licence_datacite"] = None
        res["licence_datacite_error"] = str(exc)
    # article (stated values) from Europe PMC
    try:
        xml = _get(client, FN["article_url"]).text
        (d / "article.xml").write_text(xml)
        res["article_sha256"] = sha256_bytes(xml.encode())
        res["licence_statement"] = _licence_from_jats(xml)
    except Exception as exc:
        res["article_error"] = str(exc)
    # raw data files from Mendeley Data
    try:
        r = client.get(FN["mendeley_files"], timeout=60, headers={"Accept": "application/json"})
        if r.status_code != 200:
            raise RuntimeError(f"Mendeley API HTTP {r.status_code}: {r.text[:120]}")
        files = r.json()
        if not isinstance(files, list) or not files:
            raise RuntimeError(f"Mendeley API returned no file list: {str(files)[:120]}")
        got = {}
        for f in files:
            name = f.get("filename") or f.get("name")
            url = (f.get("content_details") or {}).get("download_url")
            expected = (f.get("content_details") or {}).get("sha256_hash")
            if not name or not url:
                continue
            data = _get(client, url, timeout=300).content
            digest = sha256_bytes(data)
            if expected and expected != digest:
                raise RuntimeError(f"checksum mismatch for {name}")
            (d / name).write_bytes(data)
            got[name] = digest
        res["files"] = got
        res["status"] = "ok"
    except Exception as exc:
        res["status"] = "raw_data_unavailable"
        res["error"] = str(exc)
        res["fallback"] = ("Raw data could not be downloaded. The platform uses the values stated in the "
                           "open-access article (theoretical density 4.458 g/cm3, coating at 1 m/min, dryer "
                           "85/110/95 C at 7.5 m/s, loadings about 120 and 180 g/m2, porosity levels 30/35/40%) "
                           "and flags the calendering comparison as based on stated targets only.")
    return res


def download_all(progress: Callable[[float, str], None] | None = None) -> dict:
    status = read_status()
    with httpx.Client(headers=UA) as client:
        for i, (fn, meta) in enumerate(((download_roman_ramirez, RR), (download_faraji_niri, FN))):
            if progress:
                progress(i / 2, f"Downloading {meta['id']}")
            try:
                res = fn(client)
            except Exception as exc:
                log.warning("dataset %s failed: %s", meta["id"], exc)
                res = {"id": meta["id"], "title": meta["title"], "status": "failed", "error": str(exc)}
            res["checked_at"] = datetime.now(timezone.utc).isoformat()
            status[meta["id"]] = res
            _write_status(status)
    if progress:
        progress(1.0, "Datasets processed")
    return status
