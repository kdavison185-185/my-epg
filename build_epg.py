from collections import defaultdict
from difflib import get_close_matches
import gzip
import json
import os
import re
import urllib.request
import xml.etree.ElementTree as ET

SERVER = os.environ["XC_SERVER"]
USERNAME = os.environ["XC_USER"]
PASSWORD = os.environ["XC_PASS"]

EPG_SOURCES = [
    "https://www.open-epg.com" + "/files/canada.xml.gz",
    "https://iptv-epg.org" + "/files/epg-ca.xml.gz",
    "https://epg.pw" + "/xmltv/epg_CA.xml.gz",
    "https://iptv-epg.org" + "/files/epg-us.xml.gz",
    "https://epgtalk.com" + "/Sports_guide.xml.gz",
]

def fetch_json(url):
  req = urllib.request.Request(url, headers={"User-Agent": "TiviMate/4.7.0"})
  with urllib.request.urlopen(req, timeout=30) as r:
    return json.loads(r.read().decode("utf-8", errors="ignore"))

def clean_name(name):
  name = re.sub(
      r"^(CA\s*\|\s*|CA:\s*|CA\s*-\s*|US\s*\|\s*)", "", name, flags=re.IGNORECASE
  )
  name = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", name)
  name = re.sub(
      r"\b(HD|FHD|UHD|4K|SD|60FPS|H265|HEVC|BACKUP|RAW|CANADA|CA|TV|CHANNEL|NETWORK)\b",
      "",
      name,
      flags=re.IGNORECASE,
  )
  return re.sub(r"[^a-zA-Z0-9]", "", name).lower()

cats = fetch_json(
    f"{SERVER}/player_api.php?username={USERNAME}&password={PASSWORD}&action=get_live_categories"
)
ca_cats = [
    c["category_id"]
    for c in cats
    if c.get("category_name", "").startswith("CA |")
]

my_channels = defaultdict(set)
for cid in ca_cats:
  streams = fetch_json(
      f"{SERVER}/player_api.php?username={USERNAME}&password={PASSWORD}&action=get_live_streams&category_id={cid}"
  )
  for s in streams:
    epg_id = (s.get("epg_channel_id") or "").strip()
    name = (s.get("name") or "").strip()
    if epg_id and name:
      my_channels[clean_name(name)].add(epg_id)

out_tv = ET.Element("tv")
matched_ids = set()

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

    for my_clean, epg_id_set in my_channels.items():
      unmatched = [eid for eid in epg_id_set if eid not in matched_ids]
      if not unmatched or not my_clean:
        continue
      match = (
          [my_clean]
          if my_clean in epg_map
          else get_close_matches(my_clean, epg_keys, n=1, cutoff=0.75)
      )
      if match:
        orig_epg_id = epg_map[match[0]]
        for eid in unmatched:
          id_remap[orig_epg_id].append(eid)
          matched_ids.add(eid)

    for ch in root.findall("channel"):
      oid = ch.get("id")
      if oid in id_remap:
        for new_id in id_remap[oid]:
          new_ch = ET.fromstring(ET.tostring(ch))
          new_ch.set("id", new_id)
          out_tv.append(new_ch)

    for prog in root.findall("programme"):
      och = prog.get("channel")
      if och in id_remap:
        for new_id in id_remap[och]:
          new_prog = ET.fromstring(ET.tostring(prog))
          new_prog.set("channel", new_id)
          out_tv.append(new_prog)
  except Exception:
    pass

print(f"Matched {len(matched_ids)} unique EPG IDs!")
with gzip.open("my_canada_epg.xml.gz", "wb") as f:
  f.write(ET.tostring(out_tv, encoding="utf-8", xml_declaration=True))
