from collections import defaultdict
from difflib import get_close_matches
import gzip
import json
import re
import urllib.request
import xml.etree.ElementTree as ET

EPG_SOURCES = [
    "https://www.open-epg.com" + "/files/canada.xml.gz",
    "https://iptv-epg.org" + "/files/epg-ca.xml.gz",
    "https://epg.pw" + "/xmltv/epg_CA.xml.gz",
    "https://iptv-epg.org" + "/files/epg-us.xml.gz",
    "https://epgtalk.com" + "/Sports_guide.xml.gz",
]

ALIASES = {
    "animalplanet": "ctvwild",
    "discovery": "usanetwork",
    "investigationdiscovery": "oxygentruecrime",
    "discoveryscience": "ctvnature",
    "discoveryvelocity": "ctvspeed",
}

def clean_name(name):
  name = re.sub(
      r"^(CA-[A-Z0-9]+\s*\|?\s*|US-[A-Z0-9]+\s*\|?\s*|CA\s*\|\s*|CA:\s*|CA\s*-\s*|US\s*\|\s*|USA\s*\|\s*|US:\s*|US\s*-\s*)",
      "",
      name,
      flags=re.IGNORECASE,
  )
  name = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", name)
  name = re.sub(
      r"\b(HD|FHD|UHD|4K|SD|60FPS|H265|HEVC|BACKUP|RAW|CANADA|CA|USA|US|TV|CHANNEL|NETWORK)\b",
      "",
      name,
      flags=re.IGNORECASE,
  )
  return re.sub(r"[^a-zA-Z0-9]", "", name).lower()

with open("channels.json", "r", encoding="utf-8") as f:
  my_channels = json.load(f)

out_tv = ET.Element("tv")
matched_keys = set()

for src in EPG_SOURCES:
  try:
    req = urllib.request.Request(src, headers={"User-Agent": "TiviMate/4.7.0"})
    with urllib.request.urlopen(req, timeout=90) as r:
      raw_xml = gzip.decompress(r.read())
    root = ET.fromstring(raw_xml)

    epg_map = {}
    for ch in root.findall("channel"):
      orig_id = ch.get("id")
      for dn in ch.findall("display-name"):
        if dn.text:
          epg_map[clean_name(dn.text)] = orig_id

    epg_keys = list(epg_map.keys())
    id_remap = defaultdict(list)
    name_inject = defaultdict(list)

    for my_clean, data in my_channels.items():
      if my_clean in matched_keys or not my_clean:
        continue
      search_name = ALIASES.get(my_clean, my_clean)
      match = (
          [search_name]
          if search_name in epg_map
          else get_close_matches(search_name, epg_keys, n=1, cutoff=0.75)
      )
      if match:
        orig_epg_id = epg_map[match[0]]
        matched_keys.add(my_clean)
        epg_ids = data.get("ids", []) if isinstance(data, dict) else data
        raw_names = data.get("names", []) if isinstance(data, dict) else []
        for eid in epg_ids:
          id_remap[orig_epg_id].append(eid)
        for rname in raw_names:
          name_inject[orig_epg_id].append(rname)

    for ch in root.findall("channel"):
      oid = ch.get("id")
      if oid in id_remap or oid in name_inject:
        target_ids = id_remap[oid] if id_remap[oid] else [oid]
        for new_id in target_ids:
          new_ch = ET.fromstring(ET.tostring(ch))
          new_ch.set("id", new_id)
          for rname in name_inject[oid]:
            dn = ET.SubElement(new_ch, "display-name")
            dn.text = rname
          out_tv.append(new_ch)

    for prog in root.findall("programme"):
      och = prog.get("channel")
      if och in id_remap or och in name_inject:
        target_ids = id_remap[och] if id_remap[och] else [och]
        for new_id in target_ids:
          new_prog = ET.fromstring(ET.tostring(prog))
          new_prog.set("channel", new_id)
          out_tv.append(new_prog)
  except Exception as e:
    print(f"Skipped {src}: {e}")

print(f"Matched {len(matched_keys)} channel groups!")
with gzip.open("my_canada_epg.xml.gz", "wb") as f:
  f.write(ET.tostring(out_tv, encoding="utf-8", xml_declaration=True))
